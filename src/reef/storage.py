"""Read private storage totals and retire abandoned upload reservations."""

from reef.access import Principal
from reef.models import AccountStorage
from reef.storage_schema import DEFAULT_LIMIT


async def account_usage(principal: Principal) -> dict:
    """Return the signed-in owner's aggregate; RLS also enforces that boundary."""
    row = (
        await AccountStorage.objects()
        .where(AccountStorage.person_id == principal.person_id)
        .first()
    )
    used = row.used_bytes if row else 0
    limit = row.limit_bytes if row else DEFAULT_LIMIT
    return {
        "used_bytes": used,
        "limit_bytes": limit,
        "remaining_bytes": max(0, limit - used),
    }


async def expire_reservations() -> int:
    """Release reservations after a day; a late completion must reserve again."""
    rows = await AccountStorage.raw("SELECT reef_expire_upload_reservations() AS count")
    return rows[0]["count"]
