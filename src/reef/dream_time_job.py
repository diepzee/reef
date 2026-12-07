"""Run the time planner as one person, one consented space at a time."""

import asyncio
import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time

from reef.access import Principal, alias_map, arm, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_model import GeminiDreamModel, Usage
from reef.dream_time import build_request, outcome_evidence, priority, select_clauses
from reef.dream_time_output import validate_output
from reef.dreams import DreamReader, DreamRefused, PlannedAction, _pairs, apply
from reef.models import Dream, Space

STOP_KEEP_ELIGIBLE = frozenset(
    {
        "model_config",
        "model_key_missing",
        "model_free_tier",
        "model_quota",
        "model_unreachable",
    }
)
"""Refusals about the model account, not the note: stop, keep notes eligible."""

PAUSES = {
    "model_config": timedelta(minutes=15),
    "model_quota": timedelta(hours=1),
    "model_free_tier": timedelta(hours=24),
    "model_unreachable": timedelta(minutes=15),
}
"""Shortest wait before a person dreams again after a dream stopped on this code."""

LONGEST_PAUSE = timedelta(hours=24)
"""No requested wait pauses dreaming for longer than this."""


def _pause(error: DreamRefused) -> timedelta:
    """Choose how long to pause after a refusal, whatever wait was requested.

    :param error: a refusal whose code is in :data:`PAUSES`
    :returns: the code's pause, or the requested wait if longer, at most a day
    """
    wait = error.retry_after
    if not isinstance(wait, int | float) or not math.isfinite(wait) or wait < 0:
        wait = 0
    seconds = min(wait, LONGEST_PAUSE.total_seconds())
    return min(max(PAUSES[error.code], timedelta(seconds=seconds)), LONGEST_PAUSE)


async def _paused(now: datetime) -> bool:
    """Tell whether an earlier dream of the armed person asked for a pause.

    :param now: the current UTC time, without time zone, as stored
    :returns: whether a pause is still running
    """
    rows = await Dream.raw("SELECT max(paused_until) AS until FROM dreams")
    return rows[0]["until"] is not None and rows[0]["until"] > now


async def _budget_lock(principal: Principal) -> None:
    """Serialize short attempt and spend reservations for one person.

    :param principal: the owner, already armed in this transaction
    """
    await Dream.raw(
        "SELECT pg_advisory_xact_lock(hashtextextended({}, 73419))",
        str(principal.person_id),
    )


async def _tried(key: str) -> bool:
    """Check attempts visible through the person's journal policy.

    :param key: engram identifier and version, never note text
    :returns: whether this version has already been claimed
    """
    rows = await Dream.raw(
        "SELECT EXISTS (SELECT 1 FROM dreams WHERE attempted_versions @> ARRAY[{}]::varchar[]) AS tried",
        key,
    )
    return rows[0]["tried"]


