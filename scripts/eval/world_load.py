"""Load the eval world into a database, and search it as B6 does.

One loader serves the test of B6 and ``scripts/eval/seed.py --private``:
:func:`load_export`. It writes the engrams of ``world.py export`` through
Reef's own ``save_engram``, oldest first, and stores each file as a ready
file whose pages are already read.

Run the pilot from the repository root, on the local database only::

    uv run python scripts/eval/world_load.py pilot TURN [TURN ...]

It loads the world as ``world-<digest 12>@reef.local``, searches the chosen
turns (or every turn of the chosen questions) as B6 does, and writes
``eval/world/build/pilot.json``: the record's shape, whose share found per
family it projects to the planned sizes. ``validate``
never reads it.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any

import world as world_tool
import world_schema
from asyncpg.exceptions import UniqueViolationError

from reef.access import Principal, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import VersionConflict, list_engrams, save_engram
from reef.indexfields import resolve_references
from reef.models import (
    Attachment,
    AttachmentStatus,
    Engram,
    FilePage,
    LinkKind,
    TextStatus,
)
from reef.reading import FileKind
from reef.reading.kinds import likely_kind
from reef.relations import Relations
from reef.search import search_engrams
from reef.spaces import SpaceError, create_space

MESSAGE = "eval world seed"
"""The reason recorded on every revision the loader writes."""

MIMES = {
    FileKind.MARKDOWN: "text/markdown",
    FileKind.PLAIN: "text/plain",
    FileKind.HTML: "text/html",
}
"""The content type stored per kind of world file."""

MAX_RESULTS = 50
"""``REEF_SEARCH_MAX_RESULTS`` as B6 pins it: Reef's default, 5 or more."""

PINS: tuple[tuple[str, str, str, object], ...] = (
    ("REEF_FILE_TEXT", "reading", "enabled", True),
    ("REEF_SEARCH_FILES_IN_FIVE", "search", "files_in_five", 3),
    ("REEF_FILE_TEXT_PAGE_CHARS", "reading", "page_chars", 20_000),
    ("REEF_EMBEDDING_URL", "embedding", "url", ""),
    ("REEF_SEARCH_MAX_RESULTS", "search", "max_results", MAX_RESULTS),
)
"""Each pinned setting of B6: its name, its group and field in Reef's
settings, and its value. The first four equal ``world.B6_SETTINGS``."""

PLANNED_TURNS = {
    "plain": 46,
    "paraphrase": 46,
    "cross_language": 24,
    "identifier": 18,
    "updated": 24,
    "replaced": 15,
    "follow_up": 58,
    "change_of_subject": 28,
    "linked": 15,
    "file": 18,
    "two_engrams": 15,
}
"""Turns per family at the sizes section 5 of the plan gave before rulings 9
and 10: 307 in all. Only the pilot's diagnostic projection uses them; the B6
record does not."""

PILOT = Path("build") / "pilot.json"
"""Where the pilot writes, inside the world folder."""


@dataclass(frozen=True)
class Loaded:
    """What one load wrote.

    :param engrams: engrams written
    :param files: files written
    """

    engrams: int
    files: int


def is_world_export(data: object) -> bool:
    """Tell whether a parsed export is the eval world's.

    :param data: a parsed export file
    :returns: whether it carries the world's format marker
    """
    return isinstance(data, dict) and data.get("format") == world_schema.EXPORT_FORMAT


def world_email(digest: str) -> str:
    """Give the address of the local person a world is loaded as.

    :param digest: the export's digest
    :returns: ``world-<digest 12>@reef.local``
    """
    return f"world-{digest[:12]}@reef.local"


class LoadError(Exception):
    """The export cannot be loaded, or the database holds other content."""


def export_problems(export: object) -> list[str]:
    """Check a world export before anything is written.

    Its form, as :func:`world_schema.check_export` checks it; its digest,
    which must be that of its spaces; and its replacements, which must be
    writable in some order.

    :param export: the parsed ``export.json``
    :returns: what is wrong; empty when it can be loaded
    """
    problems = world_schema.check_export(export)
    if problems or not isinstance(export, dict):
        return problems
    digest = world_tool.sha256(world_tool.canonical(export["spaces"]))
    if export["digest"] != digest:
        problems.append("digest is not the sha256 of the spaces")
    try:
        _ordered(export)
    except LoadError as error:
        problems.append(str(error))
    return problems


