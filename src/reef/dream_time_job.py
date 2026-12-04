"""Run the time planner as one person, one consented space at a time."""

import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime

from reef.access import Principal, alias_map, arm, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.dream_model import AnthropicDreamModel, Usage
from reef.dream_time import (
    only_selected_changed,
    outcome_evidence,
    select_clauses,
    unsupported_outcome,
)
from reef.dreams import DreamReader, DreamRefused, PlannedAction, _pairs, apply
from reef.models import Dream, Space


async def run_space(
    principal: Principal,
    alias: str,
    *,
    today: date | None = None,
    model_factory: Callable = AnthropicDreamModel,
) -> dict:
    """Plan outside the apply transaction, then run all journal checks.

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
    async with transaction_scope():
        await arm(principal)
        space = await resolve_writable_space(principal, alias)
        if space.owner_person_id != principal.person_id:
            return {"status": "skipped", "reason_code": "space_not_owned"}
        if not space.allow_outside_model:
            return {"status": "skipped", "reason_code": "space_model_disabled"}
        pairs = await _pairs()
        dream = Dream(
            person_id=principal.person_id,
            allowed_kinds=["rewrite", "link", "unlink"],
            max_actions=settings.max_actions,
            small_cap=settings.small_cap,
            search_use_pairs=pairs,
        )
        await dream.save()
    started = time.monotonic()

    async def persist(usage: Usage) -> None:
        """Persist numeric usage, including reservations, before another request.

        :param usage: the accumulated budget state
        """
        async with transaction_scope():
            await arm(principal)
            await Dream.update(
                {
                    Dream.input_tokens: usage.input_tokens,
                    Dream.output_tokens: usage.output_tokens,
                    Dream.cost_microusd: usage.cost_microusd,
                }
            ).where(Dream.id == dream.id)

    reader = DreamReader(principal, alias)
    notes = await reader.read()
    replaced = await reader.replaced_ids()
    model = model_factory(settings, persist=persist)
    plans = []
    refusal = None
    now = today or datetime.now(UTC).date()
    cap = min(
        settings.max_actions,
        settings.small_cap if pairs < 200 else settings.max_actions,
    )
    try:
        for note in sorted(notes, key=lambda n: n.path):
            if len(plans) >= cap:
                break
            clauses = select_clauses(
                note.path,
                note.title,
                note.body,
                now,
                written=note.created_at.date(),
                replaced=note.id in replaced,
            )
            if not clauses:
                continue
            # Recheck consent immediately before sending any text.
            async with transaction_scope():
                await arm(principal)
                current = await resolve_writable_space(principal, alias)
                if (
                    not settings.outside_model
                    or not current.allow_outside_model
                    or current.owner_person_id != principal.person_id
                ):
                    raise DreamRefused("model_consent_changed")
            request = {
                "today": now.isoformat(),
                "note": note.body,
                "clauses": [
                    {**asdict(c), "event_date": c.event_date.isoformat()}
                    for c in clauses
                ],
                "outcomes": [
                    e for c in clauses for e in outcome_evidence(c, notes, note)
                ],
            }
            rewritten = await model.rewrite(request)
            if not only_selected_changed(note.body, rewritten, clauses):
                raise DreamRefused("unselected_change")
            if rewritten == note.body:
                continue
            if unsupported_outcome(note.body, rewritten, request["outcomes"]):
                raise DreamRefused("unsupported_outcome")
            if select_clauses(
                note.path, note.title, rewritten, now, written=note.created_at.date()
            ):
                raise DreamRefused("still_future")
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
        refusal = error.code
    except Exception:  # noqa: BLE001 - never retain provider errors or note text
        refusal = "planner_failed"
    result = await apply(
        principal,
        plans,
        allowed_kinds=frozenset({"rewrite", "link", "unlink"}),
        reader=reader,
        dream_id=dream.id,
        refusal_code=refusal,
    )
    async with transaction_scope():
        await arm(principal)
        await Dream.update(
            {Dream.duration_ms: int((time.monotonic() - started) * 1000)}
        ).where(Dream.id == dream.id)
    return result


async def run_person(principal: Principal) -> list[dict]:
    """Run only this person's owned spaces, with independent readers and budgets.

    :param principal: the person whose activity queued the dream
    :returns: one outcome per owned space
    """
    async with transaction_scope():
        await arm(principal)
        aliases = await alias_map(principal)
        owned = await Space.select(Space.id).where(
            Space.owner_person_id == principal.person_id,
            Space.allow_outside_model == True,
        )
    return [
        await run_space(principal, aliases[row["id"]])
        for row in owned
        if row["id"] in aliases
    ]
