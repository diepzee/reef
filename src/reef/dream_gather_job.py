"""Gather one owned, consenting space through the existing dream primitives."""

import asyncio
import hashlib
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from datetime import time as day_time
from uuid import UUID, uuid4

from reef.access import Principal, alias_map, arm, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_gather import (
    MAX_SOURCE_CHARS,
    MAX_SOURCES,
    Candidate,
    build_request,
    candidates,
    metadata,
    render,
)
from reef.dream_model import GeminiDreamModel, Usage
from reef.dream_time_job import (
    PAUSES,
    STOP_KEEP_ELIGIBLE,
    _budget_lock,
    _pause,
    _paused,
    _tried,
)
from reef.dreams import (
    DreamReader,
    DreamRefused,
    PlannedAction,
    _pairs,
    _revision,
    apply,
)
from reef.gather_provenance import machine, markings
from reef.models import Dream, Revision, Space


async def run_space(
    principal: Principal,
    alias: str,
    *,
    today: date | None = None,
    model_factory: Callable = GeminiDreamModel,
) -> dict:
    """Plan additions or untouched renewals, then apply one checked transaction.

    :param principal: space owner
    :param alias: target space alias
    :param today: evaluation-only frozen date
    :param model_factory: production Gemini client or explicit test/eval adapter
    :returns: journal outcome and numeric candidate skips
    """
    settings = get_settings().dream
    if not settings.enabled or not settings.gather:
        return {"status": "disabled"}
    if not settings.outside_model:
        return {"status": "skipped", "reason_code": "outside_model_disabled"}
    reader = DreamReader(principal, alias)
    started = time.monotonic()
    budget_day = datetime.now(UTC).date()
    now = today or budget_day
    dream = None
    skips = Counter()
    plans = []
    failure = None
    paused_until = None
    try:
        async with transaction_scope():
            await arm(principal)
            space = await resolve_writable_space(principal, alias)
            if (
                space.owner_person_id != principal.person_id
                or not space.allow_outside_model
            ):
                return {"status": "skipped", "reason_code": "space_model_disabled"}
            if await _paused(datetime.now(UTC).replace(tzinfo=None)):
                return {"status": "skipped", "reason_code": "model_paused"}
            aliases = await alias_map(principal)
            consenting = await Space.select(Space.id).where(
                Space.owner_person_id == principal.person_id,
                Space.allow_outside_model == True,
            )
            share = (
                settings.daily_cost_cap_usd
                * 1_000_000
                / max(sum(r["id"] in aliases for r in consenting), 1)
            )
            pairs = await _pairs()
            dream = Dream(
                person_id=principal.person_id,
                space_id=space.id,
                allowed_kinds=["create", "rewrite", "link", "unlink"],
                max_actions=settings.max_actions,
                small_cap=settings.small_cap,
                search_use_pairs=pairs,
            )
            await dream.save()
        rows = await reader.read()
        by_id = {r.id: r for r in rows}
        async with transaction_scope():
            await arm(principal)
            revisions = {r.id: await _revision(r.id) for r in rows}
            history = (
                await Revision.select(
                    Revision.engram_id, Revision.dream_provenance
                ).where(Revision.engram_id.is_in(list(by_id)))
                if by_id
                else []
            )
            historical = {
                r["engram_id"] for r in history if metadata(r["dream_provenance"])
            }
            owned_topics = {
                metadata(r["dream_provenance"])["topic"]
                for r in history
                if r["engram_id"] in historical
                and not machine(by_id[r["engram_id"]])
                and metadata(r["dream_provenance"])
            }
            freshness = await markings(rows, aliases)
        groups, counts = candidates(
            rows,
            {i: r.author_id if r else None for i, r in revisions.items()},
            historical,
        )
        skips.update(counts)
        existing = {machine(r)["topic"]: r for r in rows if machine(r)}
        # Renewal does not depend on unchanged title spelling. Reuse its recorded
        # source identity; missing sources leave the old text stale immediately.
        for key, row in existing.items():
            if not freshness[row.id]["out_of_date"]:
                continue
            proof = machine(row)
            sources = tuple(
                by_id[UUID(s["id"])]
                for s in proof["sources"]
                if UUID(s["id"]) in by_id and UUID(s["id"]) not in historical
            )
            if len(sources) < 3:
                skips["renewal_too_few_sources"] += 1
                continue
            groups = [g for g in groups if g.key != key]
            groups.insert(0, Candidate(proof["anchor"], sources))
        # H8 applies to a whole source snapshot, including a sweep stopped at
        # a cap. Do not silently drain a backlog on otherwise unchanged dreams.
        # Any source addition, edit, removal or loss of reachability permits a
        # new sweep. Generated (including human-owned former) overviews are not
        # sources, so our own additions cannot reopen the sweep.
        snapshot = ":".join(
            sorted(f"{r.id}:{r.version}" for r in rows if r.id not in historical)
        )
        sweep = (
            f"gather-sweep:{space.id}:" + hashlib.sha256(snapshot.encode()).hexdigest()
        )
        async with transaction_scope():
            await arm(principal)
            await _budget_lock(principal)
            if await _tried(sweep):
                groups = []
                skips["unchanged_sources"] += 1
            else:
                await Dream.raw(
                    "UPDATE dreams SET attempted_versions = array_append(attempted_versions, {}) WHERE id = {}",
                    sweep,
                    dream.id,
                )
        action_cap = min(
            settings.max_actions,
            settings.small_cap if pairs < 200 else settings.max_actions,
        )
        planned_actions = 0

        async def persist(usage: Usage, *, settle: bool = False) -> None:
            """Share the time job's durable per-person and per-space budget.

            :param usage: cumulative request usage
            :param settle: record actual usage even if it exceeds the estimate
            """
            async with transaction_scope():
                await arm(principal)
                await _budget_lock(principal)
                if not settle:
                    current = await resolve_writable_space(principal, alias)
                    if (
                        not settings.can_run
                        or not settings.gather
                        or not current.allow_outside_model
                        or current.owner_person_id != principal.person_id
                    ):
                        raise DreamRefused("model_consent_changed")
                    sums = await Dream.raw(
                        "SELECT COALESCE(sum(cost_microusd),0) AS spent, COALESCE(sum(cost_microusd) FILTER (WHERE space_id = {}),0) AS space_spent FROM dreams WHERE started_at >= {} AND id <> {}",
                        space.id,
                        datetime.combine(budget_day, day_time.min),
                        dream.id,
                    )
                    if (
                        datetime.now(UTC).date() != budget_day
                        or sums[0]["spent"] + usage.cost_microusd
                        > settings.daily_cost_cap_usd * 1_000_000
                        or sums[0]["space_spent"] + usage.cost_microusd > share
                    ):
                        raise DreamRefused("daily_cost_cap")
                await Dream.update(
                    {
                        Dream.input_tokens: usage.input_tokens,
                        Dream.output_tokens: usage.output_tokens,
                        Dream.thought_tokens: usage.thought_tokens,
                        Dream.requests: usage.requests,
                        Dream.cost_microusd: usage.cost_microusd,
                    }
                ).where(Dream.id == dream.id)

        model = model_factory(settings, persist=persist)
        for candidate in groups[:32]:
            old = existing.get(candidate.key)
            if candidate.key in owned_topics:
                skips["human_owned"] += 1
                continue
            if old and not freshness[old.id]["out_of_date"]:
                continue
            if (
                len(candidate.sources) > MAX_SOURCES
                or sum(len(s.body) for s in candidate.sources) > MAX_SOURCE_CHARS
            ):
                skips["source_budget"] += 1
                continue
            if len({revisions[s.id].author_id for s in candidate.sources}) != 1:
                skips["multiple_authors"] += 1
                continue
            # One text action plus source links; renewals may retire old links
            # as well. This upper bound keeps inference inside the existing cap.
            cost = (
                1
                + len(candidate.sources)
                + (len(machine(old)["sources"]) if old else 0)
            )
            if (
                planned_actions + cost > action_cap
                or model.usage.requests >= settings.max_requests
            ):
                skips["action_or_request_cap"] += 1
                break
            fingerprint = ":".join(
                sorted(f"{s.id}:{s.version}" for s in candidate.sources)
            )
            key = (
                "gather:"
                + candidate.key
                + ":"
                + hashlib.sha256(fingerprint.encode()).hexdigest()
            )
            async with transaction_scope():
                await arm(principal)
                await _budget_lock(principal)
                if await _tried(key):
                    continue
                await Dream.raw(
                    "UPDATE dreams SET attempted_versions = array_append(attempted_versions, {}) WHERE id = {}",
                    key,
                    dream.id,
                )
            try:
                output = await model.gather(build_request(candidate, now))
                rendered = render(output, candidate.sources)
            except BaseException:
                # Failed calls and cancelled work are not a judgment of sources.
                async with transaction_scope():
                    await arm(principal)
                    await Dream.raw(
                        "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                        key,
                        dream.id,
                    )
                raise
            if rendered is None:
                skips["model_declined"] += 1
                continue
            title, body = rendered
            proof = {
                "job": "gather",
                "topic": candidate.key,
                "anchor": candidate.anchor,
                "dream": str(dream.id),
                "date": now.isoformat(),
                "version": old.version + 1 if old else 1,
                "sources": [
                    {
                        "id": str(s.id),
                        "version": s.version,
                        "revision": str(revisions[s.id].id),
                    }
                    for s in candidate.sources
                ],
            }
            plans.append(
                PlannedAction(
                    "rewrite" if old else "create",
                    alias,
                    engram_id=old.id if old else uuid4(),
                    expected_version=old.version if old else None,
                    path=old.path if old else f"overviews/{candidate.key[:24]}.md",
                    body=body,
                    title=title,
                    tags=list(old.tags) if old else [],
                    source_ids=tuple(s.id for s in candidate.sources),
                    gather=proof,
                    gather_output=output,
                )
            )
            planned_actions += cost
    except DreamRefused as error:
        failure = error.code
        if error.code in PAUSES:
            paused_until = datetime.now(UTC).replace(tzinfo=None) + _pause(error)
    except asyncio.CancelledError:
        failure = "planner_cancelled"
    except Exception:  # noqa: BLE001 - text-free service/preparation failure
        failure = "planner_failed"
    if dream is None:
        return {"status": "refused", "reason_code": failure}
    # A model/service failure is a failed run, even after some usable proposals.
    try:
        result = await apply(
            principal,
            [] if failure else plans,
            reader=reader,
            dream_id=dream.id,
            refusal_code=failure,
        )
    except (Exception, asyncio.CancelledError):  # noqa: BLE001 - close failed apply setup too
        async with transaction_scope():
            await arm(principal)
            await Dream.update(
                {Dream.status: "refused", Dream.reason_code: "apply_failed"}
            ).where(Dream.id == dream.id)
        result = {
            "dream": str(dream.id),
            "status": "refused",
            "reason_code": "apply_failed",
        }
    async with transaction_scope():
        await arm(principal)
        if result["status"] == "refused":
            # No proposal in a refused atomic batch was written. Earlier model
            # decisions in that batch must not permanently consume its sources.
            await Dream.update({Dream.attempted_versions: []}).where(
                Dream.id == dream.id
            )
        await Dream.update(
            {
                Dream.duration_ms: int((time.monotonic() - started) * 1000),
                Dream.paused_until: paused_until,
                Dream.refusals: [
                    f"gather:{code}:{n}" for code, n in sorted(skips.items()) if n
                ],
            }
        ).where(Dream.id == dream.id)
    result["candidate_skips"] = dict(skips)
    return result


async def run_person(
    principal: Principal, *, model_factory: Callable = GeminiDreamModel
) -> list[dict]:
    """Run each owned, consenting space without sharing source text.

    :param principal: the recorded active person
    :param model_factory: production client or test adapter
    :returns: per-space journal outcomes
    """
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        spaces = await Space.select(Space.id).where(
            Space.owner_person_id == principal.person_id,
            Space.allow_outside_model == True,
        )
    results = []
    for row in spaces:
        if row["id"] in aliases:
            result = await run_space(
                principal, aliases[row["id"]], model_factory=model_factory
            )
            results.append(result)
            if result.get("reason_code") in STOP_KEEP_ELIGIBLE:
                break
    return results
