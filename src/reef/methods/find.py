"""Find: the methods an assistant reads memory with.

- :func:`load_index` starts a conversation: the operating protocol and the
  persona, then the budgeted index per space: engram lines and folder
  summaries, a count of files, and the space's members.
- :func:`recall` answers a question with passages, each saying where it
  comes from and giving a reference to open it.
- :func:`open` reads whole engrams and stored files by reference.
- :func:`catch_up` lists what changed in the caller's spaces.
- :func:`brief` prepares the assistant on a topic: the engrams that bear on
  it, and for a log only its last entries.

**References.** A reference names an engram or a file through the caller's
own name for its space: ``<space>/<path>`` for an engram,
``<space>/file/<key>`` for a file, ``<space>/artifact/<id>`` for an artifact.
Engram paths end in ``.md`` and file keys and artifact ids never do, which is
how they are told apart. A file reference may end in
``#page=N`` (N from 1): where a passage came from, and where :func:`open`
starts reading a long file. See :func:`_parse_ref`.

**Unreadable is not found.** :func:`open` answers a reference the caller may
not read exactly as it answers one to nothing at all. Row security hides the
first, the second does not exist, and both take the same path through the
code to the same answer.

Each method opens the short transactions it needs, armed for the caller.
:func:`recall` searches outside them, so no connection waits on the
embedding service or the reranker.
"""

import asyncio
import logging
import re
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from itertools import zip_longest
from uuid import UUID

from reef import filetext, indexpages, parts, searchlog, usage, workload
from reef.access import AccessDenied, Principal, accessible_spaces, alias_map, arm
from reef.activity import whats_new
from reef.artifacts import (
    ARTIFACT_PREFIX,
    artifact_links,
    artifacts_from,
    latest_artifacts,
    search_artifacts,
)
from reef.attachments import S3ObjectStore, get_attachment
from reef.config import get_settings
from reef.context import build_index, latest_editors
from reef.db import transaction_scope
from reef.engrams import get_engram, get_engram_as_of
from reef.gather_provenance import STALE_NOTICE, markings
from reef.indexbudget import index_chars, rank_main_engrams
from reef.links import links_of, replacement_refs
from reef.methods import Caller, MethodError, logs, method
from reef.methods.artifact_sharing import open_shared, share_id
from reef.methods.artifacts import read_artifact
from reef.models import AccessKind, Attachment, Engram, MemberRole, Membership, Space
from reef.protocol import build_instructions
from reef.search import search_engrams
from reef.shares import shared_index
from reef.spaces import member_names, space_owner
from reef.tags import tags_of

logger = logging.getLogger(__name__)

#: What follows the space in a reference to a file.
FILE_PREFIX = "file/"

#: The window :func:`catch_up` reports when it is given no moment, in words.
#: The same window :func:`reef.activity.whats_new` uses.
DEFAULT_WINDOW = "the last 7 days"

#: The most characters of text :func:`brief` returns in all.
BRIEF_BUDGET = 30_000

#: The most characters of one engram body :func:`brief` returns.
BRIEF_BODY_CHARS = 8_000

#: How many engrams :func:`brief` asks the ranking for.
BRIEF_ENGRAMS = 5

#: The fewest and most entries :func:`brief` returns from one log.
BRIEF_ENTRIES = (1, 100)

_PAGE_ANCHOR = re.compile(r"page=([0-9]{1,9})")
"""The one anchor a file reference may carry: ``page=`` and one to nine
digits. A leading zero is read as the number it spells (``page=01`` is 1); a
sign or more digits make the reference malformed."""

NOT_FOUND = "not_found"
"""The answer for a reference to nothing, or to something the caller may not read."""


@method("load_index")
async def load_index(
    caller: Caller,
    reason: str,
    space: str | None = None,
    folder: str | None = None,
    cursor: str | None = None,
    question: str | None = None,
    questions: list[str] | None = None,
    limit: int = 5,
) -> dict:
    """Return the operating protocol, the persona and the index, per space.

    The index has a character budget, apart from protocol and persona.
    Within it the old answer is unchanged. Past it, meta/ and the ten main
    engrams lead, with folder summaries for the rest. Files are not
    listed, only counted; an assistant finds them with :func:`recall` and
    reads them with :func:`open`. Each space also lists its members by
    display name, so the assistant knows who will read what it writes there,
    and says what the caller may do there and who owns it.

    Folder views preserve child-folder summaries. Continuations page only
    direct engrams and undisplayed child-folder lines. Their remaining count
    refers to those lines, not descendants behind a folder. Changed listing
    membership restarts explicitly; edits retaining paths and membership
    do not. Expansions omit protocol and persona.

    The web app's ``/api/index`` keeps the full :func:`reef.context.build_index`
    payload; this shaping is for assistants only.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param space: one space by the caller's alias, or all spaces
    :param folder: folder to page in that space; requires space; omits protocol
    :param cursor: copy from next, without space or folder; omits protocol
    :param question: optionally include recall results on the first call
    :param questions: several questions instead of one
    :param limit: total passages in the optional recall field
    :returns: on first calls, ``operating_protocol`` (protocol and persona), then
        ``spaces``. Each space has ``alias``, ``role`` (the caller's own, see
        :func:`_role`), ``owner`` (the owner's display name), ``members``,
        ``files`` (how many ready files it holds) and ``engrams``, one line
        each (see :func:`_engram_line`). A collapsed index adds ``folders``
        to each space. Pages add ``remaining``, ``notice`` and, only when
        needed, ``next``; explicit restarts add an ``error`` code. A first
        call adds ``artifacts`` for spaces that have any, outside the budget:
        see :func:`reef.artifacts.latest_artifacts`
    :raises MethodError: unknown_space for an inaccessible space, or
        invalid_path for a malformed folder, invalid_index_cursor for a bad
        continuation, or index_budget_too_small when no useful page fits
    """
    principal = caller.principal
    space, folder, cursor = space or None, folder or None, cursor or None
    search = question is not None or questions is not None
    if search:
        if cursor or folder:
            raise MethodError("index_search_scope")
        queries = _queries(question, questions)
    result = await _index(principal, space, folder, cursor)
    if cursor is None and folder is None:
        try:
            async with transaction_scope():
                latest = await latest_artifacts(principal, space)
        except Exception as error:  # noqa: BLE001
            # An extra: without it the protocol and the index still count.
            logger.warning("listing artifacts failed (%s)", type(error).__name__)
            latest = []
        if latest:
            result["artifacts"] = latest
        result.update(await shared_index(principal))
    # End the index transaction before waiting on search services.
    if search:
        result["recall"] = await _recall(
            principal, queries, space, limit, questions is not None
        )
    return result


