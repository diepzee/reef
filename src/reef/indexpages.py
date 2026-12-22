"""Bounded pages of direct engrams and immediate child folders.

Cursors describe a listing, not an authorization grant. Their checksum
detects copy mistakes; row security determines every response, even when a
different person copies a cursor. Only listing identities and the budget
invalidate offsets. Descriptions and other display text are live.
"""

import base64
import hashlib
import json
from dataclasses import dataclass, replace

from reef.indexbudget import budget_index, folder_lines, index_chars
from reef.methods import MethodError

OMITTED = "Protocol and persona omitted; load_index() returns them again."
GUIDE = "Use recall for questions. Expand child folders with space and folder."
NEXT = "Remaining counts unlisted entries; copy next into load_index."
NO_PAGES = (
    "Remaining counts unlisted entries. A page cannot fit a space's member"
    " list, so there is no next; use recall, or load_index with a space and folder."
)
LAST_RESORT = "Index details omitted; use recall or load_index with a space and folder."
RESTARTS = {
    "index_changed": "This listing changed; this is its first page again. Discard the previous traversal.",
    "space_unavailable": "This space reference no longer matches; here is the overview of your readable spaces.",
}

# Keep a valid page usable when it must also explain a restart.
RESTART_RESERVE = max(
    len(text) + len(json.dumps({"error": code})) + 3 for code, text in RESTARTS.items()
)


@dataclass(frozen=True)
class Cursor:
    """The scope, listing fingerprint and next position."""

    space: str | None
    folder: str | None
    snapshot: str
    offset: int = 0
    excluded: tuple[int, ...] = ()


@dataclass(frozen=True)
class Entry:
    """An immediate listing entry; folder descriptions never affect order."""

    alias: str
    key: str
    path: str
    line: str


def encode_cursor(cursor: Cursor) -> str:
    """Encode a copyable reference with an accidental-edit checksum.

    :param cursor: listing position
    :returns: opaque reference, carrying no access authority
    """
    payload = json.dumps(
        [
            2,
            cursor.space,
            cursor.folder,
            cursor.snapshot,
            cursor.offset,
            cursor.excluded,
        ],
        separators=(",", ":"),
    ).encode()
    encoded = base64.urlsafe_b64encode(payload).rstrip(b"=").decode()
    return f"{encoded}.{hashlib.sha256(payload).hexdigest()[:16]}"


def decode_cursor(token: str) -> Cursor:
    """Check syntax and copy integrity, never authorization.

    :param token: reference copied from a response
    :returns: parsed listing position
    :raises MethodError: invalid_index_cursor for an invalid reference
    """
    try:
        if not isinstance(token, str) or not 1 <= len(token) <= 32_768:
            raise ValueError
        encoded, checksum = token.split(".")
        payload = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
        )
        if hashlib.sha256(payload).hexdigest()[:16] != checksum:
            raise ValueError
        version, space, folder, snapshot, offset, excluded = json.loads(payload)
        if (
            type(version) is not int
            or version != 2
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
        if encode_cursor(cursor) != token:
            raise ValueError
        return cursor
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise MethodError("invalid_index_cursor") from None


def listing(
    shaped: list[dict], ranked: list[tuple[str, dict]], folder: str
) -> list[Entry]:
    """List direct engrams and child folders, without flattening a subtree.

    :param shaped: readable spaces and formatted engram lines
    :param ranked: readable index rows in relevance order, for folder labels
    :param folder: normalized prefix, including trailing slash
    :returns: immediate entries in stable alias/path order
    """
    entries = []
    for space in shaped:
        if not space["engrams"]:
            entries.append(Entry(space["alias"], "spaces", "", ""))
        for line in space["engrams"]:
            path = line.split(" | ", 1)[0]
            if "/" not in path[len(folder) :]:
                entries.append(
                    Entry(
                        space["alias"],
                        "engrams",
                        path,
                        line,
                    )
                )
    entries.extend(
        Entry(alias, "folders", line.split(" | ", 1)[0], line)
        for alias, line in folder_lines(ranked, folder, set())
    )
    return sorted(entries, key=lambda entry: (entry.alias, entry.path))


def snapshot_of(entries: list[Entry], scope_ids: dict, budget: int) -> str:
    """Fingerprint only listing identity and order.

    Edits, folder labels, counts and descriptions may refresh without a
    restart when paths and listing membership stay the same.
    Space IDs prevent the same alias naming someone else's space from matching.

    :param entries: ordered immediate entries
    :param scope_ids: only the readable aliases and space IDs in this view
    :param budget: current character limit
    :returns: fingerprint of this listing, not its surrounding memory
    """
    identity = [
        sorted((alias, str(space_id)) for alias, space_id in scope_ids.items()),
        [(entry.alias, entry.key, entry.path) for entry in entries],
        budget,
    ]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:32]


