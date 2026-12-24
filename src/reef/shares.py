"""Share one artifact without exposing the space it belongs to.

Each public function opens a transaction and binds the authenticated person.
Link tokens are returned only when made; stored hashes never leave this module.
"""

import hashlib
import re
import secrets
from datetime import UTC, datetime
from uuid import UUID

from asyncpg import PostgresError

from reef.access import (
    AccessDenied,
    Principal,
    arm,
    resolve_space,
    resolve_writable_space,
)
from reef.artifacts import ArtifactRefused, _refuse_unusable, _words, get_artifact
from reef.db import transaction_scope
from reef.engrams import PrivateContentLeak
from reef.leakguard import overlaps
from reef.models import ArtifactShare, Engram
from reef.share_schema import ACTIVE, SHARE_COLUMNS


class ShareRefused(Exception):
    """A fixed error code with no token, address or database error text."""

    def __init__(self, code: str = "share_unavailable") -> None:
        """Store only the safe code.

        :param code: the reason that can be shown to the caller
        """
        super().__init__(code)
        self.code = code


def _id(value: str | UUID) -> UUID | None:
    """Read an opaque identifier without echoing invalid input.

    :param value: the supplied identifier
    :returns: a UUID or None
    """
    try:
        return UUID(str(value))
    except ValueError:
        return None


def _payload(row: dict) -> dict:
    """Convert safe database fields for a response or export.

    :param row: a row from an explicit safe projection
    :returns: JSON-compatible fields
    """
    return {
        key: (
            value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        ).isoformat()
        if isinstance(value, datetime)
        else str(value)
        if isinstance(value, UUID)
        else value
        for key, value in row.items()
    }


async def _query(sql: str, *values) -> list[dict]:
    """Run a parameterized query without exposing database error details.

    :param sql: the fixed query
    :param values: values bound separately, never logged
    :raises ShareRefused: a fixed refusal code
    :returns: database rows
    """
    try:
        return await ArtifactShare.raw(sql, *values)
    except PostgresError as error:
        if error.sqlstate == "P0001" and error.message in {
            "version_conflict",
            "artifact_title",
            "artifact_description",
            "artifact_source",
        }:
            raise ArtifactRefused(error.message) from None
        if error.sqlstate == "P0001" and error.message in {"share_limit", "share_data"}:
            raise ShareRefused(error.message) from None
        if (
            error.sqlstate == "23503"
            and error.constraint_name == "artifact_share_version"
        ) or (
            error.sqlstate == "42501"
            and sql.startswith("INSERT INTO artifact_shares")
            and error.message
            == 'new row violates row-level security policy for table "artifact_shares"'
        ):
            raise ShareRefused() from None
        raise


async def make_share(
    principal: Principal,
    alias: str,
    artifact: str,
    *,
    email: str | None = None,
    level: str = "view",
    version: int | None = None,
    expires_at: datetime | None = None,
    shows_data: bool = False,
) -> dict:
    """Make a named grant or a view-only link as a space writer.

    :param principal: the authenticated writer
    :param alias: their space name
    :param artifact: the artifact id
    :param email: a verified address to match later; None makes a link
    :param level: view, comment, edit or contribute; links can only view
    :param version: a fixed version, or None for current-only access
    :param shows_data: whether a link exposes saved shared data
    :param expires_at: an optional UTC end time
    :raises ShareRefused: invalid arguments or an unavailable artifact
    :returns: safe share fields, plus the token once for a link
    """
    if (
        level not in {"view", "comment", "edit", "contribute"}
        or (email is None and level != "view")
        or (level in {"edit", "contribute"} and version is not None)
        or type(shows_data) is not bool
        or (shows_data and email is not None)
    ):
        raise ShareRefused("share_level")
    if version is not None and (type(version) is not int or version < 1):
        raise ShareRefused("share_version")
    if email is not None:
        email = email.strip().lower()
        if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+", email):
            raise ShareRefused("share_address")
    if expires_at is not None:
        if expires_at.tzinfo is not None:
            expires_at = expires_at.astimezone(UTC).replace(tzinfo=None)
        if expires_at <= datetime.now(UTC).replace(tzinfo=None):
            raise ShareRefused("share_end")
    async with transaction_scope():
        await resolve_writable_space(principal, alias)
        item = await get_artifact(principal, alias, artifact)
        if item is None or item.shares_blocked_at is not None:
            raise ShareRefused()
        token = secrets.token_urlsafe(32) if email is None else None
        digest = hashlib.sha256(token.encode()).hexdigest() if token else None
        rows = await _query(
            f"INSERT INTO artifact_shares (id, artifact_id, recipient_email, token_hash, level, version, expires_at, created_by, shows_data) VALUES (gen_random_uuid(), {{}}, {{}}, {{}}, {{}}, {{}}, {{}}, {{}}, {{}}) RETURNING {SHARE_COLUMNS}",
            item.id,
            email,
            digest,
            level,
            version,
            expires_at,
            principal.person_id,
            shows_data,
        )
        result = _payload(rows[0])
        if token:
            result["token"] = token
        return result