async def _index(
    principal: Principal, space: str | None, folder: str | None, cursor: str | None
) -> dict:
    """Build the budgeted index independently of optional passages."""
    continuation = cursor is not None or folder is not None
    position = None
    if cursor is not None:
        if space is not None or folder is not None:
            raise MethodError("invalid_index_cursor")
        position = indexpages.decode_cursor(cursor)
        space, folder = position.space, position.folder
    if folder is not None and space is None:
        raise MethodError("invalid_path")
    prefix = (folder or "").removesuffix("/")
    if (folder and folder.startswith("/")) or (
        prefix and any(part in ("", ".", "..") for part in prefix.split("/"))
    ):
        raise MethodError("invalid_index_cursor" if cursor else "invalid_path")
    prefix = prefix + "/" if prefix else ""
    async with transaction_scope():
        protocol = await build_instructions(principal) if not continuation else None
        index = asdict(await build_index(principal))
        aliases = await alias_map(principal)
        spaces = {space.id: space for space in await accessible_spaces(principal)}
        roles = {
            row["space_id"]: row["role"]
            for row in await Membership.select(
                Membership.space_id, Membership.role
            ).where(Membership.person_id == principal.person_id)
        }
        space_ids = {alias: space_id for space_id, alias in aliases.items()}
        lost_scope = space is not None and space not in space_ids
        if lost_scope:
            if position is None:
                raise MethodError("unknown_space")
            # A revoked membership or renamed alias invalidates the scope.
            # Restart from the readable overview without leaking old rows.
            space, folder, prefix = None, None, ""
        index["spaces"] = [
            item for item in index["spaces"] if space is None or item["alias"] == space
        ]
        for item in index["spaces"]:
            item["engrams"] = [
                engram
                for engram in item["engrams"]
                if engram["path"].startswith(prefix)
            ]
        shaped = []
        for item in index["spaces"]:
            space_id = space_ids[item["alias"]]
            owner = await space_owner(space_id)
            files_on = Counter(file["engram_path"] for file in item["attachments"])
            shaped.append(
                {
                    "alias": item["alias"],
                    "role": _role(principal, spaces[space_id], roles.get(space_id)),
                    "owner": owner["display_name"] if owner else None,
                    "members": await member_names(space_id),
                    "files": len(item["attachments"]),
                    "engrams": [
                        _engram_line(engram, files_on[engram["path"]], item["alias"])
                        for engram in item["engrams"]
                    ],
                }
            )
        result = {"spaces": shaped}
        budget = get_settings().index.budget_chars
        if cursor is None:
            if folder:
                result.update(remaining=0, notice=indexpages.OMITTED)
            if index_chars(result) <= budget:
                return (
                    result
                    if continuation
                    else {"operating_protocol": protocol, **result}
                )
        ranked = await rank_main_engrams(principal, index["spaces"])
        entries = indexpages.listing(shaped, ranked, prefix)
        scope_ids = {item["alias"]: space_ids[item["alias"]] for item in shaped}
        snapshot = indexpages.snapshot_of(entries, scope_ids, budget)
        changed = position is not None and (lost_scope or position.snapshot != snapshot)
        error = (
            "space_unavailable" if lost_scope else "index_changed" if changed else None
        )
        if position is None or changed:
            position = indexpages.Cursor(space, folder, snapshot)
        leaf = folder is not None and not any(
            entry.key == "folders" for entry in entries
        )
        if leaf or (cursor is not None and not changed):
            result = indexpages.page(shaped, entries, position, budget, error=error)
        else:
            result = indexpages.overview(
                shaped,
                ranked,
                entries,
                position,
                budget,
                continuation=continuation,
                error=error,
            )
    return result if continuation else {"operating_protocol": protocol, **result}