async def run_space(
    principal: Principal,
    alias: str,
    *,
    today: date | None = None,
    model_factory: Callable = GeminiDreamModel,
) -> dict:
    """Plan outside the apply transaction, then run all journal checks.

    Each space the person lets dream gets an equal share of the daily cap,
    so one large space cannot use up the day for the others. At most
    ``max_requests`` notes go to the model per dream, the likeliest plans
    first; the rest stay eligible for the next dream.

    :param principal: the space's owner
    :param alias: their target space
    :param today: measurement override; workers never supply it
    :param model_factory: real client, or a fake with the same rewrite interface
    :returns: the journal outcome, or a closed skip code
    """
    settings = get_settings().dream
    if not settings.enabled or not settings.time:
        return {"status": "disabled"}
    if not settings.outside_model:
        return {"status": "skipped", "reason_code": "outside_model_disabled"}
    dream = None
    reader = DreamReader(principal, alias)
    plans = []
    failures = []
    refusals: list[dict] = []
    space = None
    share = settings.daily_cost_cap_usd * 1_000_000
    started = time.monotonic()
    budget_day = datetime.now(UTC).date()
    now = today or budget_day
    reserved_for_note = False
    paused_until = None

    async def persist(usage: Usage, *, settle: bool = False) -> None:
        """Record numeric spend atomically, checking the daily cap before a request.

        A reservation is checked against the daily cap before a request can
        leave the worker. A settlement records what a finished request cost
        and is always written, even above the cap; the next reservation then
        refuses.

        :param usage: cumulative usage, including unknown requests
        :param settle: record a finished request's cost without any cap check
        :raises DreamRefused: if the daily budget cannot cover a reservation
        """
        nonlocal reserved_for_note
        async with transaction_scope():
            await arm(principal)
            await _budget_lock(principal)
            if not settle:
                if datetime.now(UTC).date() != budget_day:
                    raise DreamRefused("daily_cost_cap")
                rows = await Dream.raw(
                    "SELECT COALESCE(sum(cost_microusd), 0) AS spent,"
                    " COALESCE(sum(cost_microusd) FILTER (WHERE space_id = {}), 0) AS space_spent"
                    " FROM dreams WHERE started_at >= {} AND id <> {}",
                    space.id,
                    datetime.combine(budget_day, day_time.min),
                    dream.id,
                )
                if (
                    rows[0]["spent"] + usage.cost_microusd
                    > settings.daily_cost_cap_usd * 1_000_000
                    or rows[0]["space_spent"] + usage.cost_microusd > share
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
        reserved_for_note = True

    try:
        async with transaction_scope():
            await arm(principal)
            space = await resolve_writable_space(principal, alias)
            if space.owner_person_id != principal.person_id:
                return {"status": "skipped", "reason_code": "space_not_owned"}
            if not space.allow_outside_model:
                return {"status": "skipped", "reason_code": "space_model_disabled"}
            if await _paused(datetime.now(UTC).replace(tzinfo=None)):
                return {"status": "skipped", "reason_code": "model_paused"}
            pairs = await _pairs()
            # Only spaces that will actually dream share the day: owned,
            # consenting and reachable by an alias.
            aliases = await alias_map(principal)
            consenting = await Space.select(Space.id).where(
                Space.owner_person_id == principal.person_id,
                Space.allow_outside_model == True,
            )
            share /= max(sum(r["id"] in aliases for r in consenting), 1)
        notes = await reader.read()
        replaced = await reader.replaced_ids()
        candidates = []
        for note in sorted(notes, key=lambda n: n.path):
            clauses = select_clauses(
                note.path,
                note.title,
                note.body,
                now,
                written=note.created_at.date(),
                replaced=note.id in replaced,
            )
            if clauses:
                candidates.append((note, clauses))
        # Notes whose clauses read like plans first, so a request cap that
        # stops the dream early leaves the likeliest repairs done.
        candidates.sort(key=lambda pair: -priority(pair[1]))
        cap = min(
            settings.max_actions,
            settings.small_cap if pairs < 200 else settings.max_actions,
        )
        model = None
        sent = 0
        for note, clauses in candidates:
            if len(plans) >= cap or sent >= settings.max_requests:
                break
            key = f"{note.id}:{note.version}"
            async with transaction_scope():
                await arm(principal)
                await _budget_lock(principal)
                if await _tried(key):
                    continue
                current = await resolve_writable_space(principal, alias)
                if not settings.enabled or not settings.time:
                    raise DreamRefused("dream_disabled")
                if (
                    not settings.outside_model
                    or not current.allow_outside_model
                    or current.owner_person_id != principal.person_id
                ):
                    raise DreamRefused("model_consent_changed")
                if dream is None:
                    dream = Dream(
                        person_id=principal.person_id,
                        space_id=space.id,
                        started_at=datetime.now(UTC).replace(tzinfo=None),
                        allowed_kinds=["rewrite", "link", "unlink"],
                        max_actions=settings.max_actions,
                        small_cap=settings.small_cap,
                        search_use_pairs=pairs,
                    )
                    await dream.save()
                await Dream.raw(
                    "UPDATE dreams SET attempted_versions = array_append(attempted_versions, {}) WHERE id = {}",
                    key,
                    dream.id,
                )
            if model is None:
                model = model_factory(settings, persist=persist)
            sent += 1
            request, evidence = build_request(
                note, clauses, [outcome_evidence(c, notes, note) for c in clauses], now
            )
            reserved_for_note = False
            try:
                rewritten = validate_output(
                    note.body, clauses, evidence, await model.rewrite(request)
                )
                if rewritten == note.body:
                    continue
                plans.append(
                    PlannedAction(
                        "rewrite",
                        alias,
                        engram_id=note.id,
                        expected_version=note.version,
                        body=rewritten,
                        title=note.title,
                        tags=note.tags,
                    )
                )
            except DreamRefused as error:
                failures.append(error.code)
                refusals.append(
                    {
                        "engram": str(note.id),
                        "version": note.version,
                        "code": error.code,
                        "clause": error.clause,
                        "check": error.check,
                    }
                )
                if error.code in PAUSES:
                    paused_until = datetime.now(UTC).replace(tzinfo=None) + _pause(
                        error
                    )
                # No request left the worker if its first reservation failed.
                # Leave that version eligible when tomorrow's budget returns.
                # A configuration error (bad model id, missing or revoked key,
                # free-tier key) or an exhausted quota says nothing about the
                # note, so its version stays eligible too.
                if error.code in STOP_KEEP_ELIGIBLE or (
                    not reserved_for_note
                    and error.code in {"cost_cap", "daily_cost_cap"}
                ):
                    async with transaction_scope():
                        await arm(principal)
                        await _budget_lock(principal)
                        await Dream.raw(
                            "UPDATE dreams SET attempted_versions = array_remove(attempted_versions, {}) WHERE id = {}",
                            key,
                            dream.id,
                        )
                if error.code in STOP_KEEP_ELIGIBLE | {"cost_cap", "daily_cost_cap"}:
                    break
            except Exception:  # noqa: BLE001 - never retain note or provider text
                failures.append("planner_failed")
                refusals.append(
                    {
                        "engram": str(note.id),
                        "version": note.version,
                        "code": "planner_failed",
                        "clause": None,
                        "check": None,
                    }
                )
    except DreamRefused as error:
        failures.append(error.code)
    except asyncio.CancelledError:
        failures.append("planner_cancelled")
        plans.clear()
    except Exception:  # noqa: BLE001 - read and preparation failures are terminal too
        failures.append("planner_failed")
    if dream is None:
        return {
            "status": "refused" if failures else "skipped",
            "reason_code": failures[-1] if failures else "no_candidates",
        }
    try:
        result = await apply(
            principal,
            plans,
            allowed_kinds=frozenset({"rewrite", "link", "unlink"}),
            reader=reader,
            dream_id=dream.id,
            refusal_code=failures[-1] if failures and not plans else None,
            independent_rewrites=True,
        )
    except (Exception, asyncio.CancelledError):  # noqa: BLE001 - close the header even if apply setup fails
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
        await Dream.update(
            {
                Dream.duration_ms: int((time.monotonic() - started) * 1000),
                Dream.paused_until: paused_until,
                Dream.refusals: [
                    ":".join(
                        str("-" if r[k] is None else r[k])
                        for k in ("engram", "version", "clause", "code", "check")
                    )
                    for r in refusals
                ],
            }
        ).where(Dream.id == dream.id)
    result["note_refusals"] = failures
    result["refusals"] = refusals
    return result


async def run_person(
    principal: Principal, *, model_factory: Callable = GeminiDreamModel
) -> list[dict]:
    """Run owned spaces with independent readers and a shared daily budget.

    A refusal about the model account (see :data:`STOP_KEEP_ELIGIBLE`) stops
    the remaining spaces too: they would fail the same way.

    :param principal: the person whose activity queued the dream
    :param model_factory: real client, or a fake with the same rewrite interface
    :returns: one outcome per space that ran
    """
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        owned = await Space.select(Space.id).where(
            Space.owner_person_id == principal.person_id,
            Space.allow_outside_model == True,
        )
    results = []
    for row in owned:
        if row["id"] not in aliases:
            continue
        result = await run_space(
            principal, aliases[row["id"]], model_factory=model_factory
        )
        results.append(result)
        codes = {result.get("reason_code"), *result.get("note_refusals", [])}
        if codes & (STOP_KEEP_ELIGIBLE | {"model_paused"}):
            break
    return results
