"""Revocable browser/native devices. All operations run with the owner armed."""

from datetime import UTC, datetime, timedelta
from math import ceil
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from starlette.requests import Request

from reef.access import Principal
from reef.models import BrowserSession, utc_now
from reef.web.requests import Unauthenticated
from reef.web.session import (
    REMEMBERED_MAX_LIFETIME_SECONDS,
    REMEMBERED_TTL_SECONDS,
    SESSION_MAX_LIFETIME_SECONDS,
    SESSION_TTL_SECONDS,
    SessionData,
)


def device_label(user_agent: str) -> str:
    """Keep a coarse label, never the raw user-agent or an IP address."""
    ua = user_agent[:1000].lower()
    platform = next(
        (
            name
            for marker, name in (
                ("iphone", "iPhone"),
                ("ipad", "iPad"),
                ("android", "Android"),
                ("windows", "Windows"),
                ("macintosh", "Mac"),
                ("linux", "Linux"),
            )
            if marker in ua
        ),
        None,
    )
    browser = next(
        (
            name
            for marker, name in (
                ("edg", "Edge"),
                ("firefox", "Firefox"),
                ("fxios", "Firefox"),
                ("chrome", "Chrome"),
                ("crios", "Chrome"),
                ("safari", "Safari"),
            )
            if marker in ua
        ),
        "Browser",
    )
    return f"{browser} on {platform}" if platform else browser


def limits(remembered: bool) -> tuple[int, int]:
    """Return inactivity and absolute limits in seconds."""
    return (
        (REMEMBERED_TTL_SECONDS, REMEMBERED_MAX_LIFETIME_SECONDS)
        if remembered
        else (SESSION_TTL_SECONDS, SESSION_MAX_LIFETIME_SECONDS)
    )


def expires_at(row: dict) -> datetime:
    """Neither activity nor a changed preference resets the original sign-in."""
    idle, absolute = limits(row["remembered"])
    return min(
        row["last_seen_at"] + timedelta(seconds=idle),
        row["created_at"] + timedelta(seconds=absolute),
    )


async def create_device(principal: Principal, request: Request, epoch: int) -> dict:
    """Start a new ordinary sign-in after the provider has authenticated it."""
    now = utc_now()
    row = {
        "id": uuid4(),
        "person_id": principal.person_id,
        "epoch": epoch,
        "label": device_label(request.headers.get("user-agent", "")),
        "remembered": False,
        "created_at": now,
        "last_seen_at": now,
        "revoked_at": None,
    }
    await BrowserSession.insert(BrowserSession(**row))
    return row


async def resolve_device(
    principal: Principal, request: Request, session: SessionData
) -> dict:
    """Adopt a legacy session once, then lock and validate its stored authority.

    Legacy renewals share a stable issued-at value. Deriving an identifier
    from that signed value lets old copies meet the same revoked row instead
    of creating a fresh sign-in. The identifier is not a bearer credential.
    Stored-device cookies must never create a missing row.
    """
    key = session.device_id
    now = utc_now()
    if key is None:
        # Cookies without iat are long expired in production. Refuse them
        # rather than making an unrevocable chain whose identity changes.
        if session.issued_at is None:
            raise Unauthenticated
        key = uuid5(
            NAMESPACE_URL,
            f"reef-browser:{principal.person_id}:{session.epoch}:{session.issued_at}",
        )
        created = datetime.fromtimestamp(session.issued_at, UTC).replace(tzinfo=None)
        await BrowserSession.raw(
            "INSERT INTO browser_sessions (id, person_id, epoch, label, remembered, created_at, last_seen_at) "
            "VALUES ({}, {}, {}, {}, false, {}, {}) ON CONFLICT (id) DO NOTHING",
            key,
            principal.person_id,
            session.epoch,
            device_label(request.headers.get("user-agent", "")),
            created,
            now,
        )
    rows = await BrowserSession.raw(
        "SELECT * FROM browser_sessions WHERE id = {} AND person_id = {} FOR UPDATE",
        key,
        principal.person_id,
    )
    if not rows:
        raise Unauthenticated
    row = rows[0]
    if (
        row["epoch"] != session.epoch
        or row["revoked_at"] is not None
        or now >= expires_at(row)
    ):
        raise Unauthenticated
    # Lock serializes revocation against validation and prevents stale
    # renewals from restoring remembered state or extending a dead session.
    await BrowserSession.update({BrowserSession.last_seen_at: now}).where(
        BrowserSession.id == key
    )
    row["last_seen_at"] = now
    return row


def cookie_lifetime(row: dict) -> int:
    """Match cookie retention to the authoritative server-side deadline."""
    return max(0, ceil((expires_at(row) - utc_now()).total_seconds()))


async def list_devices(principal: Principal, current: dict) -> dict:
    """List live sessions for this person, with no credential material."""
    rows = (
        await BrowserSession.select()
        .where(
            (BrowserSession.person_id == principal.person_id)
            & (BrowserSession.epoch == current["epoch"])
            & BrowserSession.revoked_at.is_null()
        )
        .order_by(BrowserSession.last_seen_at, ascending=False)
    )
    now = utc_now()
    return {
        "devices": [
            {
                "id": str(row["id"]),
                "label": row["label"],
                "current": row["id"] == current["id"],
                "remembered": row["remembered"],
                "created_at": row["created_at"].isoformat() + "Z",
                "last_seen_at": row["last_seen_at"].isoformat() + "Z",
                "expires_at": expires_at(row).isoformat() + "Z",
            }
            for row in rows
            if now < expires_at(row)
        ]
    }


async def revoke_device(principal: Principal, key: UUID) -> None:
    """End only an owned session, also for copies of its cookie."""
    await BrowserSession.update({BrowserSession.revoked_at: utc_now()}).where(
        (BrowserSession.id == key) & (BrowserSession.person_id == principal.person_id)
    )