def _engram_line(engram: dict, files: int, space: str = "") -> str:
    """Write one engram as one line: ``path | title | description #tag``.

    Whitespace in the title and the description collapses to single spaces.
    An empty description and an empty tag list leave their parts out.

    :param engram: one engram of :func:`reef.context.build_index`
    :param files: how many files are attached to it
    :param space: the source space's name, to shorten a same-space replacement
    :returns: the line, ending in `` (N files)`` when there are files
    """
    title = " ".join(engram["title"].split())
    description = " ".join(engram["description"].split())
    line = f"{engram['path']} | {title}"
    if description:
        line += f" | {description}"
    for tag in engram["tags"]:
        line += f" #{tag}"
    if engram.get("dreaming"):
        proof = engram["dreaming"]
        line += f" (Written by dreaming from {proof['source_count']} engrams; {proof['date']})"
    if files:
        line += f" ({files} files)"
    if engram.get("replaced_by"):
        replacement = engram["replaced_by"][0]
        path = (
            replacement["path"]
            if replacement["space"] == space
            else f"{replacement['space']}/{replacement['path']}"
        )
        line += f" (replaced by {path})"
    return line


def _role(principal: Principal, space: Space, membership: str | None) -> str:
    """Say what the caller may do in a space, in one word.

    :param principal: the caller
    :param space: the space
    :param membership: the role of the caller's membership
    :returns: ``owner``, who may write and manages the space on the website;
        ``member``, who may write; or ``viewer``, who may only read. With no
        membership on record, ``viewer``: the answer that promises least
    """
    if space.owner_person_id == principal.person_id:
        return "owner"
    return membership or MemberRole.VIEWER.value


@method("recall")
async def recall(
    caller: Caller,
    reason: str,
    question: str | None = None,
    space: str | None = None,
    limit: int = 5,
    *,
    questions: list[str] | None = None,
) -> list[dict]:
    """Return the passages that best answer a question, best first.

    Ranked by the same search the search tools use, by words and by meaning,
    and read again by the reranker for a large memory. See
    :func:`reef.search.search_engrams`. A described file is found by its
    name and description. Within the asked hits, replaced engrams rank last;
    a missing replacement from a searched space may stand in for its old hit.
    Replaced hits carry readable replacements in ``replaced_by``.
    Inserted hits carry ``replaces``, naming the old hits they stand in for.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param question: the question, in the person's words
    :param questions: alternatively, one to five questions sharing the limit
    :param space: search one space, by the caller's name for it; all when None
    :param limit: how many passages, at most
    :returns: one dict per hit, then at most three artifacts, outside
        ``limit``: those that match by title or description, then those based
        on an engram in the answer. Per hit: ``kind`` (``engram``, ``file`` or
        ``artifact``), ``space``,
        ``engram`` (its path; None for a file), ``title``, ``passage``,
        ``author`` (who changed it last; None for a file), ``updated_at`` and
        ``ref``, the reference :func:`open` takes. With reading of files
        switched on, a file passage comes from inside the file when its
        text matches, and a file item adds ``page`` (the page the passage
        is from, or None) and ends its ``ref`` in ``#page=N`` when there is
        one. Engrams include ``engram_chars`` (body characters) and
        ``passage_is_partial``. When parts are enabled, a partial passage
        above 6,000 body characters uses its versioned part as ``ref`` and
        names the whole engram in ``whole_ref``; ``heading_path`` locates
        the passage. Other partial results retain their ``read_more`` call.
    :raises MethodError: ``unknown_space`` when ``space`` names no space of
        the caller's
    """
    return await _recall(
        caller.principal,
        _queries(question, questions),
        space,
        limit,
        questions is not None,
    )


def _queries(question: str | None, questions: list[str] | None) -> list[str]:
    """Accept the original singular form or a bounded batch."""
    if question is not None and questions is None:
        return [question]
    if question is not None or not questions or len(questions) > 5:
        raise MethodError("invalid_questions")
    cleaned = [q.replace("\x00", "").strip() for q in questions]
    if not all(cleaned):
        raise MethodError("invalid_questions")
    return cleaned


async def _recall(
    principal: Principal, queries: list[str], space: str | None, limit: int, batch: bool
) -> list[dict]:
    """Search once per distinct question, preserving the original positions.

    Artifacts that belong to the answer follow the passages, outside ``limit``.
    """
    if not batch:
        try:
            found = await _one_question(principal, queries[0], space, limit)
        except AccessDenied:
            raise MethodError("unknown_space") from None
        return found + await _artifacts_beside(principal, queries, space, found)

    limit = max(1, min(limit, get_settings().search.max_results))
    positions: dict[str, list[int]] = {}
    for index, query in enumerate(queries):
        positions.setdefault(query, []).append(index)
    # No question should be primed by a faster sibling's search log.
    earlier = []
    session = usage.current_session_id()
    if session and get_settings().search.log:
        try:
            async with transaction_scope():
                await arm(principal)
                earlier = await searchlog.earlier_results(principal, session)
        except Exception as error:  # noqa: BLE001
            # As in search._lift_order, history is optional.
            logger.warning("batch history unavailable (%s)", type(error).__name__)
    # Let every search release its database connection before raising.
    # Cancelling a sibling during BEGIN can strand a pooled connection.
    answers = await asyncio.gather(
        *(_one_question(principal, q, space, limit, earlier) for q in positions),
        return_exceptions=True,
    )
    results = []
    for answer in answers:
        if isinstance(answer, AccessDenied):
            raise MethodError("unknown_space")
        if isinstance(answer, BaseException):
            raise answer
        results.append(answer)

    # Interleave ranks in input order. Two questions may find different
    # passages of one long note. Keep both when the text differs.
    merged: dict[tuple[str, str], dict] = {}
    for rank in zip_longest(*results):
        for indexes, hit in zip(positions.values(), rank, strict=True):
            if hit is None:
                continue
            key = (hit["ref"], hit["passage"])
            if key not in merged:
                if len(merged) >= limit:
                    continue
                merged[key] = {**hit, "question_indexes": []}
            merged[key]["question_indexes"].extend(indexes)
    for hit in merged.values():
        hit["question_indexes"] = sorted(set(hit["question_indexes"]))
    found = list(merged.values())
    return found + await _artifacts_beside(
        principal, queries, space, found, indexed=True
    )


