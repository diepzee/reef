"""Optional explicit shared-use milestones, without content or freeform values."""

import logging
from uuid import UUID

from reef import onboarding
from reef.access import Principal, arm
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.models import SharedInvitation, SharedNoteWeek

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return onboarding.enabled() and get_settings().calls.shared_reuse


async def _write(principal: Principal, query: str, *args: object) -> bool:
    """Use the onboarding savepoint convention: analytics cannot abort an action."""
    if not enabled():
        return False
    try:
        async with transaction_scope():
            point = await DB.current_transaction.get().savepoint()
            try:
                await arm(principal)
                rows = await SharedNoteWeek.raw(query, *args)
                return bool(rows and rows[0]["recorded"])
            except Exception:
                await point.rollback_to()
                raise
            finally:
                await point.release()
    except Exception as error:  # noqa: BLE001
        logger.warning("Skipped shared-use measurement (%s)", type(error).__name__)
        return False


async def offered(principal: Principal, note_id: UUID, recipient_id: UUID) -> bool:
    """Only a successful explicit sharing confirmation is an invitation offer."""
    return await _write(
        principal, "SELECT reef_shared_offer({}, {}) AS recorded", note_id, recipient_id
    )


async def action(
    principal: Principal, note_id: UUID, kind: str, version: int | None = None
) -> bool:
    """No GET, MCP, search, preview, focus refresh or clipboard event calls this."""
    if kind not in {"accept", "open", "helpful", "not_helpful"}:
        return False
    return await _write(
        principal,
        "SELECT reef_shared_action({}, {}, {}) AS recorded",
        note_id,
        kind,
        version,
    )


async def export(principal: Principal) -> dict:
    """Only the recipient's own bounded records, even for a space owner."""
    offers = await SharedInvitation.select(
        SharedInvitation.space_id,
        SharedInvitation.note_id,
        SharedInvitation.offered,
        SharedInvitation.accepted,
        SharedInvitation.first_reuse,
        SharedInvitation.returned,
    ).where(SharedInvitation.person_id == principal.person_id)
    weeks = await SharedNoteWeek.select(
        SharedNoteWeek.space_id,
        SharedNoteWeek.note_id,
        SharedNoteWeek.week,
        SharedNoteWeek.opened,
        SharedNoteWeek.version,
        SharedNoteWeek.confirmed,
        SharedNoteWeek.declined,
    ).where(SharedNoteWeek.person_id == principal.person_id)
    return {"invitations": offers, "note_weeks": weeks}


async def purge() -> None:
    """Retention still runs when collection is switched off."""
    await SharedNoteWeek.raw("SELECT reef_purge_shared_reuse()")