async def list_shares(principal: Principal, alias: str, artifact: str) -> list[dict]:
    """List a space's grants without any token or token hash.

    :param principal: the authenticated member
    :param alias: their space name
    :param artifact: the artifact id
    :returns: safe management fields, including the operator block
    """
    async with transaction_scope():
        item = await get_artifact(principal, alias, artifact)
        if item is None:
            return []
        rows = await _query(
            f"SELECT {SHARE_COLUMNS} FROM artifact_shares WHERE artifact_id = {{}} ORDER BY created_at, id",
            item.id,
        )
        return [_payload(row | {"blocked_at": item.shares_blocked_at}) for row in rows]


async def stop_share(principal: Principal, share: str | UUID) -> bool:
    """Stop a grant as any current writer of its space.

    :param principal: the authenticated writer
    :param share: the share id
    :returns: whether this caller could stop the share
    """
    identifier = _id(share)
    if identifier is None:
        return False
    async with transaction_scope():
        await arm(principal)
        rows = await _query(
            "UPDATE artifact_shares SET stopped_at = COALESCE(stopped_at, clock_timestamp() AT TIME ZONE 'UTC') WHERE id = {} RETURNING id",
            identifier,
        )
        return bool(rows)


async def read_by_token(token: str) -> dict | None:
    """Read exactly one covered version, or the same empty answer for any denial.

    :param token: the link token, never logged
    :returns: visitor-safe fields or None
    """
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    async with transaction_scope():
        rows = await _query("SELECT * FROM reef_link_artifact({})", digest)
    return _payload(rows[0]) if rows else None


async def read_shared(principal: Principal, share: str | UUID) -> dict | None:
    """Read a named share by its opaque id, rechecking the verified address.

    :param principal: the authenticated reader; the database reads their address
    :param share: the share id, never authority by itself
    :returns: visitor-safe fields or None
    """
    identifier = _id(share)
    if identifier is None:
        return None
    async with transaction_scope():
        await arm(principal)
        rows = await _query("SELECT * FROM reef_shared_artifact({})", identifier)
    return _payload(rows[0]) if rows else None


async def shared_with(principal: Principal) -> list[dict]:
    """List at most 200 source-free summaries, with known makers first.

    :param principal: the authenticated reader
    :returns: visitor-safe projections with opaque share ids
    """
    async with transaction_scope():
        await arm(principal)
        return [
            _payload({key: value for key, value in row.items() if key != "known_maker"})
            for row in await _query("SELECT * FROM reef_shared_artifacts()")
        ]


async def shared_index(principal: Principal) -> dict:
    """Name only shares from current space connections; count every other one.

    :param principal: the authenticated reader
    :returns: up to ten titles and refs, and an optional count without identities
    """
    async with transaction_scope():
        await arm(principal)
        rows = await _query("SELECT * FROM reef_shared_index()")
    known = [
        {"title": row["title"], "ref": "share:" + str(row["share_id"])}
        for row in rows
        if row["share_id"]
    ]
    others = rows[0]["other_count"] if rows else 0
    return ({"shared_with_you": known} if known else {}) | (
        {"shared_by_others": others} if others else {}
    )


async def shared_export(principal: Principal) -> list[dict]:
    """Export all covered versions, reading each source through its narrow grant.

    :param principal: the authenticated reader
    :returns: safe version projections, without the web list's cap
    """
    async with transaction_scope():
        await arm(principal)
        identifiers = await _query("SELECT * FROM reef_shared_export_ids()")
        result = []
        for row in identifiers:
            found = await read_shared(principal, row["share_id"])
            if found is not None:
                if found["level"] in {"comment", "edit", "contribute"}:
                    from reef.comments import all_comments

                    comments = await all_comments(
                        principal, "share:" + str(row["share_id"])
                    )
                    if comments:
                        found["comments"] = comments
                result.append(found)
        return result


async def dismiss_share(principal: Principal, share: str) -> bool:
    """Permanently stop a named grant as its recipient, including while blocked.

    :param principal: the authenticated recipient
    :param share: the opaque share id
    :returns: whether this person's share was stopped
    """
    identifier = _id(share)
    if identifier is None:
        return False
    async with transaction_scope():
        await arm(principal)
        return bool(
            await _query("SELECT * FROM reef_dismiss_shared_artifact({})", identifier)
        )