async def _artifacts_beside(
    principal: Principal,
    queries: list[str],
    space: str | None,
    found: list[dict],
    *,
    indexed: bool = False,
) -> list[dict]:
    """Find the artifacts that go after the passages of an answer.

    They are an extra: if finding them fails, the passages still count.

    :param principal: who asks
    :param queries: the questions
    :param space: the one space searched, or None
    :param found: the passages
    :param indexed: whether to say which questions each one answers
    :returns: at most three items, shaped as passages
    """
    beside = [
        {**hit, "path": hit["engram"]} for hit in found if hit["kind"] == "engram"
    ]
    try:
        async with transaction_scope():
            hits = await search_artifacts(principal, queries, space, beside)
    except Exception as error:  # noqa: BLE001
        # The class only: a message can quote the question.
        logger.warning("artifact search failed (%s)", type(error).__name__)
        return []
    return [
        {
            "kind": "artifact",
            "space": hit["space"],
            "engram": None,
            "title": hit["title"],
            "passage": hit["description"],
            "author": hit["author"],
            "updated_at": hit["updated_at"],
            "ref": hit["ref"],
            **({"question_indexes": hit["question_indexes"]} if indexed else {}),
        }
        for hit in hits
    ]


async def _one_question(
    principal: Principal,
    question: str,
    space: str | None,
    limit: int,
    earlier: list[list[UUID]] | None = None,
) -> list[dict]:
    """Use the ordinary ranked search and visibility checks for each question."""
    hits = await search_engrams(
        principal,
        question,
        space,
        limit,
        recall=True,
        log=True,
        passages=True,
        earlier=earlier,
    )
    if not hits:
        return []
    async with transaction_scope():
        sources = await _sources(principal, hits)
    passages = []
    for hit in hits:
        locator = hit["key"] if hit["kind"] == "file" else hit["path"]
        source = sources.get((hit["kind"], hit["space"], locator))
        # Gone since the search found it: nothing to point to.
        if source is not None:
            passages.append(_passage(hit, *source))
    return passages


async def _sources(
    principal: Principal, hits: list[dict]
) -> dict[tuple[str, str, str], tuple[str | None, str]]:
    """Find who changed each hit last, and when.

    Hits from spaces the caller no longer has are left out.

    :param principal: the caller
    :param hits: what the search found
    :returns: by search kind, space and path or key: the author's display
        name, and the time as ISO 8601. A file records no author.
    """
    aliases = await alias_map(principal)
    space_ids = {alias: space_id for space_id, alias in aliases.items()}
    reachable = [hit for hit in hits if hit["space"] in space_ids]
    if skipped := len(hits) - len(reachable):
        logger.info("recall skipped %d hits from unavailable spaces", skipped)
    hits = reachable
    engrams = [hit for hit in hits if hit["kind"] == "page"]
    files = [hit for hit in hits if hit["kind"] == "file"]
    sources: dict[tuple[str, str, str], tuple[str | None, str]] = {}
    if engrams:
        rows = await Engram.select(
            Engram.id, Engram.space_id, Engram.path, Engram.updated_at
        ).where(
            Engram.space_id.is_in([space_ids[hit["space"]] for hit in engrams]),
            Engram.path.is_in([hit["path"] for hit in engrams]),
        )
        editors = await latest_editors([row["id"] for row in rows])
        for row in rows:
            sources[("page", aliases[row["space_id"]], row["path"])] = (
                editors[row["id"]],
                row["updated_at"].isoformat(),
            )
    if files:
        from reef.folders import file_folder_paths

        paths = await file_folder_paths([hit["key"] for hit in files])
        for hit in files:
            hit["folder"] = paths.get(hit["key"])
        rows = await Attachment.select(
            Attachment.space_id, Attachment.object_key, Attachment.created_at
        ).where(
            Attachment.space_id.is_in([space_ids[hit["space"]] for hit in files]),
            Attachment.object_key.is_in([hit["key"] for hit in files]),
        )
        for row in rows:
            sources[("file", aliases[row["space_id"]], row["object_key"])] = (
                None,
                row["created_at"].isoformat(),
            )
    return sources


