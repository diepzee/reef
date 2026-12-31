"""Private milestones for first-time web signups. Never store tool payloads."""

import logging
from uuid import UUID, uuid4

from reef.access import Principal, arm
from reef.acquisition import normalize_entry
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.models import Onboarding

logger = logging.getLogger(__name__)
COOKIE = "reef_signup"
NOW = "(clock_timestamp() AT TIME ZONE 'UTC')"


def enabled() -> bool:
    """Respect both the call log opt-in and the separate onboarding switch."""
    settings = get_settings().calls
    return settings.log and settings.onboarding


async def _write(
    query: str, *args, principal: Principal | None = None, attempt: UUID | None = None
) -> list | None:
    """Isolate optional analytics from login, storage and tool transactions."""
    try:
        async with transaction_scope():
            point = await DB.current_transaction.get().savepoint()
            try:
                if principal:
                    await arm(principal)
                if attempt:
                    await Onboarding.raw(
                        "SELECT set_config('app.signup_attempt', {}, true)",
                        str(attempt),
                    )
                return await Onboarding.raw(query, *args)
            except Exception:
                await point.rollback_to()
                raise
            finally:
                await point.release()
    except Exception as error:  # noqa: BLE001
        logger.warning("Skipped onboarding measurement (%s)", type(error).__name__)


async def start(cookie: str | None, *, entry: str | None = None) -> UUID:
    """Keep first touch across retries, at most 30 minutes from the first start."""
    if not enabled():
        return uuid4()
    try:
        attempt = UUID(cookie or "")
    except (ValueError, TypeError, AttributeError):
        attempt = None
    if attempt:
        rows = await _write(
            f"SELECT id FROM onboarding WHERE id = {{}} AND person_id IS NULL "
            f"AND {NOW} < started + interval '30 minutes'",
            attempt,
            attempt=attempt,
        )
        if rows:
            return attempt
    attempt = uuid4()
    await _write(
        "INSERT INTO onboarding (id, entry, started) VALUES ({}, {}, "
        + NOW
        + ") ON CONFLICT DO NOTHING",
        attempt,
        normalize_entry(entry),
        attempt=attempt,
    )
    return attempt


async def identify(principal: Principal, cookie: str | None, *, new: bool) -> None:
    """Link only a first binding. Discard a returning user's provisional start."""
    if not enabled() or not cookie:
        return
    try:
        attempt = UUID(cookie)
    except ValueError:
        return
    if new:
        await _write(
            f"UPDATE onboarding SET person_id = {{}}, verified = {NOW} WHERE id = {{}} AND person_id IS NULL",
            principal.person_id,
            attempt,
            principal=principal,
            attempt=attempt,
        )
    else:
        await _write(
            "DELETE FROM onboarding WHERE id = {} AND person_id IS NULL",
            attempt,
            attempt=attempt,
        )


async def saved(principal: Principal) -> None:
    """Call only for a durable file or user-directed note write."""
    if enabled():
        await _write(
            f"UPDATE onboarding SET saved = {NOW} WHERE person_id = {{}} AND saved IS NULL AND {NOW} < started + interval '14 days'",
            principal.person_id,
            principal=principal,
        )


def client_family() -> str | None:
    """Map MCP initialize metadata to a fixed vocabulary. Ignore unknown clients."""
    from fastmcp.server.dependencies import get_context

    try:
        name = get_context().session.client_params.clientInfo.name.lower()
    except (RuntimeError, AttributeError):
        return None
    for family in ("claude", "chatgpt", "codex", "cursor", "gemini", "copilot"):
        if family in name:
            return family
    return "chatgpt" if "openai" in name else None


async def successful_call(principal: Principal, hit: bool) -> None:
    """Track first successful assistant use, first search hit and repeat use."""
    if not enabled():
        return
    family = client_family()
    await _write(
        f"""UPDATE onboarding SET
        connected = coalesce(connected, {NOW}),
        first_client = coalesce(first_client, {{}}::text),
        second_client = CASE WHEN first_client <> {{}}::text THEN coalesce(second_client, {NOW}) ELSE second_client END,
        recalled = CASE WHEN {{}} THEN coalesce(recalled, {NOW}) ELSE recalled END,
        returned_recall = CASE WHEN {{}} AND recalled IS NOT NULL AND {NOW} >= started + interval '7 days'
            THEN coalesce(returned_recall, {NOW}) ELSE returned_recall END,
        returned = CASE WHEN {NOW} >= started + interval '7 days' THEN coalesce(returned, {NOW}) ELSE returned END
        WHERE person_id = {{}} AND {NOW} < started + interval '14 days'
        AND (connected IS NULL OR ({{}} AND recalled IS NULL) OR
             (second_client IS NULL AND {{}}::text IS DISTINCT FROM first_client AND {{}}::text IS NOT NULL)
             OR ({{}} AND recalled IS NOT NULL AND returned_recall IS NULL AND {NOW} >= started + interval '7 days')
             OR (returned IS NULL AND {NOW} >= started + interval '7 days'))""",
        family,
        family,
        hit,
        hit,
        principal.person_id,
        hit,
        family,
        family,
        hit,
        principal=principal,
    )


async def feedback_status(principal: Principal) -> dict:
    """Expose the prompt state to the signed-in person only."""
    if not enabled():
        return {}
    rows = await _write(
        f"""SELECT recalled IS NOT NULL AS ready, confirmed IS NOT NULL AS confirmed FROM onboarding
        WHERE person_id = {{}} AND declined IS NULL
        AND {NOW} < started + interval '14 days'""",
        principal.person_id,
        principal=principal,
    )
    if rows and rows[0]["confirmed"]:
        return {"confirmed": True}
    return {"feedback": "ask" if rows[0]["ready"] else "waiting"} if rows else {}


async def respond(principal: Principal, useful: bool) -> bool:
    """Record the first answer only, after a nonempty recall."""
    if not enabled():
        return False
    column = "confirmed" if useful else "declined"
    return bool(
        await _write(
            f"""UPDATE onboarding SET {column} = {NOW}
        WHERE person_id = {{}} AND recalled IS NOT NULL AND confirmed IS NULL
        AND declined IS NULL AND {NOW} < started + interval '14 days' RETURNING id""",
            principal.person_id,
            principal=principal,
        )
    )


async def purge() -> None:
    """Retire measurement data even after collection stops."""
    await Onboarding.raw("SELECT reef_purge_onboarding()")