async def export_shares(principal: Principal, space_ids: list[UUID]) -> list[dict]:
    """Export grants from the requested member spaces, without credentials.

    :param principal: the authenticated member
    :param space_ids: the spaces included in this export
    :returns: safe management fields, including any operator block
    """
    if not space_ids:
        return []
    columns = ", ".join(f"s.{column}" for column in SHARE_COLUMNS.split(", "))
    async with transaction_scope():
        await arm(principal)
        rows = await _query(
            f"SELECT {columns}, a.shares_blocked_at AS blocked_at FROM artifact_shares s JOIN artifacts a ON a.id=s.artifact_id WHERE a.space_id = ANY({{}}) ORDER BY s.created_at, s.id",
            space_ids,
        )
        return [_payload(row) for row in rows]


async def live_shares(principal: Principal, alias: str, artifact: str) -> list[dict]:
    """List live grants only for someone who belongs to the artifact's space.

    :param principal: the authenticated member
    :param alias: their space name
    :param artifact: the artifact id
    :returns: safe management fields without link credentials
    """
    async with transaction_scope():
        item = await get_artifact(principal, alias, artifact)
        if item is None:
            return []
        columns = ", ".join(f"s.{column}" for column in SHARE_COLUMNS.split(", "))
        return [
            _payload(row)
            for row in await _query(
                f"SELECT {columns} FROM artifact_shares s JOIN artifacts a ON a.id=s.artifact_id WHERE a.id={{}} AND {ACTIVE} ORDER BY s.created_at, s.id",
                item.id,
            )
        ]


async def report_share(
    reason: str,
    *,
    token: str | None = None,
    principal: Principal | None = None,
    share: str | None = None,
) -> None:
    """Emit one fixed operator event for a live grant, without credential data.

    :param reason: deception, harmful, private or other
    :param token: a public link token, used only to compute its hash
    :param principal: the signed-in person for a named grant
    :param share: a named share id
    """
    from reef.telemetry import artifact_reported

    if reason not in {"deception", "harmful", "private", "other"}:
        return
    digest, identifier = None, None
    if token is not None:
        if (
            principal is not None
            or not isinstance(token, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
        ):
            return
        digest = hashlib.sha256(token.encode()).hexdigest()
    elif principal is not None and share is not None:
        identifier = _id(share)
        if identifier is None:
            return
    else:
        return
    async with transaction_scope():
        if principal is not None:
            await arm(principal)
        rows = await _query(
            "SELECT * FROM reef_report_artifact({}, {})", digest, identifier
        )
    if rows:
        artifact_reported(rows[0]["artifact_id"], rows[0]["share_kind"], reason)


async def _private_guard(principal: Principal, text: str, previous: str) -> None:
    """Apply the existing personal-copy check without resolving a foreign space.

    :param principal: the authenticated editor
    :param text: the proposed artifact's words
    :param previous: the visible version's words, exempt from the check
    :raises PrivateContentLeak: when the new text copies a personal engram
    """
    try:
        personal = await resolve_space(principal, "personal")
    except AccessDenied:
        return
    private = (
        await Engram.select(Engram.body)
        .where(Engram.space_id == personal.id, Engram.path != "meta/persona.md")
        .output(as_list=True)
    )
    if overlaps(text, previous, private):
        raise PrivateContentLeak(
            "This would copy a personal engram into a shared artifact. Share the engram with the person's approval first."
        )


async def edit_shared(
    principal: Principal,
    share: str | UUID,
    *,
    expected_version: int,
    title: str,
    description: str,
    source: str,
) -> dict | None:
    """Replace the visible current version through a live edit grant.

    :param principal: the authenticated editor
    :param share: the share id
    :param expected_version: the version the editor read
    :param title: the new title
    :param description: the new description
    :param source: the complete source, stored exactly
    :raises ArtifactRefused: invalid text or a stale version
    :returns: the new safe projection, or None for a missing edit grant
    """
    identifier = _id(share)
    if identifier is None:
        return None
    async with transaction_scope():
        current = await read_shared(principal, identifier)
        if current is None or current["level"] != "edit":
            return None
        _refuse_unusable(title, current["kind"], source, description)
        await _private_guard(
            principal,
            _words(title, description, source),
            _words(current["title"], current["description"], current["source"]),
        )
        rows = await _query(
            "SELECT * FROM reef_edit_shared_artifact({}, {}, {}, {}, {})",
            identifier,
            expected_version,
            title,
            description,
            source,
        )
        return _payload(rows[0]) if rows else None