def _passage(hit: dict, author: str | None, updated_at: str) -> dict:
    """Shape one search hit as a passage :func:`recall` returns.

    :param hit: the hit, with its ``passage``
    :param author: who changed it last
    :param updated_at: when, as ISO 8601
    :returns: the passage
    """
    space = hit["space"]
    if hit["kind"] == "file":
        item = {
            "kind": "file",
            "space": space,
            "engram": None,
            "title": hit["filename"],
            "folder": hit.get("folder"),
            "passage": hit["snippet"],
            "author": author,
            "updated_at": updated_at,
            "ref": f"{space}/{FILE_PREFIX}{hit['key']}",
        }
        if get_settings().reading.enabled:
            page = hit.get("page")
            item["passage"] = hit["passage"]
            item["page"] = page
            if page is not None:
                item["ref"] += f"#page={page}"
        return item | _recall_path(hit)
    item = {
        "kind": "engram",
        "space": space,
        "engram": hit["path"],
        "title": hit["title"],
        "passage": hit["passage"],
        "author": author,
        "updated_at": updated_at,
        "ref": f"{space}/{hit['path']}",
        **({"replaced_by": hit["replaced_by"]} if hit.get("replaced_by") else {}),
        **({"replaces": hit["replaces"]} if hit.get("replaces") else {}),
        **_recall_path(hit),
        **{
            key: hit[key]
            for key in (
                "dreaming",
                "engram_chars",
                "passage_is_partial",
            )
            if key in hit
        },
    }
    if item.get("passage_is_partial"):
        if get_settings().search.parts and hit.get("part_ref"):
            item["whole_ref"] = item["ref"]
            item["ref"] = hit["part_ref"]
        else:
            item["read_more"] = {
                "tool": "open",
                "arguments": {"refs": [hit.get("part_ref", item["ref"])]},
            }
        for key in ("heading_path",):
            if key in hit:
                item[key] = hit[key]
    return item


def _recall_path(hit: dict) -> dict:
    """Turn a moved hit's source paths into references that open accepts.

    :param hit: an engram hit from search
    :returns: the optional why field, without changing the search hit
    """
    if not hit.get("why"):
        return {}
    why = dict(hit["why"])
    if why.get("linked_from"):
        why["linked_from"] = [
            f"{ref['space']}/{ref['path']}" for ref in why["linked_from"]
        ]
    return {"why": why}


@method("open")
async def open(
    caller: Caller,
    reason: str,
    refs: list[str],
    as_of: str | None = None,
    outline: bool = False,
) -> list[dict]:
    """Read engrams, versioned parts and files by reference, in the order asked.

    An engram comes whole, with its links. With ``as_of`` it comes as it
    stood at that moment, from its history, without a version or links:
    the past cannot be edited. An engram also lists the artifacts based on
    it (``artifacts``) and those its text links to (``artifact_links``). An
    artifact comes with its complete source, as data, what it is based on and
    which engrams link to it; with ``as_of`` as it stood then. A file comes as its description and a
    short-lived URL to its bytes; ``as_of`` does not apply to files. With
    reading of files switched on, a file also comes with the text Reef read
    from it, every page marked with its number, cut at a page when it
    passes the engram size cap (``REEF_ENGRAM_MAX_CHARS``).

    Current and historical engrams carry ``replaced_by`` when a replacement
    is readable now. Historical bodies retain their original text; the note
    points to the current end of the replacement chain.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param refs: references as :func:`recall` gives them:
        ``<space>/<path>``, ``<space>/artifact/<id>`` or
        ``<space>/file/<key>``, the last possibly
        ending in ``#page=N`` to read a long file from page N (the last
        page when N is past it; a file that fits comes whole). Any other
        anchor on a file makes the reference malformed. Copy ``#part=``
        fragments from recall to read a bounded, versioned engram part.
    :param as_of: a moment in ISO 8601, to read engrams as they stood then
    :param outline: include a capped heading outline on part reads
    :returns: one dict per reference, carrying the ``ref``. A reference to
        nothing, or to something the caller may not read, gives
        ``{"ref", "error": "not_found"}``. A file adds, with reading
        switched on: ``text_status``, ``pages``, ``read_by``, ``text`` and
        ``text_cut_after_page`` (the last page of ``text`` when the file was
        cut, else None). Only when a single page was longer than the cap and
        its text was cut inside it, ``text_cut_inside_page`` names that page;
        the rest of it is not shown.
    :raises MethodError: ``invalid_as_of`` when ``as_of`` is not a moment
    """
    moment = _moment(as_of, "invalid_as_of")
    async with transaction_scope():
        cache: dict[tuple[str, str], tuple[dict, parts.Document]] = {}
        result = []
        count = 0
        for ref in refs:
            if get_settings().search.parts and ".md#part=" in ref:
                count += 1
                if count > parts.MAX_PARTS:
                    result.append(
                        {
                            "ref": ref,
                            "error": "too_many_parts",
                            "message": "Open at most eight parts per call.",
                        }
                    )
                    continue
            result.append(
                await _open_one(
                    caller.principal, ref, moment, as_of, outline=outline, cache=cache
                )
            )
        return result


async def _open_one(
    principal: Principal,
    ref: str,
    moment: datetime | None,
    as_of: str | None,
    *,
    outline: bool = False,
    cache: dict[tuple[str, str], tuple[dict, parts.Document]] | None = None,
) -> dict:
    """Read what one reference names, or say it is not found.

    :param principal: the caller
    :param ref: the reference
    :param moment: the moment to read engrams as of, or None for now
    :param as_of: that moment as the caller wrote it
    :param outline: include the capped outline for a part
    :param cache: authorized part sources and parses for this call only
    :returns: what was read, or the not-found answer
    """
    if share_id(ref):
        found = await open_shared(principal, ref) if moment is None else None
        return {"ref": ref, **found} if found else {"ref": ref, "error": "not_found"}
    found = None
    parsed = _parse_ref(ref)
    key = (parsed.space, parsed.locator) if parsed else None
    if parsed and parsed.part and cache is not None and key in cache:
        found, document = cache[key]
        return await _part_result(principal, ref, parsed, found, document, outline)
    if parsed is not None:
        try:
            if parsed.kind == "file":
                found = await _read_file(
                    principal, parsed.space, parsed.locator, parsed.page
                )
            elif parsed.kind == "artifact":
                found = await read_artifact(
                    principal, parsed.space, parsed.locator, moment, as_of
                )
            elif moment is not None:
                found = await _read_past(
                    principal, parsed.space, parsed.locator, moment, as_of
                )
            else:
                found = (
                    await _read_engram(
                        principal, parsed.space, parsed.locator, part=parsed.part
                    )
                    if parsed.part
                    else await _read_engram(principal, parsed.space, parsed.locator)
                )
        # A space the caller has no name for: as good as an engram not there.
        except AccessDenied:
            found = None
    if found is None:
        if get_settings().search.parts and parsed is None and ".md#part=" in ref:
            return {
                "ref": ref,
                "error": "invalid_part",
                "message": "Copy a complete part ref from recall or open.",
            }
        return {"ref": ref, "error": NOT_FOUND}
    if parsed.part is not None:
        document = await workload.run_thread(parts.Document, found.pop("body"))
        for field in ("version", "links", "linked_from", "tags"):
            found.pop(field, None)
        if cache is not None:
            cache[key] = (found.copy(), document)
        return await _part_result(principal, ref, parsed, found, document, outline)
    return {"ref": ref, **found}


