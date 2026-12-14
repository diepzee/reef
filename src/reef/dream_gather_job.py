"""Independent, bounded gather topics inside one owner-only consenting space."""

import asyncio
import hashlib
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from datetime import time as day_time
from uuid import UUID, uuid4

import logfire

from reef import dream_gather_faithfulness as faithfulness
from reef.access import Principal, alias_map, arm, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_gather import (
    MAX_GROUPS,
    MAX_SOURCE_CHARS,
    MAX_SOURCES,
    Candidate,
    build_request,
    candidates,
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
from reef.gather_provenance import machine, markings, metadata
from reef.models import Dream, DreamAction, GatherProvenance, Membership, Space


def failure(error: BaseException, default: str) -> tuple[str, str]:
    """Record only closed reason and exception class, never exception contents.

    :param error: model, service or validation error
    :param default: closed fallback reason
    :returns: reason and exception class for the journal
    """
    code = error.code if isinstance(error, DreamRefused) else default
    name = getattr(error, "exception_class", None) or type(error).__name__
    logfire.warning("Gather topic outcome", reason_code=code, exception_class=name)
    return code, name


async def run_space(
    principal: Principal,
    alias: str,
    *,
    today: date | None = None,
    model_factory: Callable = GeminiDreamModel,
) -> dict:
    """Judge and commit each eligible topic independently, preserving prior work.

    :param principal: space owner
    :param alias: target space alias
    :param today: evaluation-only clock
    :param model_factory: production Gemini client or explicit fake/stand-in
    :returns: run outcome, counts and per-topic closed reasons
    """
    settings = get_settings().dream
    if not settings.enabled or not settings.gather:
        return {"status": "disabled"}
    if not settings.outside_model:
        return {"status": "skipped", "reason_code": "outside_model_disabled"}
    began = time.monotonic()
    budget_day = datetime.now(UTC).date()
    now = today or budget_day
    reader = DreamReader(principal, alias, gather=True)
    counts: Counter[str] = Counter()
    outcomes: list[dict] = []
    completed_claims: list[str] = []
    dream = None
    failed, exception_class, paused_until = None, None, None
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
            members = await Membership.select(Membership.person_id).where(
                Membership.space_id == space.id
            )
            shared = len(members) != 1 or members[0]["person_id"] != principal.person_id
            if shared:
                counts["shared_space"] += 1
                rows, groups, history, revisions, freshness = [], [], [], {}, {}
            else:
                rows = await reader.read()
                revisions = {r.id: await _revision(r.id) for r in rows}
                history = [
                    metadata(r["evidence"]) | {"engram_id": str(r["engram_id"])}
                    for r in await GatherProvenance.select().where(
                        GatherProvenance.space_id == space.id
                    )
                ]
                historical = {UUID(p["engram_id"]) for p in history}
                groups, skipped = await candidates(
                    rows,
                    {i: r.author_id if r else None for i, r in revisions.items()},
                    historical,
                    history,
                )
                counts.update(skipped)
                freshness = await markings(rows, aliases)
            by_id = {r.id: r for r in rows}
            active = {machine(r)["topic"]: r for r in rows if machine(r)}
            suppressed = {
                p["topic"]
                for p in history
                if UUID(p["engram_id"]) not in by_id
                or not machine(by_id[UUID(p["engram_id"])])
            }
            for key, old in active.items():
                if freshness[old.id]["out_of_date"]:
                    proof = machine(old)
                    sources = tuple(
                        by_id[UUID(s["id"])]
                        for s in proof["sources"]
                        if UUID(s["id"]) in by_id and UUID(s["id"]) not in historical
                    )
                    groups = [g for g in groups if g.key != key]
                    if len(sources) < 3:
                        counts["renewal_too_few_sources"] += 1
                    else:
                        groups.insert(0, Candidate(key, sources))
            ready = []
            for group in groups:
                if group.key in suppressed:
                    counts["suppressed_topic"] += 1
                    continue
                if (
                    group.key in active
                    and not freshness[active[group.key].id]["out_of_date"]
                ):
                    continue
                if any(revisions.get(s.id) is None for s in group.sources):
                    counts["missing_revision"] += 1
                    continue
                snapshot = ":".join(
                    sorted(f"{s.id}:{s.version}" for s in group.sources)
                )
                claim = (
                    "gather:"
                    + group.key
                    + ":"
                    + hashlib.sha256(snapshot.encode()).hexdigest()
                )
                if not await _tried(claim):
                    ready.append((group, claim))
            if not ready and not any(counts.values()):
                return {
                    "status": "skipped",
                    "reason_code": "no_candidates",
                    "candidate_skips": {},
                    "topics": [],
                }
            # Counted skips are a meaningful journal result; no empty headers.
            dream = Dream(
                person_id=principal.person_id,
                space_id=space.id,
                allowed_kinds=["create", "rewrite", "link", "unlink"],
                max_actions=settings.max_actions,
                small_cap=settings.gather_small_cap,
                search_use_pairs=await _pairs(),
            )
            await dream.save()
            consenting = await Space.select(Space.id).where(
                Space.owner_person_id == principal.person_id,
                Space.allow_outside_model == True,
            )
            share = (
                settings.daily_cost_cap_usd
                * 1_000_000
                / max(sum(r["id"] in aliases for r in consenting), 1)
            )

        async def persist(usage: Usage, *, settle: bool = False) -> None:
            """Reserve shared daily spend under the current owner and consent.

            :param usage: cumulative request usage
            :param settle: record actual usage even above a reservation
            """
            async with transaction_scope():
                await arm(principal)
                await _budget_lock(principal)
                if not settle:
                    if usage.requests > min(MAX_GROUPS, settings.max_requests):
                        raise DreamRefused("request_cap")
                    current = await resolve_writable_space(principal, alias)
                    members = await Membership.select(Membership.person_id).where(
                        Membership.space_id == current.id
                    )
                    if (
                        not settings.can_run
                        or not settings.gather
                        or not current.allow_outside_model
                        or current.owner_person_id != principal.person_id
                        or len(members) != 1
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

        async def finish_topic(outcome: dict, claim: str) -> None:
            """Persist a completed judgment before another request can start.

            :param outcome: closed topic result without source content
            :param claim: examined source-version claim
            """
            outcomes.append(outcome)
            completed_claims.append("completed:" + claim)
            async with transaction_scope():
                await arm(principal)
                await Dream.update(
                    {
                        Dream.refusals: completed_claims
                        + [
                            "topic:"
                            + r["topic"]
                            + ":"
                            + r["outcome"]
                            + ":"
                            + r.get("reason_code", "ok")
                            for r in outcomes
                        ]
                    }
                ).where(Dream.id == dream.id)

        model = model_factory(settings, persist=persist)
        cap = min(
            settings.max_actions,
            settings.gather_small_cap
            if dream.search_use_pairs < 200
            else settings.max_actions,
        )
        for candidate, claim in ready:
            old = active.get(candidate.key)
            if (
                len(candidate.sources) > MAX_SOURCES
                or sum(len(s.body) for s in candidate.sources) > MAX_SOURCE_CHARS
            ):
                counts["source_budget"] += 1
                continue
            if len({revisions[s.id].author_id for s in candidate.sources}) != 1:
                counts["multiple_authors"] += 1
                continue
            async with transaction_scope():
                await arm(principal)
                used = await DreamAction.count().where(DreamAction.dream_id == dream.id)
            cost = (
                1
                + len(candidate.sources)
                + (len(machine(old)["sources"]) if old else 0)
            )
            if used + cost > cap or model.usage.requests + 2 > min(
                MAX_GROUPS, settings.max_requests
            ):
                counts["action_or_request_cap"] += 1
                continue
            async with transaction_scope():
                await arm(principal)
                await _budget_lock(principal)
                if await _tried(claim):
                    continue
                await Dream.raw(
                    "UPDATE dreams SET attempted_versions = array_append(attempted_versions, {}) WHERE id = {}",
                    claim,
                    dream.id,
                )
            counts["proposed"] += 1
            try:
                output = await model.gather(build_request(candidate, now))
            except DreamRefused as error:
                if error.code in {
                    "model_invalid",
                    "model_incomplete",
                    "model_output_size",
                }:
                    code, name = failure(error, "gather_output")
                    counts["dropped:" + code] += 1
                    await finish_topic(
                        {
                            "topic": candidate.key,
                            "outcome": "dropped",
                            "reason_code": code,
                            "exception_class": name,
                        },
                        claim,
                    )
                    continue
                async with transaction_scope():
                    await arm(principal)
                    await Dream.raw(
                        "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                        claim,
                        dream.id,
                    )
                raise
            except BaseException:
                # A service failure is not a judgment. Only its own claim is released.
                async with transaction_scope():
                    await arm(principal)
                    await Dream.raw(
                        "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                        claim,
                        dream.id,
                    )
                raise
            checking = False
            decline_reason = "fewer_than_three_or_model_declined"
            try:
                rendered = render(output, candidate.sources)
                if rendered is not None:
                    checking = True
                    checked = await model.check_gather(faithfulness.request(output))
                    checking = False
                    counts["faithfulness_checked"] += 1
                    output, dropped = faithfulness.retain(output, checked)
                    counts["statements_dropped:faithfulness"] += dropped
                    if dropped:
                        decline_reason = "gather_faithfulness"
                    rendered = render(output, candidate.sources)
                if rendered is None:
                    counts["declined"] += 1
                    await finish_topic(
                        {
                            "topic": candidate.key,
                            "outcome": "declined",
                            "reason_code": decline_reason,
                        },
                        claim,
                    )
                    continue
                title, body = rendered
                by_path = {s.path: s for s in candidate.sources}
                paths = {
                    e["source"]
                    for item in output["statements"]
                    for e in item["evidence"]
                }
                sources = tuple(s for s in candidate.sources if s.path in paths)
                proof = {
                    "job": "gather",
                    "faithfulness": faithfulness.record(output),
                    "topic": candidate.key,
                    "dream": str(dream.id),
                    "date": now.isoformat(),
                    "version": old.version + 1 if old else 1,
                    "sources": [
                        {
                            "id": str(s.id),
                            "version": s.version,
                            "revision": str(revisions[s.id].id),
                        }
                        for s in sources
                    ],
                    "candidate_sources": [
                        {"id": str(s.id), "version": s.version}
                        for s in candidate.sources
                    ],
                    "statements": [
                        {
                            "text": item["text"],
                            "evidence": [
                                {
                                    "source_id": str(by_path[e["source"]].id),
                                    "source_version": by_path[e["source"]].version,
                                    "revision": str(
                                        revisions[by_path[e["source"]].id].id
                                    ),
                                    "quote": e["quote"],
                                }
                                for e in item["evidence"]
                            ],
                        }
                        for item in output["statements"]
                    ],
                }
                plan = PlannedAction(
                    "rewrite" if old else "create",
                    alias,
                    engram_id=old.id if old else uuid4(),
                    expected_version=old.version if old else None,
                    path=old.path if old else f"overviews/{candidate.key[:24]}.md",
                    body=body,
                    title=title,
                    tags=list(old.tags) if old else [],
                    source_ids=tuple(s.id for s in sources),
                    gather=proof,
                    gather_output=output,
                )
                result = await apply(
                    principal,
                    [plan],
                    reader=reader,
                    dream_id=dream.id,
                    keep_planning=True,
                )
                if (
                    result["status"] == "refused"
                    and result["reason_code"] == "apply_failed"
                ):
                    failed, exception_class = (
                        result["reason_code"],
                        result.get("exception_class", "Exception"),
                    )
                    logfire.warning(
                        "Gather topic outcome",
                        reason_code=failed,
                        exception_class=exception_class,
                    )
                    async with transaction_scope():
                        await arm(principal)
                        await Dream.raw(
                            "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                            claim,
                            dream.id,
                        )
                    break
                if result["status"] == "refused" or result["skipped"]:
                    raise DreamRefused(
                        result["reason_code"] or "gather_source_changed",
                        exception_class=result.get("exception_class"),
                    )
                counts["renewed" if old else "written"] += 1
                await finish_topic(
                    {
                        "topic": candidate.key,
                        "outcome": "renewed" if old else "written",
                    },
                    claim,
                )
            except DreamRefused as error:
                if checking and error.code not in {
                    "model_invalid",
                    "model_incomplete",
                    "model_output_size",
                }:
                    async with transaction_scope():
                        await arm(principal)
                        await Dream.raw(
                            "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                            claim,
                            dream.id,
                        )
                    raise
                code, name = failure(error, "gather_output")
                counts["dropped:" + code] += 1
                await finish_topic(
                    {
                        "topic": candidate.key,
                        "outcome": "dropped",
                        "reason_code": code,
                        "exception_class": name,
                    },
                    claim,
                )
            except BaseException:
                if checking:
                    async with transaction_scope():
                        await arm(principal)
                        await Dream.raw(
                            "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                            claim,
                            dream.id,
                        )
                raise
    except (Exception, asyncio.CancelledError) as error:  # noqa: BLE001 - text-free failure journal
        failed, exception_class = failure(
            error,
            "planner_cancelled"
            if isinstance(error, asyncio.CancelledError)
            else "planner_failed",
        )
        if failed in PAUSES:
            paused_until = datetime.now(UTC).replace(tzinfo=None) + _pause(error)
    if dream is None:
        return (
            {
                "status": "refused",
                "reason_code": failed,
                "exception_class": exception_class,
            }
            if failed
            else {"status": "skipped", "reason_code": "no_candidates"}
        )
    async with transaction_scope():
        await arm(principal)
        now_at = datetime.now(UTC).replace(tzinfo=None)
        await Dream.update(
            {
                Dream.status: "refused" if failed else "applied",
                Dream.reason_code: failed,
                Dream.checked_at: now_at,
                Dream.applied_at: now_at if not failed else None,
                Dream.duration_ms: int((time.monotonic() - began) * 1000),
                Dream.paused_until: paused_until,
                Dream.refusals: completed_claims
                + [f"gather:{code}:{n}" for code, n in sorted(counts.items()) if n]
                + [
                    f"exception:{r['reason_code']}:{r['exception_class']}"
                    for r in outcomes
                    if "exception_class" in r
                ]
                + ([f"exception:{failed}:{exception_class}"] if failed else []),
            }
        ).where(Dream.id == dream.id)
    return {
        "dream": str(dream.id),
        "status": "refused" if failed else "applied",
        "reason_code": failed,
        "exception_class": exception_class,
        "candidate_skips": dict(counts),
        "topics": outcomes,
    }


async def run_person(
    principal: Principal, *, model_factory: Callable = GeminiDreamModel
) -> list[dict]:
    """Run each owned space without sharing source text.

    :param principal: recorded active person
    :param model_factory: production model or explicit fake/stand-in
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
