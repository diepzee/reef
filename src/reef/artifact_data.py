"""Artifact storage stays outside memory, tool output and telemetry."""

import hashlib
import json
import re
from uuid import UUID

from reef.access import Principal, arm
from reef.db import retry_deadlock, transaction_scope
from reef.models import ArtifactData

MESSAGES = {
    "not_found": "Saved data is not available for this artifact.",
    "data_consent": "Allow the people who made or changed this artifact before reading or saving data.",
    "data_read_only": "You may read shared data but may not change it.",
    "data_key": "Use a key of 1 to 200 characters without whitespace, slashes or quotes.",
    "data_value": "A value must be text of at most 100,000 UTF-8 bytes.",
    "data_full": "Saved data has reached 1,000 entries or 5 MB. Erase some entries first.",
    "rate_limited": "You have tried to read or change saved data 300 times in a minute. Wait before trying again.",
    "version_conflict": "The artifact version changed. Reload before using saved data.",
}


class DataRefused(Exception):
    """A fixed message that never contains a key, value or database detail."""

    def __init__(self, code: str) -> None:
        """Keep the known refusal code.

        :param code: the safe reason
        """
        self.code = code
        super().__init__(MESSAGES[code])


def _id(value: str | UUID | None) -> UUID | None:
    """Parse an identifier without reflecting malformed input.

    :param value: an optional identifier
    :returns: its UUID, or none
    """
    try:
        return UUID(str(value)) if value is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


async def _query(sql: str, *values) -> dict | None:
    """Run fixed SQL with bound values, without logging any input.

    :param sql: the fixed statement
    :param values: its separately bound parameters
    :returns: the decoded result
    """
    rows = await ArtifactData.raw(sql, *values)
    value = rows[0]["result"]
    return json.loads(value) if isinstance(value, str) else value


def _answer(value: dict | None) -> dict | None:
    """Raise only after the operation's counter has committed.

    :param value: the database result
    :returns: the successful result
    """
    if value is not None and value.get("error") in MESSAGES:
        raise DataRefused(value["error"])
    return value


def _text(value: object) -> str | None:
    """Normalize invalid PostgreSQL text without discarding the request counter.

    :param value: an untrusted JSON field
    :returns: valid UTF-8 text without NUL, otherwise none
    """
    if not isinstance(value, str) or "\0" in value:
        return None
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return value


async def operate(
    principal: Principal,
    *,
    artifact: str | UUID | None = None,
    share: str | UUID | None = None,
    version: int | None = None,
    op: str | None = None,
    key: str | None = None,
    value: str | None = None,
    prefix: str | None = None,
    shared: bool = False,
) -> dict | None:
    """Apply one call under the artifact lock and count refusals as well.

    :param principal: the signed-in person
    :param artifact: the member artifact id
    :param share: the named grant id, instead of artifact
    :param version: the version running in the frame
    :param op: get, set, delete or list
    :param key: the key, except for list
    :param value: text to save
    :param prefix: an optional list prefix
    :param shared: whether to use the shared bucket
    :returns: the storage call's answer
    """

    async def run() -> dict | None:
        """Make one attempt, which holds every lock and nothing else.

        :returns: the database result
        """
        async with transaction_scope():
            await arm(principal)
            return await _query(
                "SELECT reef_data_operation({}, {}, {}, {}, {}, {}, {}, {}) AS result",
                _id(artifact),
                _id(share),
                version if type(version) is int and 0 < version < 2**31 else None,
                _text(op),
                _text(key),
                _text(value),
                _text(prefix)
                if _text(prefix) is not None
                else (None if prefix is None else " "),
                shared if type(shared) is bool else None,
            )

    # Deleting an account takes the same locks from the other side.
    result = await retry_deadlock(run)
    return _answer(result)["result"]


async def control(
    principal: Principal,
    *,
    artifact: str | UUID | None = None,
    share: str | UUID | None = None,
    version: int | None = None,
    action: str,
    shared: bool = False,
) -> None:
    """Allow, revoke or erase through live access without consuming the call budget.

    :param principal: the signed-in person
    :param artifact: the member artifact id
    :param share: the named grant id
    :param version: the version whose author is accepted, only for allow
    :param action: allow, revoke or erase
    :param shared: whether erasing the shared bucket
    """

    async def run() -> dict | None:
        """Make one attempt, which holds every lock and nothing else.

        :returns: the database result
        """
        async with transaction_scope():
            await arm(principal)
            return await _query(
                "SELECT reef_data_control({}, {}, {}, {}, {}) AS result",
                _id(artifact),
                _id(share),
                version if type(version) is int and 0 < version < 2**31 else None,
                action,
                shared,
            )

    # Deleting an account takes the same locks from the other side.
    result = await retry_deadlock(run)
    _answer(result)


async def consent(
    principal: Principal,
    *,
    artifact: str | UUID | None = None,
    share: str | UUID | None = None,
    version: int | None = None,
) -> None:
    """Accept the author of the version in use.

    :param principal: the signed-in reader
    :param artifact: the member artifact id
    :param share: the named grant id
    :param version: the version the reader accepted
    """
    await control(
        principal, artifact=artifact, share=share, version=version, action="allow"
    )


async def metadata(
    principal: Principal,
    *,
    artifact: str | UUID | None = None,
    share: str | UUID | None = None,
) -> dict | None:
    """Return consent status, never stored data or a named share's author.

    :param principal: the signed-in reader
    :param artifact: the member artifact id
    :param share: the named grant id
    :returns: the status or none for an artifact without data
    """
    async with transaction_scope():
        await arm(principal)
        result = await _query(
            "SELECT reef_data_metadata({}, {}) AS result", _id(artifact), _id(share)
        )
    return _answer(result)


async def link_data(token: str, version: int) -> dict:
    """Read an opted-in link's entire shared bucket, without a session.

    :param token: the bearer token from the body
    :param version: the version displayed by the link
    :returns: a map of shared values
    """
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise DataRefused("not_found")
    async with transaction_scope():
        result = await _query(
            "SELECT reef_link_data({}, {}) AS result",
            hashlib.sha256(token.encode()).hexdigest(),
            version if type(version) is int and 0 < version < 2**31 else None,
        )
    return _answer(result)


async def export_data(
    principal: Principal, spaces: list[UUID], *, personal: bool = True
) -> list[dict]:
    """Export own data even after access ends, and shared data of current spaces.

    :param principal: the account whose export was requested
    :param spaces: the spaces included in this export
    :param personal: whether this is an account-wide export
    :returns: portable values without other people's personal buckets
    """
    async with transaction_scope():
        await arm(principal)
        return await _query(
            "SELECT reef_data_export({}, {}) AS result", spaces, personal
        )