async def _part_result(
    principal: Principal,
    ref: str,
    parsed: "Ref",
    found: dict,
    document: parts.Document,
    outline: bool,
) -> dict:
    """Shape a cached authorized source and record only the core's share.

    :param principal: authorized reader
    :param ref: supplied part ref
    :param parsed: parsed reference
    :param found: metadata, with a private usage ID for current reads
    :param document: immutable body source
    :param outline: include a capped outline
    :returns: public literal part payload
    """
    result = await workload.run_thread(
        document.read, f"{parsed.space}/{parsed.locator}", parsed.part, outline=outline
    )
    metadata = found.copy()
    engram_id = metadata.pop("_engram_id", None)
    if "error" not in result and engram_id is not None:
        await usage.record(
            principal,
            engram_id,
            AccessKind.READ,
            weight=(parsed.part.end - parsed.part.start) / len(document.body),
        )
    return {"ref": ref, **metadata, **result}


@dataclass(frozen=True)
class Ref:
    """A reference taken apart.

    ``kind`` is ``engram``, ``file`` or ``artifact``; ``locator`` is the
    engram's path, the file's key or the artifact's id; ``page`` is the page a file reference ends in, if any.
    ``part`` carries an engram's body digest and absolute character range.
    """

    space: str
    kind: str
    locator: str
    page: int | None = None
    part: parts.Part | None = None


def _parse_ref(ref: str) -> Ref | None:
    """Take a reference apart at its first ``/``.

    What follows the space is a file key when it starts with ``file/`` and
    does not end in ``.md``, and an artifact when it is ``artifact/`` and an
    id; otherwise it is an engram path. A file
    reference may end in ``#page=N``, N an integer from 1; any other anchor
    on a file makes it malformed. A reference with an empty part, or a NUL
    character, which Postgres text cannot hold, is malformed.

    :param ref: the reference
    :returns: the reference taken apart; None when it is malformed
    """
    space, _, rest = ref.partition("/")
    if not space or not rest or "\x00" in ref:
        return None
    named, hash_, anchor = rest.partition("#")
    if named.startswith(FILE_PREFIX) and not named.endswith(".md"):
        key = named.removeprefix(FILE_PREFIX)
        if not key:
            return None
        if not hash_:
            return Ref(space, "file", key)
        match = _PAGE_ANCHOR.fullmatch(anchor)
        if match is None or int(match.group(1)) < 1:
            return None
        return Ref(space, "file", key, int(match.group(1)))
    if rest.startswith(ARTIFACT_PREFIX):
        try:
            return Ref(space, "artifact", str(UUID(rest.removeprefix(ARTIFACT_PREFIX))))
        # An engram in a folder of that name, which opens as before.
        except ValueError:
            pass
    if get_settings().search.parts and hash_ and anchor.startswith("part="):
        part = parts.parse(anchor)
        return (
            Ref(space, "engram", named, part=part)
            if named.endswith(".md") and part
            else None
        )
    return Ref(space, "engram", rest)


async def _read_engram(
    principal: Principal, space: str, path: str, *, part: parts.Part | None = None
) -> dict | None:
    """Read one engram as it is now, and record the read.

    :param principal: the caller
    :param space: the caller's name for its space
    :param path: its path
    :param part: skip links and defer usage until a part has been validated
    :returns: the engram, or None
    :raises AccessDenied: when the caller has no space of that name
    """
    engram = await get_engram(principal, space, path)
    if engram is None:
        return None
    if part is None:
        await usage.record(principal, engram.id, AccessKind.READ)
    replaced = await replacement_refs(principal, [engram.id])
    marked = await markings([engram], await alias_map(principal))
    proof = marked.get(engram.id)
    made = {} if part else await artifacts_from(principal, [engram.id])
    stale = bool(proof and proof["out_of_date"])
    linked = (
        [] if part or stale else await artifact_links(principal, space, engram.body)
    )
    return {
        "kind": "engram",
        "space": space,
        "engram": engram.path,
        "title": "Out-of-date overview"
        if proof and proof["out_of_date"]
        else engram.title,
        "tags": list(engram.tags),
        "body": STALE_NOTICE if proof and proof["out_of_date"] else engram.body,
        **({"dreaming": proof} if proof else {}),
        "version": engram.version,
        "updated_at": engram.updated_at.isoformat(),
        **({"_engram_id": engram.id} if part else await links_of(principal, engram.id)),
        **({"replaced_by": replaced[engram.id]} if engram.id in replaced else {}),
        **({"artifacts": made[engram.id]} if engram.id in made else {}),
        **({"artifact_links": linked} if linked else {}),
    }


