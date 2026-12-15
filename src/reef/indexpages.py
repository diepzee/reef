"""Copyable, snapshot-checked continuations for the assistant's index.

A cursor is read-only routing information, not an access token. Its checksum
detects copy mistakes and binds it to the reader; every call still rebuilds
the readable index under row security. No secret, cache or stored snapshot
is needed. Versions and visible metadata detect changes before an offset
is used. The overview's listed positions travel with the cursor so changes
in usage ranking cannot silently repeat or skip an entry.
"""

import base64
import hashlib
import json
from dataclasses import dataclass, replace

from reef.indexbudget import budget_index, index_chars
from reef.methods import MethodError

OMITTED = "Protocol and persona omitted; load_index() returns them again."
GUIDE = "Use recall for questions; copy next into load_index to inspect more."
CHANGED = (
    "Memory changed; this is the first page again. Discard the previous traversal."
)


@dataclass(frozen=True)
class Cursor:
    """The scope, snapshot and next position in a reader's ordered index."""

    space: str | None
    folder: str | None
    snapshot: str
    offset: int = 0
    excluded: tuple[int, ...] = ()


def encode_cursor(cursor: Cursor, reader: str) -> str:
    """Encode a continuation with a reader-bound copy-integrity checksum."""
    payload = json.dumps(
        [
            1,
            cursor.space,
            cursor.folder,
            cursor.snapshot,
            cursor.offset,
            cursor.excluded,
        ],
        separators=(",", ":"),
    ).encode()
    encoded = base64.urlsafe_b64encode(payload).rstrip(b"=").decode()
    checksum = hashlib.sha256(reader.encode() + payload).hexdigest()[:16]
    return f"{encoded}.{checksum}"


def decode_cursor(token: str, reader: str) -> Cursor:
    """Refuse malformed, edited or other-reader cursors before reading scope."""
    try:
        if not isinstance(token, str) or not 1 <= len(token) <= 32_768:
            raise ValueError
        encoded, checksum = token.split(".")
        payload = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
        )
        if hashlib.sha256(reader.encode() + payload).hexdigest()[:16] != checksum:
            raise ValueError
        version, space, folder, snapshot, offset, excluded = json.loads(payload)
        if (
            type(version) is not int
            or version != 1
            or (space is not None and not isinstance(space, str))
            or (folder is not None and not isinstance(folder, str))
            or (folder is not None and space is None)
            or not isinstance(snapshot, str)
            or len(snapshot) != 32
            or type(offset) is not int
            or offset < 0
            or not isinstance(excluded, list)
            or any(type(n) is not int or n < 0 for n in excluded)
            or excluded != sorted(set(excluded))
        ):
            raise ValueError
        cursor = Cursor(space, folder, snapshot, offset, tuple(excluded))
        if encode_cursor(cursor, reader) != token:
            raise ValueError
        return cursor
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise MethodError("invalid_index_cursor") from None


def snapshot_of(index: dict, shaped: list[dict], aliases: dict, budget: int) -> str:
    """Fingerprint versions, access, metadata and budget, excluding use ranking."""
    canonical = {
        "spaces": [
            {
                **space,
                "attachments": sorted(space["attachments"], key=lambda f: f["key"]),
            }
            for space in sorted(index["spaces"], key=lambda s: s["alias"])
        ],
        "shaped": sorted(shaped, key=lambda s: s["alias"]),
        "aliases": sorted((str(key), value) for key, value in aliases.items()),
        "budget": budget,
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()[
        :32
    ]


def _entries(shaped: list[dict]) -> list[tuple[str, str]]:
    """Order by alias and path independently of relevance and database order."""
    return sorted(
        (space["alias"], line) for space in shaped for line in space["engrams"]
    )


def _notice(continuation: bool, changed: bool) -> str:
    """Keep the workflow and any restart explicit in every partial answer."""
    return " ".join(
        part
        for part in (CHANGED if changed else "", OMITTED if continuation else "", GUIDE)
        if part
    )


def overview(
    shaped: list[dict],
    ranked: list[tuple[str, dict]],
    cursor: Cursor,
    reader: str,
    budget: int,
    *,
    continuation: bool = False,
    changed: bool = False,
) -> dict:
    """Reserve continuation space before selecting the overview's whole lines."""
    entries = _entries(shaped)
    allowance = budget
    while allowance >= 0:
        result = budget_index(shaped, ranked, "", allowance)
        included = {
            (space["alias"], line)
            for space in result["spaces"]
            for line in space["engrams"]
        }
        excluded = tuple(n for n, entry in enumerate(entries) if entry in included)
        result["notice"] = _notice(continuation, changed)
        result["remaining"] = len(entries) - len(excluded)
        if changed:
            result["error"] = "index_changed"
        if result["remaining"]:
            result["next"] = {
                "cursor": encode_cursor(
                    replace(cursor, offset=0, excluded=excluded), reader
                )
            }
        excess = index_chars(result) - budget
        if excess <= 0:
            return result
        allowance -= excess
    raise MethodError("index_budget_too_small")


def page(
    shaped: list[dict],
    cursor: Cursor,
    reader: str,
    budget: int,
    *,
    changed: bool = False,
) -> dict:
    """Return complete rows, with exact remaining counts and forward progress.

    If one row's description or title cannot fit even on an empty page, its
    path alone is returned. Consent metadata and paths are never truncated.
    If even those cannot fit, refuse clearly instead of losing the row.
    """
    entries = _entries(shaped)
    if cursor.offset > len(entries) or any(n >= len(entries) for n in cursor.excluded):
        raise MethodError("invalid_index_cursor")
    excluded = set(cursor.excluded)
    remaining = sum(n not in excluded for n in range(cursor.offset, len(entries)))
    result = {"spaces": [], "notice": _notice(True, changed), "remaining": remaining}
    if changed:
        result["error"] = "index_changed"
    metadata = {s["alias"]: {**s, "engrams": []} for s in shaped}
    if not entries:
        result["spaces"] = list(metadata.values())
    by_alias = {}
    listed = 0

    for n in range(cursor.offset, len(entries)):
        if n in excluded:
            continue
        previous_next = result.get("next")
        alias, line = entries[n]
        fresh_space = alias not in by_alias
        if fresh_space:
            by_alias[alias] = {**metadata[alias], "engrams": []}
            result["spaces"].append(by_alias[alias])
        target = by_alias[alias]["engrams"]
        target.append(line)
        result["remaining"] = remaining - 1
        if remaining > 1:
            result["next"] = {
                "cursor": encode_cursor(replace(cursor, offset=n + 1), reader)
            }
        else:
            result.pop("next", None)
        if index_chars(result) > budget and not listed:
            target[-1] = line.split(" | ", 1)[0] + " | (use open for details)"
        if index_chars(result) > budget:
            target.pop()
            if fresh_space:
                result["spaces"].pop()
                by_alias.pop(alias)
            if not listed:
                raise MethodError("index_budget_too_small")
            result["remaining"] = remaining
            result["next"] = previous_next
            break
        remaining -= 1
        listed += 1
    if index_chars(result) > budget:
        raise MethodError("index_budget_too_small")
    return result