def _notice(continuation: bool, error: str | None, remaining: int) -> str:
    """Describe only actions that the current response offers.

    :param continuation: whether protocol and persona were omitted
    :param error: optional restart reason
    :param remaining: number of undisplayed listing entries
    :returns: short workflow guidance
    """
    return " ".join(
        part
        for part in (
            RESTARTS.get(error, ""),
            OMITTED if continuation else "",
            GUIDE,
            NEXT if remaining else "",
        )
        if part
    )


def _metadata(space: dict) -> dict:
    """Keep the complete consent metadata while starting empty lists.

    :param space: shaped readable space
    :returns: space with empty engram and folder lists
    """
    return {**space, "engrams": [], "folders": []}


def _compact_line(entry: Entry) -> str:
    """Keep the complete path and the action that reads its details.

    :param entry: listing row whose description cannot fit
    :returns: a usable complete reference with a short instruction
    """
    action = "open" if entry.key == "engrams" else "load_index with space and folder"
    return entry.path + f" | (use {action} for details)"


def validate_page_sizes(
    shaped: list[dict], entries: list[Entry], cursor: Cursor, budget: int
) -> None:
    """Refuse explicit pages whose complete consent metadata cannot fit.

    :param shaped: readable spaces, with complete consent metadata
    :param entries: immediate entries that pages must be able to expose
    :param cursor: current listing reference
    :param budget: serialized character limit
    :raises MethodError: index_budget_too_small if a minimal page cannot fit
    """
    by_alias = {space["alias"]: space for space in shaped}
    # Reserve the actual continuation, including overview exclusions.
    next_call = {"cursor": encode_cursor(replace(cursor, offset=len(entries)))}
    for entry in entries:
        space = _metadata(by_alias[entry.alias])
        if entry.key != "spaces":
            space[entry.key] = [_compact_line(entry)]
        minimal = {
            "spaces": [space],
            "notice": _notice(True, None, 1),
            "remaining": len(entries),
            "next": next_call,
        }
        if index_chars(minimal) > budget:
            raise MethodError("index_budget_too_small")
    for space in shaped:
        if (
            index_chars(
                {
                    "spaces": [_metadata(space)],
                    "notice": _notice(True, None, 0),
                    "remaining": 0,
                }
            )
            > budget
        ):
            raise MethodError("index_budget_too_small")