async def _read_past(
    principal: Principal, space: str, path: str, moment: datetime, as_of: str | None
) -> dict | None:
    """Read one engram as it stood at a moment.

    :param principal: the caller
    :param space: the caller's name for its space
    :param path: its path
    :param moment: the moment
    :param as_of: the moment as the caller wrote it
    :returns: the engram then, or None if it did not exist then
    :raises AccessDenied: when the caller has no space of that name
    """
    state = await get_engram_as_of(principal, space, path, moment)
    if state is None:
        return None
    current = await get_engram(principal, space, path)
    replaced = await replacement_refs(principal, [current.id]) if current else {}
    return {
        "kind": "engram",
        "space": space,
        "engram": state["path"],
        "title": state["title"],
        "tags": state["tags"],
        "body": state["body"],
        **({"notice": state["notice"]} if state.get("notice") else {}),
        "updated_at": state["created"],
        "as_of": as_of,
        **(
            {"replaced_by": replaced[current.id]}
            if current and current.id in replaced
            else {}
        ),
    }


async def _read_file(
    principal: Principal, space: str, key: str, page: int | None = None
) -> dict | None:
    """Read one stored file's description, a short-lived URL to its bytes and,
    with reading switched on, the text Reef read from it. Records the read.

    The text is read only once the file itself has been opened, so a file the
    caller may not open gives no text, and the same answer as no file.

    :param principal: the caller
    :param space: the caller's name for its space
    :param key: the file's key
    :param page: the page to read from, when the text must be cut
    :returns: the file, or None
    :raises AccessDenied: when the caller has no space of that name
    """
    attachment = await get_attachment(principal, space, key)
    if attachment is None:
        return None
    await usage.record(principal, attachment.id, AccessKind.READ, kind="file")
    ttl = get_settings().files.signed_url_ttl_seconds
    filename = attachment.filename or key.rsplit("/", 1)[-1]
    from reef.folders import folder_paths
    from reef.library import display_name

    paths = await folder_paths([attachment.space_id])
    url = await S3ObjectStore().signed_url(
        key, ttl, mime=attachment.mime, filename=filename
    )
    file = {
        "kind": "file",
        "space": space,
        "key": key,
        "filename": display_name(attachment.filename, key, attachment.mime),
        "folder": paths.get(attachment.folder_id, {}).get("path"),
        "tags": (await tags_of([attachment.id])).get(attachment.id, []),
        "mime": attachment.mime,
        "size": attachment.byte_size,
        "description": attachment.description,
        "url": url,
        "expires_in": ttl,
    }
    if get_settings().reading.enabled:
        pages = (await filetext.stored_pages([attachment.id]))[attachment.id]
        text, cut, inside = filetext.render_text(
            pages, start=page, cap=get_settings().engrams.max_chars
        )
        file |= {
            "text_status": attachment.text_status,
            "pages": attachment.pages,
            "read_by": filetext.read_by(pages),
            "text": text,
            "text_cut_after_page": cut,
        }
        # Settings keep a page within the cap; this is the honest answer
        # should one not fit.
        if inside is not None:
            file["text_cut_inside_page"] = inside
    return file


@method("catch_up")
async def catch_up(
    caller: Caller, reason: str, since: str | None = None, dream_offset: int = 0
) -> dict:
    """List what changed in the caller's spaces: who wrote what, where, when.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param since: a moment in ISO 8601; the last 7 days when None
    :param dream_offset: skip this many dream groups to read the next page
    :returns: ``since``, the window in words, and ``events``, newest first.
        See :func:`reef.activity.whats_new`.
    :raises MethodError: ``invalid_since`` when ``since`` is not a moment
    """
    moment = _moment(since, "invalid_since")
    async with transaction_scope():
        events = await whats_new(caller.principal, since=moment)
        from datetime import timedelta

        from reef.dreams import journal

        dreams = await journal(
            caller.principal,
            since=moment or datetime.now().astimezone() - timedelta(days=7),
            offset=dream_offset,
        )
    result = {"since": since if since is not None else DEFAULT_WINDOW, "events": events}
    if len(dreams) == 50:
        result["dream_next_offset"] = max(0, dream_offset) + len(dreams)
    if dreams:
        result["dreams"] = [
            {k: v for k, v in d.items() if k != "actions"} for d in dreams
        ]
    return result


def _moment(text: str | None, code: str) -> datetime | None:
    """Read a moment the caller sent.

    :param text: the moment in ISO 8601, or None
    :param code: the error code to refuse an unreadable moment with
    :returns: the moment, or None when none was sent
    :raises MethodError: with ``code`` when the text is not a moment
    """
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise MethodError(code) from None