def _ordered(export: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Put a world's engrams in the order they are written.

    By date, then path, then space, so ties come in the same order every
    time; but an engram that replaces another always comes after it, since
    Reef refuses a replacement whose target is not there yet.

    :param export: the parsed ``export.json``
    :returns: per engram, its space and the engram
    :raises LoadError: when replacements go round in a circle
    """
    pairs = sorted(
        (
            (space["alias"], engram)
            for space in export["spaces"]
            for engram in space["engrams"]
        ),
        key=lambda p: (p[1]["date"], p[1]["path"], p[0]),
    )
    known = {(alias, engram["path"]) for alias, engram in pairs}
    done: set[tuple[str, str]] = set()
    ordered: list[tuple[str, dict[str, Any]]] = []
    while pairs:
        waiting = []
        for alias, engram in pairs:
            needs = {
                (t["space"], t["path"])
                for t in resolve_references(
                    list(engram["relations"].get("replaces", ())), alias
                )
            } & known
            if needs <= done:
                ordered.append((alias, engram))
                done.add((alias, engram["path"]))
            else:
                waiting.append((alias, engram))
        if len(waiting) == len(pairs):
            names = ", ".join(f"{a}/{e['path']}" for a, e in waiting)
            raise LoadError(f"replacements go round in a circle: {names}")
        pairs = waiting
    return ordered


async def ensure_shared_space(principal: Principal, alias: str) -> None:
    """Make sure the person has a shared space by that name.

    :param principal: the person
    :param alias: the space's name, such as ``gezin``
    """
    try:
        async with transaction_scope():
            await create_space(principal, alias)
    except SpaceError:
        # The person has it already.
        return


async def load_export(
    principal: Principal,
    export: dict[str, Any],
    *,
    dated: bool = False,
    file_namespace: str | None = None,
) -> Loaded:
    """Write a world export into a person's spaces.

    The export is checked first (:func:`export_problems`); nothing is
    written when it fails. The person must have a personal space and a
    shared space for every other alias in the export. Each engram is saved
    in a transaction of its own, as a new engram only, as a system write
    that leaves no usage rows, with its replacements confirmed. Each file is
    stored as a ready file under ``world-<digest 12>/<filename>``, attached
    to its engram, with its pages as Reef's worker would keep them after
    reading it.

    An engram whose path is there already, or a file whose key is there
    already, is not written again but compared with the export: title, tags
    and body of an engram; name, description, parent and pages of a file.
    So a second load of the same export writes nothing, a load that stopped
    half-way goes on where it stopped, and two loads at once leave one copy.
    Other content at those places stops the load.

    With ``dated``, each new engram's creation time is set to its source
    date (noon UTC), as if it had been written then. The time dream reads
    that date to tell a plan from a record; a dream measurement needs it.

    :param principal: the person
    :param export: the parsed ``export.json``
    :param file_namespace: optional isolated eval-copy key namespace; content stays unchanged
    :param dated: give new engrams their source date as creation time
    :returns: what was written
    :raises LoadError: when the export is broken, or the database holds
        other content where the export would write
    """
    problems = export_problems(export)
    if problems:
        raise LoadError("the export cannot be loaded: " + "; ".join(problems))
    engrams = 0
    for alias, engram in _ordered(export):
        engrams += await _save_engram(principal, alias, engram, dated=dated)
    files = 0
    for space in export["spaces"]:
        for item in space["files"]:
            files += await _store_file(
                principal, space["alias"], file_namespace or export["digest"], item
            )
    return Loaded(engrams, files)


async def _save_engram(
    principal: Principal, alias: str, engram: dict[str, Any], *, dated: bool = False
) -> int:
    """Save one engram as new, or check the one that is there.

    :param principal: the person
    :param alias: its space
    :param engram: the engram, as ``export.json`` holds it
    :param dated: set a new engram's creation time to its source date
    :returns: 1 when it was written, 0 when it was there
    :raises LoadError: when another engram stands at its path
    """
    targets = tuple(engram["relations"].get("replaces", ()))
    try:
        async with transaction_scope():
            await save_engram(
                principal,
                alias,
                engram["path"],
                engram["body"],
                message=MESSAGE,
                title=engram["title"],
                tags=list(engram["tags"]),
                expected_version=0,
                channel="system",
                via=None,
                relations=Relations({LinkKind.SUPERSEDES: targets})
                if targets
                else None,
                replacements_confirmed=True,
            )
            if dated and engram.get("date"):
                space = await resolve_writable_space(principal, alias)
                day = datetime.fromisoformat(engram["date"]).date()
                written = datetime.combine(day, time(12))
                await Engram.update({Engram.created_at: written}).where(
                    Engram.space_id == space.id, Engram.path == engram["path"]
                )
        return 1
    except (VersionConflict, UniqueViolationError):
        # It is there already, from an earlier or a parallel load.
        pass
    async with transaction_scope():
        there = next(
            (
                e
                for e in await list_engrams(principal, alias)
                if e.path == engram["path"]
            ),
            None,
        )
    if there is None or (there.title, list(there.tags), there.body) != (
        engram["title"],
        list(engram["tags"]),
        engram["body"],
    ):
        raise LoadError(
            f"{alias}/{engram['path']} is there with other content; "
            "load the world into a person of its own"
        )
    return 0


async def _store_file(
    principal: Principal, alias: str, digest: str, item: dict[str, Any]
) -> int:
    """Store one world file and its pages, or check the one that is there.

    :param principal: the person
    :param alias: the file's space
    :param digest: the export's digest, for the object key
    :param item: the file, as ``export.json`` holds it
    :returns: 1 when it was written, 0 when it was there
    :raises LoadError: when its engram is missing, or the file there differs
    """
    key = world_tool.file_key(digest, item["filename"])
    data = item["text"].encode("utf-8")
    kind = likely_kind(data, item["filename"])
    pages = world_tool.page_texts(data, item["filename"])
    try:
        async with transaction_scope():
            space = await resolve_writable_space(principal, alias)
            engram = (
                await Engram.objects()
                .where(Engram.space_id == space.id, Engram.path == item["attached_to"])
                .first()
            )
            if engram is None:
                raise LoadError(
                    f"{alias}/file/{item['filename']}: its engram "
                    f"{item['attached_to']} is not there"
                )
            there = (
                await Attachment.objects().where(Attachment.object_key == key).first()
            )
            if there is None:
                await _insert_file(space.id, engram.id, key, kind, data, item, pages)
                return 1
    except UniqueViolationError:
        # A parallel load stored it at the same moment.
        pass
    await _check_file(principal, alias, key, item, pages)
    return 0


async def _insert_file(
    space_id: object,
    engram_id: object,
    key: str,
    kind: FileKind,
    data: bytes,
    item: dict[str, Any],
    pages: list[str],
) -> None:
    """Write one ready file and its pages, inside the caller's transaction.

    :param space_id: the file's space
    :param engram_id: the engram it is attached to
    :param key: its object key
    :param kind: what Reef reads it as
    :param data: its bytes
    :param item: the file, as ``export.json`` holds it
    :param pages: its pages, as Reef's worker reads them
    """
    attachment = Attachment(
        space_id=space_id,
        engram_id=engram_id,
        object_key=key,
        filename=item["filename"],
        mime=MIMES.get(kind, "text/plain"),
        byte_size=len(data),
        description=item["description"],
        status=AttachmentStatus.READY.value,
        text_status=TextStatus.READ.value,
        pages=len(pages),
    )
    await attachment.save()
    for number, text in enumerate(pages, 1):
        await FilePage.raw(
            "INSERT INTO file_pages (id, attachment_id, number, text, reader) "
            "VALUES (gen_random_uuid(), {}, {}, {}, {})",
            attachment.id,
            number,
            text,
            kind.value,
        )


async def _check_file(
    principal: Principal, alias: str, key: str, item: dict[str, Any], pages: list[str]
) -> None:
    """Compare a stored file with the export.

    :param principal: the person
    :param alias: the file's space
    :param key: its object key
    :param item: the file, as ``export.json`` holds it
    :param pages: its pages, as Reef's worker reads them
    :raises LoadError: when anything differs
    """
    async with transaction_scope():
        space = await resolve_writable_space(principal, alias)
        there = await Attachment.objects().where(Attachment.object_key == key).first()
        engram = (
            await Engram.objects()
            .where(Engram.space_id == space.id, Engram.path == item["attached_to"])
            .first()
        )
        stored = (
            await FilePage.select(FilePage.text)
            .where(FilePage.attachment_id == there.id)
            .order_by(FilePage.number)
            if there is not None
            else []
        )
    if (
        there is None
        or engram is None
        or there.space_id != space.id
        or there.engram_id != engram.id
        or there.filename != item["filename"]
        or there.description != item["description"]
        or [row["text"] for row in stored] != pages
    ):
        raise LoadError(
            f"{alias}/file/{item['filename']} is there with other content under "
            f"{key}; load the world into a person of its own"
        )


# --- searching, as B6 does ----------------------------------------------------------


def pin(setter: Callable[[object, str, object], None] = setattr) -> None:
    """Set every pinned setting of B6 in Reef's settings.

    :param setter: how a value is set; a test passes ``monkeypatch.setattr``
        so the settings come back afterwards
    """
    settings = get_settings()
    for _, group, name, value in PINS:
        setter(getattr(settings, group), name, value)


def pinned_settings() -> dict[str, Any]:
    """Read the settings B6 depends on back from Reef, as the record holds them.

    :returns: the call, each pinned setting by its name, and the effective
        limit
    """
    settings = get_settings()
    found: dict[str, Any] = {"call": world_tool.B6_CALL}
    for key, group, name, _ in PINS:
        found[key] = getattr(getattr(settings, group), name)
    found["effective_limit"] = max(
        1, min(world_tool.B6_LIMIT, settings.search.max_results)
    )
    return found


def world_hit(hit: dict[str, Any]) -> dict[str, str]:
    """Write a search hit as a world ref.

    :param hit: one result of ``search_engrams``
    :returns: ``kind`` (``engram`` or ``file``) and ``ref``; a file by its
        filename, as the world names it
    """
    if hit["kind"] == "file":
        return {"kind": "file", "ref": f"{hit['space']}/file/{hit['filename']}"}
    return {"kind": "engram", "ref": f"{hit['space']}/{hit['path']}"}


async def search_turn(principal: Principal, text: str) -> list[dict[str, str]]:
    """Search one turn by itself, by words alone, as B6 does.

    :param principal: the person the world is loaded as
    :param text: the turn's text
    :returns: the first five hits, as world refs
    """
    hits = await search_engrams(
        principal,
        text,
        limit=world_tool.B6_LIMIT,
        semantic=False,
        rerank=False,
        files=True,
    )
    return [world_hit(hit) for hit in hits[: world_tool.B6_LIMIT]]


async def search_turns(
    principal: Principal, turns: Iterable[world_tool.Turn]
) -> list[dict[str, Any]]:
    """Search each turn alone, without the one before it.

    :param principal: the person the world is loaded as
    :param turns: the turns
    :returns: per turn its id, family and hits
    """
    return [
        {
            "id": turn.id,
            "family": turn.family,
            "hits": await search_turn(principal, turn.text),
        }
        for turn in turns
    ]


def b6_record(
    inputs: dict[str, str], world_root: Path, repo: Path, turns: list[dict[str, Any]]
) -> dict[str, Any]:
    """Put together the B6 record, once the inputs are known not to have moved.

    :param inputs: the input digests, taken before the world was read, exported
        and loaded (:func:`world.input_digests`)
    :param world_root: the world folder
    :param repo: the repository root
    :param turns: the searched turns, from :func:`search_turns`
    :returns: ``inputs``, ``settings``, ``turns``, and ``rates``, the share
        found of every family (ruling 9)
    :raises LoadError: when an input changed while the search ran
    """
    now = world_tool.input_digests(world_root, repo)
    changed = sorted(key for key, value in inputs.items() if now.get(key) != value)
    if changed or now.keys() != inputs.keys():
        raise LoadError(
            f"{', '.join(changed) or 'the inputs'} changed during the search; "
            "run it again"
        )
    checks = world_tool.Checks(world_schema.load_world(world_root), repo=repo)
    return {
        "inputs": inputs,
        "settings": pinned_settings(),
        "turns": turns,
        "rates": rates(checks, turns),
    }


def write_json(path: Path, data: object) -> None:
    """Write JSON to a file, making its folder when it is missing.

    :param path: the file
    :param data: the data
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def projected(measured: dict[str, Any]) -> dict[str, Any]:
    """Add to measured rates the planned turns and the found turns projected to them.

    This is the pilot's diagnostic only (plan section 6, Pilot).

    :param measured: the rates, from :func:`rates`
    :returns: the same rates, each with ``planned`` and ``projected``
    """
    out: dict[str, Any] = {}
    total = 0.0
    for family in world_schema.FAMILIES:
        share = measured[family]["share"]
        planned = PLANNED_TURNS.get(family, 0)
        guess = round(share * planned, 1) if share is not None else None
        total += guess or 0.0
        out[family] = measured[family] | {"planned": planned, "projected": guess}
    out["all"] = measured["all"] | {
        "planned": sum(PLANNED_TURNS.values()),
        "projected": round(total, 1),
    }
    return out


def rates(checks: world_tool.Checks, turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Count per family how many turns found an expected item.

    Only what was measured is recorded: no planned sizes and no projection,
    since rulings 9 and 10 changed the sizes the plan gave.

    :param checks: the world's checks, for the expected items
    :param turns: the searched turns
    :returns: per family the turns, those found and the share found; and
        ``all``
    """
    asked, found = checks.found_per_family(turns)
    out: dict[str, Any] = {}
    for family in [*world_schema.FAMILIES, "all"]:
        n = sum(asked.values()) if family == "all" else asked[family]
        hits = sum(found.values()) if family == "all" else found[family]
        out[family] = {
            "turns": n,
            "found": hits,
            "share": round(hits / n, 3) if n else None,
        }
    return out


async def pilot(world_root: Path, chosen: list[str]) -> Path:
    """Load the world locally and search the chosen turns as B6 does.

    :param world_root: the world folder
    :param chosen: turn ids, or ids of questions and conversations
    :returns: where the pilot record was written
    :raises ValueError: when an id names no turn, or the world cannot be
        exported
    :raises LoadError: when the world cannot be loaded, or an input changed
        during the search
    :raises evalkit.NotLocal: when the database is not on this machine
    """
    import evalkit
    import seed

    from reef.db import DB

    inputs = world_tool.input_digests(world_root, world_tool.REPO)
    world = world_schema.load_world(world_root)
    checks = world_tool.Checks(world)
    wanted = set(chosen)
    turns = [t for t in checks.turns if t.id in wanted or t.entry in wanted]
    unknown = wanted - {t.id for t in turns} - {t.entry for t in turns}
    if unknown:
        raise ValueError(f"no turn has the id {', '.join(sorted(unknown))}")
    export, _ = world_tool.export_world(world)
    app_dsn = get_settings().dsn
    seed_dsn = seed.superuser_dsn(app_dsn)
    evalkit.refuse_unless_local(app_dsn, seed_dsn)
    pin()
    await DB.start_connection_pool()
    try:
        principal = await evalkit.ensure_eval_person(
            seed_dsn, world_email(export["digest"]), "Eval world"
        )
        await ensure_shared_space(principal, "gezin")
        loaded = await load_export(principal, export)
        searched = await search_turns(principal, turns)
    finally:
        await DB.close_connection_pool()
    record = b6_record(inputs, world_root, world_tool.REPO, searched)
    record["rates"] = projected(record["rates"])
    path = world_root / PILOT
    write_json(path, record)
    print(f"wrote {loaded.engrams} engrams and {loaded.files} files")
    return path


def main(argv: list[str] | None = None) -> int:
    """Run the pilot from the command line.

    :param argv: the arguments, without the program's name
    :returns: the exit code
    """
    parser = argparse.ArgumentParser(
        prog="world_load.py", description="Load and search the eval world locally."
    )
    parser.add_argument(
        "--world", type=Path, default=world_tool.WORLD, help="the world folder"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("pilot", help="search chosen turns as B6 does")
    run.add_argument("turns", nargs="+", help="turn, question or conversation ids")
    args = parser.parse_args(argv)
    import evalkit

    try:
        path = asyncio.run(pilot(args.world, args.turns))
    except (ValueError, LoadError, evalkit.NotLocal) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