def overview(
    shaped: list[dict],
    ranked: list[tuple[str, dict]],
    entries: list[Entry],
    cursor: Cursor,
    budget: int,
    *,
    continuation: bool = False,
    error: str | None = None,
) -> dict:
    """Keep orientation previews and child-folder navigation, then offer pages.

    :param shaped: readable formatted spaces
    :param ranked: readable engrams in relevance order
    :param entries: immediate listing entries
    :param cursor: first position in this listing
    :param budget: character limit excluding protocol
    :param continuation: whether this response omits protocol/persona
    :param error: optional explicit restart reason
    :returns: bounded overview and a continuation for its unlisted entries
    """
    if continuation:
        budget -= RESTART_RESERVE if error is None else 0
        validate_page_sizes(shaped, entries, cursor, budget)
    else:
        # Startup must deliver the protocol, even with an unusable roster.
        complete = shaped
        shaped = [
            {
                "alias": space["alias"],
                "details_omitted": True,
                "engrams": space["engrams"],
            }
            if index_chars({"spaces": [_metadata(space)]}) + 400 > budget
            else space
            for space in shaped
        ]
    allowance = budget
    prefix = (cursor.folder or "").rstrip("/")
    prefix = prefix + "/" if prefix else ""
    while allowance >= 0:
        result = budget_index(shaped, ranked, prefix, allowance)
        included = {
            (space["alias"], key, line.split(" | ", 1)[0])
            for space in result["spaces"]
            for key in ("engrams", "folders")
            for line in space[key]
        }
        previews = {(alias, path) for alias, key, path in included if key == "engrams"}
        uncovered = {
            (alias, line.split(" | ", 1)[0])
            for alias, line in folder_lines(ranked, prefix, previews)
        }
        shown_spaces = {space["alias"] for space in result["spaces"]}
        excluded = tuple(
            n
            for n, entry in enumerate(entries)
            if (entry.alias, entry.key, entry.path) in included
            or (entry.key == "folders" and (entry.alias, entry.path) not in uncovered)
            or (entry.key == "spaces" and entry.alias in shown_spaces)
        )
        result["remaining"] = len(entries) - len(excluded)
        result["notice"] = _notice(continuation, error, result["remaining"])
        if not continuation and (
            len(shown_spaces) < len(shaped)
            or any(space.get("details_omitted") for space in result["spaces"])
        ):
            result["notice"] += (
                " Space details omitted; see members in Reef before writing."
                " Use load_index(space=...) for a space or recall for entries."
            )
        if error:
            result["error"] = error
        if result["remaining"]:
            position = replace(cursor, offset=0, excluded=excluded)
            result["next"] = {"cursor": encode_cursor(position)}
            if continuation:
                validate_page_sizes(shaped, entries, position, budget)
            else:
                # Offer only a reference that the next call can serve. A page
                # carries every member list in full and refuses when one
                # cannot fit, so do not send the caller there.
                try:
                    validate_page_sizes(
                        complete, entries, position, budget - RESTART_RESERVE
                    )
                except MethodError:
                    del result["next"]
                    result["notice"] = result["notice"].replace(NEXT, NO_PAGES)
        excess = index_chars(result) - budget
        if excess <= 0:
            return result
        allowance -= excess
    if not continuation:
        # Name as many spaces as fit, so the notice's advice can be followed.
        result = {"spaces": [], "remaining": len(entries), "notice": LAST_RESORT}
        for space in shaped:
            result["spaces"].append(
                {
                    "alias": space["alias"],
                    "details_omitted": True,
                    "engrams": [],
                    "folders": [],
                }
            )
            if index_chars(result) > budget:
                result["spaces"].pop()
                break
        return result
    raise MethodError("index_budget_too_small")


def page(
    shaped: list[dict],
    entries: list[Entry],
    cursor: Cursor,
    budget: int,
    *,
    error: str | None = None,
) -> dict:
    """Page direct entries, preserving full paths and consent information.

    :param shaped: readable spaces with complete metadata
    :param entries: ordered direct engrams and immediate child folders
    :param cursor: verified listing position
    :param budget: serialized character limit
    :param error: optional explicit restart reason
    :returns: page with an exact remaining count and next only when needed
    :raises MethodError: invalid_index_cursor or index_budget_too_small
    """
    budget -= RESTART_RESERVE if error is None else 0
    validate_page_sizes(shaped, entries, cursor, budget)
    if cursor.offset > len(entries) or any(n >= len(entries) for n in cursor.excluded):
        raise MethodError("invalid_index_cursor")
    excluded = set(cursor.excluded)
    remaining = sum(n not in excluded for n in range(cursor.offset, len(entries)))
    result = {
        "spaces": [],
        "notice": _notice(True, error, remaining),
        "remaining": remaining,
    }
    if error:
        result["error"] = error
    metadata = {s["alias"]: _metadata(s) for s in shaped}
    if not entries:
        result["spaces"] = list(metadata.values())
    by_alias = {}
    listed = 0
    for n in range(cursor.offset, len(entries)):
        if n in excluded:
            continue
        previous_next = result.get("next")
        previous_notice = result["notice"]
        entry = entries[n]
        fresh_space = entry.alias not in by_alias
        if fresh_space:
            by_alias[entry.alias] = _metadata(metadata[entry.alias])
            result["spaces"].append(by_alias[entry.alias])
        target = by_alias[entry.alias].get(entry.key)
        if target is not None:
            target.append(entry.line)
        result["remaining"] = remaining - 1
        result["notice"] = _notice(True, error, remaining - 1)
        if remaining > 1:
            result["next"] = {"cursor": encode_cursor(replace(cursor, offset=n + 1))}
        else:
            result.pop("next", None)
        if index_chars(result) > budget and not listed and target is not None:
            target[-1] = _compact_line(entry)
        if index_chars(result) > budget:
            if target is not None:
                target.pop()
            if fresh_space:
                result["spaces"].pop()
                by_alias.pop(entry.alias)
            if not listed:
                raise MethodError("index_budget_too_small")
            result["remaining"] = remaining
            result["notice"] = previous_notice
            result["next"] = previous_next
            break
        remaining -= 1
        listed += 1
    if index_chars(result) > budget:
        raise MethodError("index_budget_too_small")
    return result