@method("brief")
async def brief(
    caller: Caller,
    reason: str,
    topic: str,
    space: str | None = None,
    entries: int = 10,
) -> dict:
    """Return the engrams that bear on a topic, ready to advise or prepare on.

    Ranked by :func:`reef.search.search_engrams`, engrams only. It is never
    primed: the session must not decide what gets recorded as use. For the
    same reason the reader's activation does not lift it. Spreading
    still applies. With reading of files switched on, files are not searched,
    so none takes the place of
    an engram. A log, an engram tagged ``log``, gives its last ``entries``
    entries across all its parts (see :mod:`reef.methods.logs`); several
    hits in one log make one item, at the best hit's place. Any other engram
    gives its body, cut to :data:`BRIEF_BODY_CHARS`. In all the text is cut
    to :data:`BRIEF_BUDGET` characters: items fill in rank order, the one
    that would pass the budget is cut to what remains, and later ones are
    left out. A log drops its oldest entries first, a body is cut at its end.

    Replaced items carry ``replaced_by`` with the readable ends of their
    chains. A combined log names replacements of any of its returned parts.

    :param caller: who is calling
    :param reason: why, in the caller's words
    :param topic: what to prepare on, in the person's words
    :param space: search one space, by the caller's name for it; all when None
    :param entries: how many entries to take from a log, from 1 to 100
    :returns: ``engrams``, best first, each with ``space``, ``engram`` (the
        path; a log's first part), ``title``, ``entries`` for a log or
        ``body`` for anything else, and ``parts``, the paths read, first to
        last
    :raises MethodError: ``unknown_space`` when ``space`` names no space of
        the caller's
    """
    principal = caller.principal
    wanted = max(BRIEF_ENTRIES[0], min(entries, BRIEF_ENTRIES[1]))
    try:
        # With reading on, files match on their pages too and would take the
        # places of engrams. With it off, the search is the one it always was.
        hits = await search_engrams(
            principal,
            topic,
            space,
            BRIEF_ENGRAMS,
            log=False,
            earlier=[],
            activation=False,
            files=not get_settings().reading.enabled,
        )
    except AccessDenied:
        raise MethodError("unknown_space") from None
    items: list[dict] = []
    seen_hits: set[tuple[str, str]] = set()
    seen_series: set[tuple[str, str]] = set()
    read: set[UUID] = set()
    remaining = BRIEF_BUDGET
    skipped = 0
    async with transaction_scope():
        for hit in hits:
            if hit["kind"] != "page" or remaining <= 0:
                continue
            key = (hit["space"], hit["path"])
            if key in seen_hits:
                continue
            try:
                item = await _brief_item(
                    caller, hit, wanted, remaining, seen_series, read
                )
            except AccessDenied:
                skipped += 1
                continue
            seen_hits.add(key)
            if item is None:
                continue
            items.append(item)
            remaining -= len(
                "".join(item["entries"]) if "entries" in item else item["body"]
            )
    if skipped:
        logger.info("brief skipped %d hits from unavailable spaces", skipped)
    return {"engrams": items}


async def _brief_item(
    caller: Caller,
    hit: dict,
    wanted: int,
    remaining: int,
    seen: set[tuple[str, str]],
    read: set[UUID],
) -> dict | None:
    """Read what one hit contributes to a brief.

    :param caller: who is calling
    :param hit: an engram hit from the search
    :param wanted: how many entries to take from a log
    :param remaining: how many characters the brief may still add
    :param seen: the series or plain engrams already included
    :param read: engrams whose use has already been recorded
    :returns: the item, or None when it was already included or is gone
    """
    principal = caller.principal
    space, path = hit["space"], hit["path"]
    engram = await get_engram(principal, space, path)
    if engram is None:
        return None
    parts = (
        await logs.series(caller, space, path)
        if logs.LOG_TAG in (engram.tags or [])
        else []
    )
    # Nested part names can belong to overlapping series. Only the same
    # first part means the same item; sharing another part does not.
    key = (space, parts[0].path if parts else engram.path)
    if key in seen:
        return None
    seen.add(key)
    if parts:
        taken = logs.last_entries(parts, wanted)
        item = {
            "space": space,
            "engram": parts[0].path,
            "title": parts[0].title,
            "entries": _fit_entries(taken, remaining),
            "parts": [part.path for part in parts],
        }
    else:
        parts = [engram]
        item = {
            "space": space,
            "engram": engram.path,
            "title": engram.title,
            "body": engram.body[: min(BRIEF_BODY_CHARS, remaining)],
            "parts": [engram.path],
        }
    marked = await markings([engram], await alias_map(principal))
    if engram.id in marked:
        item["dreaming"] = marked[engram.id]
        if marked[engram.id]["out_of_date"]:
            item.pop("entries", None)
            item["title"] = "Out-of-date overview"
            item["body"] = STALE_NOTICE
    for part in parts:
        if part.id not in read:
            await usage.record(principal, part.id, AccessKind.READ)
            read.add(part.id)
    replaced = await replacement_refs(principal, [part.id for part in parts])
    refs: list[dict] = []
    for part in parts:
        for ref in replaced.get(part.id, []):
            if ref not in refs:
                refs.append(ref)
    if refs:
        item["replaced_by"] = refs
    if hit.get("replaces"):
        item["replaces"] = hit["replaces"]
    item.update(_recall_path(hit))
    return item


def _fit_entries(entries: list[str], room: int) -> list[str]:
    """Keep the newest entries that fit in a number of characters.

    :param entries: the entries, oldest first
    :param room: how many characters may be used
    :returns: the newest entries that fit, oldest first; when not even the
        newest fits, that one cut at its end
    """
    kept: list[str] = []
    used = 0
    for entry in reversed(entries):
        if used + len(entry) > room:
            break
        kept.append(entry)
        used += len(entry)
    if not kept and entries:
        kept = [entries[-1][:room]]
    return kept[::-1]
