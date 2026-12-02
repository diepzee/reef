"""Read the eval world's files and check that each has the right form.

The formats are section 3 of ``eval/world/plan/PLAN.md``; every one has a
valid example under ``eval/world/examples/``. This module checks form only:
fields and their types, ids and the references between them, anchors that
are not empty, periods in order, and one manifest entry per engram and file.
Whether the world meets the acceptance criteria (A1 to B6) is checked on top
of this by ``world.py validate``.

Use :func:`load_world` to read a world folder, then :func:`check_schema`.
:func:`check_export`, :func:`check_questions_export` and
:func:`check_recall_sets` check the three files ``world.py export`` writes.
"""

import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from reef.codes import codes
from reef.engrams import InvalidPath, normalize_path
from reef.indexfields import reference_targets, resolve_references
from reef.models import LinkKind
from reef.relations import InvalidRelations, take_block

FROZEN = date(2026, 11, 30)
"""The day the world stands still. A fact that starts later is a plan."""

STAGES = ("roster", "facts", "world", "questions")
"""The stages of ``validate --stage``, in the order the world is built."""

SPACES = ("personal", "gezin")
"""The world's two spaces."""

DOMAINS = (
    "work",
    "career",
    "house",
    "money",
    "kids",
    "running",
    "choir",
    "travel",
    "everyday",
    "people",
)
"""The domains a fact belongs to."""

FOLDERS = {
    "house": "huis",
    "money": "geld",
    "kids": "kinderen",
    "running": "lopen",
    "choir": "koor",
    "travel": "reizen",
    "everyday": "thuis",
}
"""Each domain's engram folder, where it differs from the domain's name."""

ENGRAM_FOLDERS = frozenset(FOLDERS.get(domain, domain) for domain in DOMAINS)
"""Every folder an engram path may start with."""

KINDS = ("ref", "log", "how", "meet", "dec", "proj", "list")
"""Kinds of engram, in the order of A7."""

LANGUAGES = ("nl", "en")
"""The world's two languages."""

VALUE_TYPES = ("amount", "number", "date", "name", "code", "text")
"""What a fact's value is."""

CHANGES = ("replaced", "updated")
"""How a fact replaces an earlier one."""

FAMILIES = (
    "plain",
    "paraphrase",
    "cross_language",
    "identifier",
    "updated",
    "replaced",
    "follow_up",
    "change_of_subject",
    "linked",
    "file",
    "two_engrams",
    "code",
)
"""Question families, as in section B of the acceptance criteria."""

CONVERSATIONS = ("follow_up", "change_of_subject")
"""Families whose entries are two questions in one conversation."""

SMALL_POOLS = {"updated": 1, "replaced": 1, "linked": 1, "two_engrams": 2}
"""The smallest pool per family; every other family needs three facts."""

LENGTHS = ("short", "middle", "long")
"""Length bands of an outline."""

OUTLINE_ROLES = ("replaced", "replacing", "updated")
"""What an outline says an engram does in a change over time."""

FILE_FORMATS = ("md", "txt", "html")
"""File formats the world uses."""

VERDICTS = ("good", "fix", "bad")
"""What a reviewer may say of an item."""

POINTS = ("natural", "true", "fits", "no_assumption", "stable")
"""B5's five points, as keys of a review record."""

POOLED = frozenset({"plain", "paraphrase"})
"""Families whose slots are one pool: a slot of either holds a question of
either (ruling 9 in ``reviews/RULINGS.md``)."""

OVERRIDES = "reviews/overrides.toml"
"""Where the owner's rulings on reviewed points stand (ruling 14)."""

HISTORY = "reviews/history.toml"
"""Where the ids dropped or renamed after a review are listed (ruling 16)."""

CLARITY = ("clear", "unclear")
"""Values of ``alone`` and ``together`` in a follow_up review."""

WRITER = "claude-opus-5.5"
"""The model that writes every unit."""

REVIEWER = "gpt-6.2-sol"
"""The model that reviews every unit."""

EXPORT_FORMAT = "reef-eval-world"
"""The format marker of ``export.json``."""

EXPORT_VERSION = 2
"""The export schema version, the same as Reef's own JSON export."""

PHONE = re.compile(r"000 00 00 \d\d")
_ROSTER_ID = {
    "person": re.compile(r"p-[a-z0-9]+(?:-[a-z0-9]+)*"),
    "org": re.compile(r"o-[a-z0-9]+(?:-[a-z0-9]+)*"),
    "place": re.compile(r"pl-[a-z0-9]+(?:-[a-z0-9]+)*"),
}
_EVENT_ID = re.compile(r"t-\d{2,}")
_FACT_ID = re.compile(rf"({'|'.join(DOMAINS)})-(\d{{3}})")
_PAIR_ID = re.compile(r"l-\d{2,}")
_ITEM_ID = re.compile(r"[a-z][a-z0-9_]*(?:-[a-z0-9_]+)*")
_CRITERION = re.compile(r"[A-D]\d+")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SEGMENT = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_FILENAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\.(md|txt|html)")
_DECIMAL = re.compile(r"-?(0|[1-9]\d*)(\.\d*[1-9])?")
"""The plan's ``-?\\d+(\\.\\d+)?``, written one way only: no leading zero and
no trailing zero after the point. So ``1.250``, which a Dutch text means as
1250, is refused instead of read as 1.25."""
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_UPDATE_LINE = re.compile(r"\*\*Update (\d{4}-\d{2}-\d{2}):\*\* \S")
_LABELLED_LINK = re.compile(r"\[\[[^\[\]\n]*\|[^\[\]\n]*\]\]")
_WIKI_TARGET = re.compile(r"\[\[([^\[\]\n]+)\]\]")
_REVIEW_FILE = re.compile(r"(.+)-r(\d+)\.toml")
_FILE_KEY = re.compile(r"world-[0-9a-f]{12}/" + _FILENAME.pattern)


@dataclass(frozen=True)
class Problem:
    """One thing in the world that does not have the right form.

    :param where: the file, relative to the world folder
    :param item: the id or ref of the item, or ``""`` for the whole file
    :param message: what is wrong, in plain words
    """

    where: str
    item: str
    message: str

    def __str__(self) -> str:
        """Write the problem as one line.

        :returns: ``where [item]: message``
        """
        item = f" [{self.item}]" if self.item else ""
        return f"{self.where}{item}: {self.message}"


@dataclass(frozen=True)
class Row:
    """One table of a TOML file, with where it came from.

    :param source: the file, relative to the world folder
    :param unit: the unit that wrote it: the file's name without ``.toml``
    :param data: the table as TOML reads it
    """

    source: str
    unit: str
    data: dict[str, Any]

    @property
    def id(self) -> str:
        """Name the row by its ``id`` or ``ref``.

        :returns: the id, the ref, or ``""``
        """
        value = self.data.get("id", self.data.get("ref", ""))
        return value if isinstance(value, str) else ""


@dataclass(frozen=True)
class Engram:
    """One engram file.

    :param ref: ``<space>/<path>``
    :param space: the space it is in
    :param path: its path inside the space
    :param source: the file, relative to the world folder
    :param title: the title of its front matter
    :param tags: the tags of its front matter
    :param body: its text after the front matter, relation block included
    :param text: its body with the relation block taken out
    :param replaces: refs of the engrams its relation block replaces
    """

    ref: str
    space: str
    path: str
    source: str
    title: str
    tags: tuple[str, ...]
    body: str
    text: str
    replaces: tuple[str, ...]


@dataclass(frozen=True)
class WorldFile:
    """One stored file of the world.

    :param ref: ``<space>/file/<filename>``
    :param space: the space it is in
    :param filename: its name
    :param source: the file, relative to the world folder
    :param data: its bytes
    """

    ref: str
    space: str
    filename: str
    source: str
    data: bytes


@dataclass
class World:
    """Everything read from a world folder.

    Lists keep the order of the files, so a duplicate can be reported.

    :param root: the world folder
    """

    root: Path
    events: list[Row] = field(default_factory=list)
    roster: list[Row] = field(default_factory=list)
    words: list[Row] = field(default_factory=list)
    pairs: list[Row] = field(default_factory=list)
    facts: list[Row] = field(default_factory=list)
    outline_engrams: list[Row] = field(default_factory=list)
    outline_files: list[Row] = field(default_factory=list)
    manifest_engrams: list[Row] = field(default_factory=list)
    manifest_files: list[Row] = field(default_factory=list)
    engrams: dict[str, Engram] = field(default_factory=dict)
    files: dict[str, WorldFile] = field(default_factory=dict)
    slots: list[Row] = field(default_factory=list)
    drafts: list[Row] = field(default_factory=list)
    questions: list[Row] = field(default_factory=list)
    conversations: list[Row] = field(default_factory=list)
    reviews: list[Row] = field(default_factory=list)
    overrides: list[Row] = field(default_factory=list)
    dropped: list[Row] = field(default_factory=list)
    renamed: list[Row] = field(default_factory=list)
    present: set[str] = field(default_factory=set)
    problems: list[Problem] = field(default_factory=list)

    def fact(self, fact_id: str) -> Row | None:
        """Find a fact by its id.

        :param fact_id: the id
        :returns: the first fact with that id, or None
        """
        return next((row for row in self.facts if row.id == fact_id), None)

    def anchors(self, fact_id: str) -> list[str]:
        """List every anchor a manifest gives for a fact.

        :param fact_id: the fact's id
        :returns: the anchors, in manifest order
        """
        return [
            entry["anchor"]
            for row in self.manifest_engrams + self.manifest_files
            for entry in _tables(row.data.get("facts"))
            if entry.get("id") == fact_id and isinstance(entry.get("anchor"), str)
        ]


# --- reading --------------------------------------------------------------------


def _toml(world: World, path: Path) -> dict[str, Any] | None:
    """Read one TOML file, or note why it cannot be read.

    :param world: the world, which collects the problem
    :param path: the file
    :returns: its tables, or None when it is not valid TOML
    """
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        world.problems.append(
            Problem(_rel(world, path), "", f"not valid TOML: {error}")
        )
        return None


def _rel(world: World, path: Path) -> str:
    """Write a path relative to the world folder.

    :param world: the world
    :param path: a path inside it
    :returns: the relative path, with forward slashes
    """
    return path.relative_to(world.root).as_posix()


def _rows(
    world: World, path: Path, tables: dict[str, list[Row]], top: dict[str, Any]
) -> None:
    """Split a TOML file's arrays of tables into rows.

    :param world: the world, which collects problems
    :param path: the file
    :param tables: per array name, the list its rows go to
    :param top: the file's parsed content
    """
    source = _rel(world, path)
    for key, value in top.items():
        if key not in tables:
            world.problems.append(Problem(source, "", f"unknown table {key!r}"))
            continue
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            world.problems.append(Problem(source, "", f"{key!r} must be [[{key}]]"))
            continue
        tables[key].extend(Row(source, path.stem, row) for row in value)


def _split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Split an engram file into its TOML front matter and its body.

    The same layout as the test account's engrams.

    :param text: the file's text, starting with a ``+++`` line
    :returns: the front matter and the body
    :raises ValueError: when the front matter is missing, unclosed or not TOML
    """
    head, sep, rest = text.partition("+++\n")
    if head or not sep:
        raise ValueError("does not start with +++ front matter")
    meta, sep, body = rest.partition("\n+++\n")
    if not sep:
        raise ValueError("front matter is not closed with +++")
    try:
        return tomllib.loads(meta), body.lstrip("\n")
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"front matter is not valid TOML: {error}") from None


def _read_engram(world: World, space: str, path: Path) -> None:
    """Read one engram file into the world.

    :param world: the world
    :param space: the space folder it is in
    :param path: the file
    """
    source = _rel(world, path)
    inner = path.relative_to(world.root / "engrams" / space).as_posix()
    ref = f"{space}/{inner}"
    try:
        meta, body = _split_front_matter(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        world.problems.append(Problem(source, ref, str(error)))
        return
    for key in meta.keys() - {"title", "tags"}:
        world.problems.append(Problem(source, ref, f"unknown front matter {key!r}"))
    title = meta.get("title")
    tags = meta.get("tags")
    if not _is_text(title):
        world.problems.append(Problem(source, ref, "front matter needs a title"))
        title = ""
    if not _is_str_list(tags):
        world.problems.append(
            Problem(source, ref, "front matter needs tags, a list of strings")
        )
        tags = []
    try:
        text, relations = take_block(body)
    except InvalidRelations as error:
        world.problems.append(Problem(source, ref, f"bad relation block: {error.code}"))
        text, relations = body, None
    replaces: tuple[str, ...] = ()
    if relations is not None:
        for kind in relations.given:
            if kind is not LinkKind.SUPERSEDES:
                world.problems.append(
                    Problem(source, ref, f"relation {kind.value!r} is not used here")
                )
        targets = list(relations.given.get(LinkKind.SUPERSEDES, ()))
        written = Counter(_WIKI_TARGET.findall(body)) - Counter(
            _WIKI_TARGET.findall(text)
        )
        for target, count in written.items():
            if count > 1:
                world.problems.append(
                    Problem(source, ref, f"the relation block names {target!r} twice")
                )
        for target in targets:
            if not resolve_references([target], space):
                world.problems.append(
                    Problem(source, ref, f"relation target {target!r} names no path")
                )
        replaces = tuple(
            f"{target['space']}/{target['path']}"
            for target in resolve_references(targets, space)
        )
    world.engrams[ref] = Engram(
        ref=ref,
        space=space,
        path=inner,
        source=source,
        title=title,
        tags=tuple(tags),
        body=body,
        text=text,
        replaces=replaces,
    )


def load_world(root: Path) -> World:
    """Read every file of a world folder.

    Files that cannot be read are noted in ``World.problems``; the rest is
    read. Folders the formats do not name, such as ``plan/``, ``examples/``
    and ``build/``, are left alone.

    :param root: the world folder, such as ``eval/world`` or a copy of
        ``eval/world/examples``
    :returns: what was read
    """
    world = World(root=root)
    single = {
        "timeline.toml": {"event": world.events},
        "roster.toml": {
            "person": world.roster,
            "org": world.roster,
            "place": world.roster,
            "word": world.words,
        },
        "links/pairs.toml": {"pair": world.pairs},
        OVERRIDES: {"override": world.overrides},
        HISTORY: {"dropped": world.dropped, "renamed": world.renamed},
    }
    for name, tables in single.items():
        path = root / name
        if path.is_file():
            world.present.add(name)
            if (top := _toml(world, path)) is not None:
                _rows(world, path, tables, top)
    folders = {
        "facts": {"fact": world.facts},
        "outline": {"engram": world.outline_engrams, "file": world.outline_files},
        "manifest": {"engram": world.manifest_engrams, "file": world.manifest_files},
        "slots": {"slot": world.slots},
        "drafts": {"draft": world.drafts},
        "questions": {"question": world.questions, "conversation": world.conversations},
    }
    for name, tables in folders.items():
        for path in sorted((root / name).glob("*.toml")):
            world.present.add(name)
            if (top := _toml(world, path)) is not None:
                _rows(world, path, tables, top)
    for path in sorted((root / "reviews").glob("*.toml")):
        if _rel(world, path) in (OVERRIDES, HISTORY):
            continue
        if (top := _toml(world, path)) is not None:
            world.reviews.append(Row(_rel(world, path), path.stem, top))
    for space_dir in sorted((root / "engrams").glob("*")):
        world.present.add("engrams")
        if not space_dir.is_dir() or space_dir.name not in SPACES:
            world.problems.append(
                Problem(_rel(world, space_dir), "", f"spaces are {', '.join(SPACES)}")
            )
            continue
        for path in sorted(space_dir.rglob("*")):
            if path.is_file():
                _read_engram(world, space_dir.name, path)
    for space_dir in sorted((root / "files").glob("*")):
        world.present.add("files")
        if not space_dir.is_dir() or space_dir.name not in SPACES:
            world.problems.append(
                Problem(_rel(world, space_dir), "", f"spaces are {', '.join(SPACES)}")
            )
            continue
        for path in sorted(space_dir.rglob("*")):
            if path.is_file():
                inner = path.relative_to(space_dir).as_posix()
                ref = f"{space_dir.name}/file/{inner}"
                world.files[ref] = WorldFile(
                    ref, space_dir.name, inner, _rel(world, path), path.read_bytes()
                )
    return world


# --- small checks ---------------------------------------------------------------


def _is_text(value: object) -> bool:
    """Tell whether a value is a string with something in it.

    :param value: any value
    :returns: whether it is a non-blank string
    """
    return isinstance(value, str) and bool(value.strip())


def _is_str_list(value: object) -> bool:
    """Tell whether a value is a list of strings.

    :param value: any value
    :returns: whether it is one
    """
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _strings(value: object) -> list[str]:
    """Return a list of strings, or nothing when the value is not one.

    The value's own problem is reported by :func:`_fields`.

    :param value: any value
    :returns: the list, or an empty one
    """
    return value if _is_str_list(value) else []


def _tables(value: object) -> list[dict[str, Any]]:
    """Return the tables in a list, or nothing when the value is not a list.

    :param value: any value
    :returns: the tables in it
    """
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _is_date(value: object) -> bool:
    """Tell whether a value is a TOML date without a time.

    :param value: any value
    :returns: whether it is one
    """
    return isinstance(value, date) and not isinstance(value, datetime)


def _is_period(value: object) -> bool:
    """Tell whether a value is a list of two dates.

    :param value: any value
    :returns: whether it is one
    """
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(_is_date(item) for item in value)
    )


def iso_date(value: object) -> date | None:
    """Read an ISO date written as text.

    :param value: any value
    :returns: the date, or None when the value is not one
    """
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


_CHECKS = {
    "text": (_is_text, "a string that is not empty"),
    "str": (lambda v: isinstance(v, str), "a string"),
    "list": (_is_str_list, "a list of strings"),
    "date": (_is_date, "a date such as 2026-05-08"),
    "period": (_is_period, "two dates, [from, to]"),
    "bool": (lambda v: isinstance(v, bool), "true or false"),
    "int": (lambda v: isinstance(v, int) and not isinstance(v, bool), "a number"),
    "table": (lambda v: isinstance(v, dict), "a table"),
    "tables": (
        lambda v: isinstance(v, list) and all(isinstance(i, dict) for i in v),
        "a list of tables",
    ),
}


def _fields(
    data: dict[str, Any],
    required: dict[str, str],
    optional: dict[str, str],
    report: "_Report",
) -> bool:
    """Check a table's fields: none missing, none unknown, each of its type.

    :param data: the table
    :param required: field names that must be there, to their type name
    :param optional: field names that may be there, to their type name
    :param report: where problems go
    :returns: whether every field is there and of its type
    """
    ok = True
    for name in required.keys() - data.keys():
        report(f"missing field {name!r}")
        ok = False
    for name in data.keys() - required.keys() - optional.keys():
        report(f"unknown field {name!r}")
        ok = False
    for name, kind in (required | optional).items():
        if name in data:
            check, wanted = _CHECKS[kind]
            if not check(data[name]):
                report(f"{name!r} must be {wanted}")
                ok = False
    return ok


class _Report:
    """Collects the problems of one item."""

    def __init__(self, problems: list[Problem], where: str, item: str) -> None:
        """Point at the item the next problems are about.

        :param problems: the list problems go to
        :param where: the file
        :param item: the item's id or ref
        """
        self.problems = problems
        self.where = where
        self.item = item

    def __call__(self, message: str) -> None:
        """Note one problem.

        :param message: what is wrong
        """
        self.problems.append(Problem(self.where, self.item, message))


def _start(data: dict[str, Any]) -> date | None:
    """Return when a fact or event starts: its date or its period's start.

    :param data: the fact or event
    :returns: the start, or None when it has neither
    """
    if _is_date(data.get("date")):
        return data["date"]
    if _is_period(data.get("period")):
        return data["period"][0]
    return None


def _when(data: dict[str, Any], report: _Report) -> None:
    """Check that an item has a date or a period, not both, in order.

    :param data: the fact or event
    :param report: where problems go
    """
    if ("date" in data) == ("period" in data):
        report("needs a date or a period, not both")
    period = data.get("period")
    if _is_period(period) and period[0] > period[1]:
        report(f"period ends before it starts: {period[0]} to {period[1]}")


def _plan(data: dict[str, Any], report: _Report) -> None:
    """Check that ``plan`` is true exactly when the item starts after the freeze.

    :param data: the fact or event
    :param report: where problems go
    """
    start = _start(data)
    if start is None:
        return
    if data.get("plan", False) != (start > FROZEN):
        report(f"plan must be {str(start > FROZEN).lower()}: it starts on {start}")


def _duplicates(rows: list[Row], problems: list[Problem], what: str) -> None:
    """Report every id that occurs twice.

    :param rows: the rows to look at
    :param problems: where problems go
    :param what: what the ids are, for the message
    """
    counts = Counter(row.id for row in rows if row.id)
    for row in rows:
        if counts[row.id] > 1:
            problems.append(
                Problem(row.source, row.id, f"{what} occurs more than once")
            )
            counts[row.id] = 0


def fact_range(unit: str) -> range | None:
    """Return the fact numbers a unit may use.

    F units, and the first of two batches, use 001 to 249; a ``-b`` batch
    250 to 499. E units add facts at 500 to 599, a ``-b`` batch 600 to 699.
    X units use 700 to 799, and ``E-patch`` 800 to 849.

    :param unit: the unit's name, such as ``F-house-a``
    :returns: the numbers, or None for a unit that writes no facts
    """
    if unit == "E-patch":
        return range(800, 850)
    if re.fullmatch(r"X-[ab]", unit):
        return range(700, 800)
    match = re.fullmatch(r"([FE])-([a-z]+)(?:-([ab]))?", unit)
    if match is None or match[2] not in DOMAINS:
        return None
    second = match[3] == "b"
    if match[1] == "F":
        return range(250, 500) if second else range(1, 250)
    return range(600, 700) if second else range(500, 600)


def unit_domain(unit: str) -> str | None:
    """Return the domain of an F or E unit.

    :param unit: the unit's name
    :returns: the domain, or None for any other unit
    """
    match = re.fullmatch(r"[FE]-([a-z]+)(?:-[ab])?", unit)
    return match[1] if match and match[1] in DOMAINS else None


def engram_ref_problem(ref: object) -> str | None:
    """Say what is wrong with the form of an engram ref.

    A ref is ``<space>/<folder>/<name>.md``: lower case ASCII words joined by
    ``-``, one folder per domain, and unchanged by Reef's ``normalize_path``.

    :param ref: the ref
    :returns: what is wrong, or None when it has the right form
    """
    if not isinstance(ref, str):
        return "an engram ref must be a string"
    space, _, path = ref.partition("/")
    if space not in SPACES:
        return f"{ref!r} does not start with a space ({', '.join(SPACES)})"
    try:
        if normalize_path(path) != path:
            return f"{ref!r} changes when Reef stores it"
    except InvalidPath:
        return f"{ref!r} is not a path Reef accepts"
    parts = path.removesuffix(".md").split("/")
    if len(parts) != 2 or not all(_SEGMENT.fullmatch(part) for part in parts):
        return f"{ref!r} must be <space>/<folder>/<name>.md in lower case words and -"
    if parts[0] not in ENGRAM_FOLDERS:
        return f"{ref!r} is not in a domain folder"
    return None


def file_ref_problem(ref: object) -> str | None:
    """Say what is wrong with the form of a file ref.

    :param ref: the ref, ``<space>/file/<filename>``
    :returns: what is wrong, or None when it has the right form
    """
    if not isinstance(ref, str):
        return "a file ref must be a string"
    space, _, rest = ref.partition("/")
    kind, _, filename = rest.partition("/")
    if space not in SPACES or kind != "file" or not _FILENAME.fullmatch(filename):
        return f"{ref!r} must be <space>/file/<name>.md, .txt or .html in lower case"
    return None


def ref_problem(ref: object) -> str | None:
    """Say what is wrong with the form of an engram or file ref.

    :param ref: the ref
    :returns: what is wrong, or None when it has the right form
    """
    if isinstance(ref, str) and ref.partition("/")[2].startswith("file/"):
        return file_ref_problem(ref)
    return engram_ref_problem(ref)


def _squash(text: str) -> str:
    """Lower-case a text and make each run of white space one space.

    :param text: any text
    :returns: the text, as anchors and briefs are compared
    """
    return " ".join(text.lower().split())


# --- the check --------------------------------------------------------------------


class _Checker:
    """Checks one world at one stage."""

    def __init__(self, world: World, stage: str | None) -> None:
        """Prepare the lookups the checks share.

        :param world: the world
        :param stage: the stage, or None for every format
        :raises ValueError: for an unknown stage
        """
        if stage is not None and stage not in STAGES:
            raise ValueError(f"stage must be one of {', '.join(STAGES)}")
        self.world = world
        self.stage = stage
        self.level = STAGES.index(stage) if stage else len(STAGES) - 1
        self.problems: list[Problem] = [
            p for p in world.problems if self.at(stage_of(p.where))
        ]
        self.roster_ids = {row.id for row in world.roster}
        self.event_ids = {row.id for row in world.events}
        self.fact_ids = {row.id for row in world.facts}
        self.pair_ids = {row.id for row in world.pairs}
        self.slots = {row.id: row for row in world.slots}
        self.dropped = dropped_ids(world)
        self.renamed = renamed_ids(world)
        self.declared = (
            {row.id for row in world.outline_engrams + world.outline_files}
            | {row.data.get("source") for row in world.pairs}
            | {row.data.get("card") for row in world.pairs}
        )

    def at(self, stage: str) -> bool:
        """Tell whether a stage's formats are checked.

        :param stage: the stage that brings a format in
        :returns: whether the current stage reaches it
        """
        return self.level >= STAGES.index(stage)

    def ref(self, ref: object, report: _Report, what: str = "ref") -> bool:
        """Check a ref by the stage's rule.

        At stage ``roster`` only its form is checked. At ``facts`` an outline
        or ``links/pairs.toml`` must declare it. From ``world`` on it must
        name an engram or file that exists.

        :param ref: the ref
        :param report: where problems go
        :param what: what the ref is, for the message
        :returns: whether it holds
        """
        if (problem := ref_problem(ref)) is not None:
            report(f"{what}: {problem}")
            return False
        if self.at("world"):
            if ref not in self.world.engrams and ref not in self.world.files:
                report(f"{what} {ref!r} names no engram or file")
                return False
        elif self.at("facts") and ref not in self.declared:
            report(f"{what} {ref!r} is not declared in an outline or pairs.toml")
            return False
        return True

    def facts_known(self, ids: object, report: _Report, what: str) -> None:
        """Check that every fact id in a list exists.

        :param ids: the list
        :param report: where problems go
        :param what: the field, for the message
        """
        if not isinstance(ids, list):
            return
        ids = [i for i in ids if isinstance(i, str)]
        for fact_id in ids:
            if fact_id not in self.fact_ids:
                report(f"{what} names unknown fact {fact_id!r}")
        for fact_id, count in Counter(ids).items():
            if count > 1:
                report(f"{what} names {fact_id!r} twice")

    def roster_known(self, ids: object, report: _Report, what: str) -> None:
        """Check that every roster id in a list exists.

        :param ids: the list
        :param report: where problems go
        :param what: the field, for the message
        """
        if isinstance(ids, list):
            for roster_id in ids:
                if isinstance(roster_id, str) and roster_id not in self.roster_ids:
                    report(f"{what} names unknown roster id {roster_id!r}")

    def run(self) -> list[Problem]:
        """Run every check the stage reaches.

        :returns: every problem found
        """
        self.required()
        self.timeline()
        self.roster()
        if self.at("facts"):
            self.facts()
            self.pairs()
            self.outlines()
        if self.at("world"):
            self.engrams()
            self.files()
            self.manifests()
        if self.at("questions"):
            self.slot_rows()
            self.draft_rows()
            self.question_rows()
        self.reviews()
        self.override_rows()
        self.history_rows()
        return self.problems

    def required(self) -> None:
        """Report the files and folders the stage needs that are not there."""
        needed = ["timeline.toml", "roster.toml"]
        if self.at("facts"):
            needed += ["links/pairs.toml", "facts", "outline"]
        if self.at("world"):
            needed += ["engrams", "manifest"]
        if self.at("questions"):
            needed += ["slots", "drafts", "questions"]
        for name in needed:
            if name not in self.world.present:
                self.problems.append(Problem(name, "", "is missing"))

    def timeline(self) -> None:
        """Check ``timeline.toml``."""
        for row in self.world.events:
            report = _Report(self.problems, row.source, row.id)
            _fields(
                row.data,
                {"id": "text", "summary": "text"},
                {"date": "date", "period": "period", "plan": "bool"},
                report,
            )
            if not _EVENT_ID.fullmatch(row.id):
                report("an event id is t-NN")
            _when(row.data, report)
            _plan(row.data, report)
        _duplicates(self.world.events, self.problems, "event id")

    def roster(self) -> None:
        """Check ``roster.toml``: people, organisations, places and words."""
        for row in self.world.roster:
            report = _Report(self.problems, row.source, row.id)
            _fields(
                row.data,
                {"id": "text", "name": "text", "aliases": "list", "roles": "list"},
                {"phone": "str", "email": "str", "address": "text", "card": "str"},
                report,
            )
            if not any(pattern.fullmatch(row.id) for pattern in _ROSTER_ID.values()):
                report("a roster id starts with p-, o- or pl-, then lower case words")
            phone = row.data.get("phone")
            if isinstance(phone, str) and not PHONE.fullmatch(phone):
                report(f"phone {phone!r} must look like 000 00 00 NN")
            email = row.data.get("email")
            if isinstance(email, str) and not email.endswith(".example"):
                report(f"e-mail {email!r} must end in .example")
            if "card" in row.data:
                self.ref(row.data["card"], report, "card")
                if ref_problem(row.data["card"]) is None and row.data["card"].partition(
                    "/"
                )[2].startswith("file/"):
                    report("a card is an engram, not a file")
        _duplicates(self.world.roster, self.problems, "roster id")
        for row in self.world.words:
            _fields(
                row.data,
                {"text": "text"},
                {},
                _Report(self.problems, row.source, ""),
            )
        texts = Counter(row.data.get("text") for row in self.world.words)
        for text, count in texts.items():
            if count > 1:
                self.problems.append(
                    Problem("roster.toml", str(text), "word occurs more than once")
                )

    def facts(self) -> None:
        """Check every ``facts/<unit>.toml``."""
        for row in self.world.facts:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {
                    "id": "text",
                    "domain": "text",
                    "statement": "text",
                    "about": "list",
                    "origin": "text",
                },
                {
                    "date": "date",
                    "period": "period",
                    "value": "text",
                    "type": "text",
                    "attribute": "text",
                    "supersedes": "text",
                    "change": "text",
                    "plan": "bool",
                    "event": "text",
                },
                report,
            )
            match = _FACT_ID.fullmatch(row.id)
            if match is None:
                report("a fact id is <domain>-NNN")
            elif match[1] != data.get("domain"):
                report(f"the id's domain differs from domain {data.get('domain')!r}")
            if data.get("domain") not in DOMAINS:
                report(f"domain must be one of {', '.join(DOMAINS)}")
            if data.get("origin") != row.unit:
                report(f"origin must be {row.unit!r}, the file it is in")
            numbers = fact_range(row.unit)
            if numbers is None:
                report(f"unit {row.unit!r} does not write facts")
            elif match is not None and int(match[2]) not in numbers:
                report(
                    f"unit {row.unit} uses fact numbers "
                    f"{numbers.start:03}-{numbers.stop - 1:03}"
                )
            domain = unit_domain(row.unit)
            if domain is not None and data.get("domain") != domain:
                report(f"unit {row.unit} writes facts of domain {domain!r}")
            if isinstance(data.get("about"), list) and not data["about"]:
                report("about names nobody")
            self.roster_known(data.get("about"), report, "about")
            _when(data, report)
            _plan(data, report)
            self.value(data, report)
            if ("supersedes" in data) != ("change" in data):
                report("supersedes and change come together, or neither")
            if "change" in data and data["change"] not in CHANGES:
                report(f"change must be one of {', '.join(CHANGES)}")
            supersedes = data.get("supersedes")
            if supersedes is not None:
                if supersedes == row.id:
                    report("a fact cannot supersede itself")
                elif supersedes not in self.fact_ids:
                    report(f"supersedes unknown fact {supersedes!r}")
            if "event" in data and data["event"] not in self.event_ids:
                report(f"event {data['event']!r} is not in the timeline")
        _duplicates(self.world.facts, self.problems, "fact id")

    def value(self, data: dict[str, Any], report: _Report) -> None:
        """Check a fact's value, its type and its attribute.

        :param data: the fact
        :param report: where problems go
        """
        keys = {"value", "type", "attribute"} & data.keys()
        if keys and len(keys) < 3:
            report("value, type and attribute come together, or none")
            return
        if not keys:
            return
        kind, value = data["type"], data["value"]
        if kind not in VALUE_TYPES:
            report(f"type must be one of {', '.join(VALUE_TYPES)}")
        elif kind in ("amount", "number") and not _DECIMAL.fullmatch(str(value)):
            report(f"{kind} {value!r} must be written like 1250 or 1.25")
        elif kind == "date" and iso_date(value) is None:
            report(f"date {value!r} must be an ISO date such as 2026-05-08")
        if "phone" in str(data.get("attribute")) and not PHONE.fullmatch(str(value)):
            report(f"phone {value!r} must look like 000 00 00 NN")

    def pairs(self) -> None:
        """Check ``links/pairs.toml``."""
        for row in self.world.pairs:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {
                    "id": "text",
                    "role": "text",
                    "role_terms": "list",
                    "language": "text",
                    "source": "text",
                    "card": "text",
                    "bridge": "text",
                    "asked": "text",
                    "brief": "text",
                    "question": "text",
                    "context": "text",
                },
                {},
                report,
            )
            if not _PAIR_ID.fullmatch(row.id):
                report("a pair id is l-NN")
            if data.get("language") not in LANGUAGES:
                report(f"language must be one of {', '.join(LANGUAGES)}")
            terms = data.get("role_terms")
            role = data.get("role")
            if (
                _is_str_list(terms)
                and isinstance(role, str)
                and role.lower() not in {term.lower() for term in terms}
            ):
                report("role_terms must hold the role as written")
            for name in ("source", "card"):
                if name in data:
                    if (problem := engram_ref_problem(data[name])) is not None:
                        report(f"{name}: {problem}")
                    elif self.at("world") and data[name] not in self.world.engrams:
                        report(f"{name} {data[name]!r} names no engram")
            if data.get("source") == data.get("card"):
                report("source and card are the same engram")
            for name in ("bridge", "asked"):
                if name in data and data[name] not in self.fact_ids:
                    report(f"{name} names unknown fact {data[name]!r}")
            facts = [data.get("bridge"), data.get("asked")]
            self.brief_leaks(data.get("brief"), facts, report)
        _duplicates(self.world.pairs, self.problems, "pair id")
        for row in self.world.pairs:
            if row.id in self.slots:
                self.problems.append(
                    Problem(row.source, row.id, "a pair id is also a slot id")
                )

    def outlines(self) -> None:
        """Check every ``outline/<unit>.toml``."""
        for row in self.world.outline_engrams:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {
                    "ref": "text",
                    "kind": "text",
                    "language": "text",
                    "cluster": "str",
                    "length": "text",
                    "links": "list",
                    "facts": "list",
                },
                {
                    "competes": "table",
                    "role": "text",
                    "replaces": "list",
                },
                report,
            )
            if (problem := engram_ref_problem(data.get("ref"))) is not None:
                report(problem)
            self.kind_and_language(data, report)
            if data.get("length") not in LENGTHS:
                report(f"length must be one of {', '.join(LENGTHS)}")
            self.competes(data, report)
            for target in _strings(data.get("links")):
                if (problem := engram_ref_problem(target)) is not None:
                    report(f"links: {problem}")
                elif target not in self.declared:
                    report(f"links: {target!r} is not declared in an outline")
            role = data.get("role")
            if role is not None and role not in OUTLINE_ROLES:
                report(f"role must be one of {', '.join(OUTLINE_ROLES)}")
            if (role == "replacing") != ("replaces" in data):
                report("replaces is given exactly when role is replacing")
            for target in _strings(data.get("replaces")):
                if target not in self.declared:
                    report(f"replaces {target!r}, which no outline declares")
            self.facts_known(data.get("facts"), report, "facts")
        for row in self.world.outline_files:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {
                    "ref": "text",
                    "format": "text",
                    "attached_to": "text",
                    "facts": "list",
                },
                {},
                report,
            )
            if (problem := file_ref_problem(data.get("ref"))) is not None:
                report(problem)
            elif data.get("format") != data["ref"].rpartition(".")[2]:
                report(f"format must be one of {', '.join(FILE_FORMATS)}, as the name")
            self.attached(data, report, self.declared)
            self.facts_known(data.get("facts"), report, "facts")
        _duplicates(
            self.world.outline_engrams + self.world.outline_files,
            self.problems,
            "outline ref",
        )

    def kind_and_language(self, data: dict[str, Any], report: _Report) -> None:
        """Check an engram's kind and language.

        :param data: the outline or manifest entry
        :param report: where problems go
        """
        if data.get("kind") not in KINDS:
            report(f"kind must be one of {', '.join(KINDS)}")
        if data.get("language") not in LANGUAGES:
            report(f"language must be one of {', '.join(LANGUAGES)}")

    def competes(self, data: dict[str, Any], report: _Report) -> None:
        """Check that a clustered engram names its partner, and only then.

        :param data: the outline or manifest entry
        :param report: where problems go
        """
        cluster = data.get("cluster")
        competes = data.get("competes")
        if cluster and competes is None:
            report("a clustered engram needs competes")
        if cluster == "" and competes is not None:
            report("competes needs a cluster")
        if isinstance(cluster, str) and cluster and not _SEGMENT.fullmatch(cluster):
            report("a cluster name is lower case words joined by -")
        if isinstance(competes, dict):
            _fields(competes, {"ref": "text", "attribute": "text"}, {}, report)
            partner = competes.get("ref")
            if partner == data.get("ref"):
                report("an engram cannot compete with itself")
            elif isinstance(partner, str):
                self.ref(partner, report, "competes")

    def attached(self, data: dict[str, Any], report: _Report, known: set) -> None:
        """Check that a file is attached to an engram in its own space.

        :param data: the outline or manifest entry of the file
        :param report: where problems go
        :param known: the engram refs that count as there
        """
        target = data.get("attached_to")
        ref = data.get("ref")
        if not isinstance(target, str) or not isinstance(ref, str):
            return
        if (problem := engram_ref_problem(target)) is not None:
            report(f"attached_to: {problem}")
        elif target.partition("/")[0] != ref.partition("/")[0]:
            report("attached_to must be an engram in the file's own space")
        elif target not in known:
            report(f"attached_to {target!r} names no engram")

    def engrams(self) -> None:
        """Check every engram file's path, links and update lines."""
        for engram in self.world.engrams.values():
            report = _Report(self.problems, engram.source, engram.ref)
            if (problem := engram_ref_problem(engram.ref)) is not None:
                report(problem)
            if _LABELLED_LINK.search(engram.body):
                report("a wiki link has a label; write [[path.md]] only")
            for target in engram.replaces:
                if target == engram.ref:
                    report("an engram cannot replace itself")
                elif target not in self.world.engrams:
                    report(f"replaces {target!r}, which is no engram")
                elif target.partition("/")[0] != engram.space:
                    report("an engram replaces only one in its own space")
            if engram.space == "gezin":
                written = reference_targets(engram.text)
                for target in resolve_references(written, "gezin"):
                    if target["space"] != "gezin":
                        report("a shared engram links only to shared engrams")
                if any(":" in target for target in written):
                    # Reef does not connect a link that names a space in a
                    # shared engram once its target is written later.
                    report("a shared engram writes its links without a space name")
            for number, line in enumerate(engram.text.splitlines(), 1):
                if "**Update" in line:
                    match = _UPDATE_LINE.match(line)
                    if match is None or iso_date(match[1]) is None:
                        report(
                            f"line {number}: an update line is "
                            "'**Update YYYY-MM-DD:** ...' at the start of a line"
                        )

    def files(self) -> None:
        """Check every stored file's name and encoding."""
        names = Counter(item.filename for item in self.world.files.values())
        for item in self.world.files.values():
            report = _Report(self.problems, item.source, item.ref)
            if not _FILENAME.fullmatch(item.filename):
                report(
                    "a file name is lower case words and -, ending .md, .txt or .html"
                )
            if names[item.filename] > 1:
                report("file names are unique across both spaces")
            try:
                item.data.decode("utf-8")
            except UnicodeDecodeError:
                report("a file is UTF-8")

    def manifests(self) -> None:
        """Check every ``manifest/<unit>.toml`` and that each item has one entry."""
        engrams = set(self.world.engrams)
        for row in self.world.manifest_engrams:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {
                    "ref": "text",
                    "kind": "text",
                    "language": "text",
                    "date": "date",
                    "cluster": "str",
                    "mentions": "list",
                    "facts": "tables",
                },
                {"competes": "table", "replaces": "list", "updates": "tables"},
                report,
            )
            if data.get("ref") not in engrams:
                report("names no engram file")
            self.kind_and_language(data, report)
            self.competes(data, report)
            self.roster_known(data.get("mentions"), report, "mentions")
            for target in _strings(data.get("replaces")):
                self.ref(target, report, "replaces")
            for update in _tables(data.get("updates")):
                if _fields(
                    update, {"old": "text", "new": "text", "line": "date"}, {}, report
                ):
                    for name in ("old", "new"):
                        if update[name] not in self.fact_ids:
                            report(f"updates names unknown fact {update[name]!r}")
            self.anchored(data, report)
        for row in self.world.manifest_files:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {
                    "ref": "text",
                    "attached_to": "text",
                    "description": "text",
                    "date": "date",
                    "facts": "tables",
                },
                {},
                report,
            )
            if data.get("ref") not in self.world.files:
                report("names no stored file")
            self.attached(data, report, engrams)
            self.anchored(data, report)
        entries = self.world.manifest_engrams + self.world.manifest_files
        _duplicates(entries, self.problems, "manifest entry")
        listed = {row.id for row in entries}
        for ref, item in (self.world.engrams | self.world.files).items():
            if ref not in listed:
                self.problems.append(Problem(item.source, ref, "has no manifest entry"))

    def anchored(self, data: dict[str, Any], report: _Report) -> None:
        """Check a manifest entry's facts: at least one, each with an anchor.

        :param data: the manifest entry
        :param report: where problems go
        """
        entries = data.get("facts")
        if not isinstance(entries, list):
            return
        if not entries:
            report("states no fact")
        ids = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            _fields(entry, {"id": "text", "anchor": "str"}, {}, report)
            if isinstance(entry.get("anchor"), str) and not entry["anchor"].strip():
                report(f"fact {entry.get('id')!r} has an empty anchor")
            ids.append(entry.get("id"))
        self.facts_known(ids, report, "facts")

    def brief_leaks(self, brief: object, facts: list[object], report: _Report) -> None:
        """Check that a brief quotes no anchor and names no value of its facts.

        :param brief: the brief
        :param facts: the ids of the facts it is about
        :param report: where problems go
        """
        if not isinstance(brief, str):
            return
        squashed = _squash(brief)
        for fact_id in facts:
            if not isinstance(fact_id, str):
                continue
            fact = self.world.fact(fact_id)
            value = fact.data.get("value") if fact else None
            if isinstance(value, str) and value.strip():
                pattern = rf"(?<!\w){re.escape(_squash(value))}(?!\w)"
                if re.search(pattern, squashed):
                    report(f"brief names the value of {fact_id}")
            for anchor in self.world.anchors(fact_id):
                if anchor.strip() and _squash(anchor) in squashed:
                    report(f"brief quotes an anchor of {fact_id}")

    def slot_rows(self) -> None:
        """Check every ``slots/<batch>.toml``."""
        for row in self.world.slots:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            family = data.get("family")
            single = {"brief": "text", "pool": "list", "expect": "list"}
            if family in CONVERSATIONS:
                _fields(
                    data,
                    {"id": "text", "family": "text", "turn": "tables"},
                    {"near": "list"},
                    report,
                )
                turns = data.get("turn", [])
                if isinstance(turns, list) and len(turns) != 2:
                    report("a conversation slot has two turns")
                parts = _tables(turns)
            else:
                _fields(
                    data,
                    {"id": "text", "family": "text"} | single,
                    {"near": "list"},
                    report,
                )
                parts = [data]
            if not _ITEM_ID.fullmatch(row.id):
                report("an id is lower case words joined by - or _")
            if family not in FAMILIES:
                report(f"family must be one of {', '.join(FAMILIES)}")
            elif family == "linked":
                report("linked questions use their pair, not a slot")
            elif family == "code" and not codes(str(data.get("brief", ""))):
                report("a code slot's brief names the code Elke has in front of her")
            for target in _strings(data.get("near")):
                self.ref(target, report, "near")
            for part in parts:
                if part is not data:
                    _fields(part, single, {}, report)
                pool = _strings(part.get("pool"))
                least = SMALL_POOLS.get(str(family), 3)
                if "pool" in part and len(pool) < least:
                    report(f"a {family} pool holds at least {least} facts")
                self.facts_known(pool, report, "pool")
                if "expect" in part and not _strings(part["expect"]):
                    report("expect names no item")
                for target in _strings(part.get("expect")):
                    self.ref(target, report, "expect")
                self.brief_leaks(part.get("brief"), pool, report)
        _duplicates(self.world.slots, self.problems, "slot id")

    def brief_of(self, source: str) -> tuple[str | None, str | None]:
        """Find the brief a draft's ``from`` points to.

        :param source: a slot id, ``<slot>#<turn>`` or a pair id
        :returns: the brief, and the pair's question when it is a pair
        """
        if source in self.pair_ids:
            pair = next(row for row in self.world.pairs if row.id == source)
            return pair.data.get("brief"), pair.data.get("question")
        slot_id, _, turn = source.partition("#")
        slot = self.slots.get(slot_id)
        if slot is None:
            return None, None
        if not turn:
            return (None if "turn" in slot.data else slot.data.get("brief")), None
        turns = slot.data.get("turn")
        if not turn.isdigit() or not isinstance(turns, list):
            return None, None
        index = int(turn) - 1
        if 0 <= index < len(turns) and isinstance(turns[index], dict):
            return turns[index].get("brief"), None
        return None, None

    def draft_rows(self) -> None:
        """Check every ``drafts/<unit>.toml``."""
        seen: Counter[tuple[object, object]] = Counter()
        for row in self.world.drafts:
            data = row.data
            item = f"{data.get('slot')}" + (
                f"#{data['turn']}" if "turn" in data else ""
            )
            report = _Report(self.problems, row.source, item)
            _fields(
                data,
                {
                    "slot": "text",
                    "from": "text",
                    "brief": "text",
                    "why": "text",
                    "text": "text",
                },
                {"turn": "int"},
                report,
            )
            seen[(data.get("slot"), data.get("turn"))] += 1
            slot_id = data.get("slot")
            slot = self.slots.get(slot_id) if isinstance(slot_id, str) else None
            if slot is None and slot_id not in self.pair_ids:
                report(f"slot {slot_id!r} is no slot or pair")
            elif slot is not None and (slot.data.get("family") in CONVERSATIONS) != (
                "turn" in data
            ):
                report("a draft names a turn exactly when its slot is a conversation")
            if "turn" in data and data["turn"] not in (1, 2):
                report("turn is 1 or 2")
            source = data.get("from")
            if slot_id in self.pair_ids and source != slot_id:
                report(f"a linked draft comes from its own pair, {slot_id!r}")
            if isinstance(source, str):
                brief, question = self.brief_of(source)
                if brief is None:
                    report(f"from {source!r} is no slot, turn or pair with a brief")
                elif data.get("brief") != brief:
                    report(f"brief differs from the brief of {source!r}")
                if question is not None and data.get("text") != question:
                    report(f"text differs from the question of pair {source!r}")
        for (slot_id, turn), count in seen.items():
            if count > 1:
                self.problems.append(
                    Problem("drafts", f"{slot_id}#{turn}", "two drafts for one slot")
                )

    def draft_text(self, slot: object, turn: int | None) -> str | None:
        """Find the text of the draft for a slot or a turn.

        :param slot: the slot or pair id
        :param turn: the turn number, or None for a single question
        :returns: the draft's text, or None when there is no draft
        """
        for row in self.world.drafts:
            if row.data.get("slot") == slot and row.data.get("turn") == turn:
                return row.data.get("text")
        return None

    def question_fields(
        self, data: dict[str, Any], report: _Report, required: dict[str, str]
    ) -> None:
        """Check the fields a question and a conversation turn share.

        :param data: the question or turn
        :param report: where problems go
        :param required: the fields this kind of entry must have
        """
        _fields(
            data,
            required
            | {
                "language": "text",
                "text": "text",
                "why": "text",
                "facts": "list",
                "check": "text",
                "expect": "tables",
            },
            {"near": "list"},
            report,
        )
        if data.get("language") not in LANGUAGES:
            report(f"language must be one of {', '.join(LANGUAGES)}")
        self.facts_known(data.get("facts"), report, "facts")
        for target in _strings(data.get("near")):
            self.ref(target, report, "near")
        expect = data.get("expect")
        if isinstance(expect, list):
            if not expect:
                report("expect names no item")
            for entry in expect:
                if isinstance(entry, dict) and _fields(
                    entry, {"ref": "text", "facts": "list"}, {}, report
                ):
                    self.ref(entry["ref"], report, "expect")
                    self.facts_known(entry["facts"], report, "expect facts")
            clustered = {
                row.id for row in self.world.manifest_engrams if row.data.get("cluster")
            }
            refs = {e.get("ref") for e in expect if isinstance(e, dict)}
            if refs & clustered and not data.get("near"):
                report("near is required when an expected engram is clustered")

    def question_rows(self) -> None:
        """Check every ``questions/<unit>.toml``: questions and conversations."""
        ids: list[Row] = []
        for row in self.world.questions:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            self.question_fields(
                data, report, {"id": "text", "slot": "text", "family": "text"}
            )
            self.question_slot(data, report, conversation=False)
            if data.get("text") != self.draft_text(data.get("slot"), None):
                report("text differs from its draft")
            ids.append(row)
        for row in self.world.conversations:
            report = _Report(self.problems, row.source, row.id)
            data = row.data
            _fields(
                data,
                {"id": "text", "slot": "text", "family": "text", "turn": "tables"},
                {},
                report,
            )
            self.question_slot(data, report, conversation=True)
            ids.append(row)
            turns = data.get("turn")
            if not isinstance(turns, list):
                continue
            if len(turns) != 2:
                report("a conversation has two turns")
            for number, turn in enumerate(turns, 1):
                if not isinstance(turn, dict):
                    continue
                turn_report = _Report(self.problems, row.source, f"{row.id}-{number}")
                self.question_fields(turn, turn_report, {"id": "text"})
                if turn.get("id") != f"{row.id}-{number}":
                    turn_report(f"turn {number} has id {row.id}-{number}")
                if turn.get("text") != self.draft_text(data.get("slot"), number):
                    turn_report("text differs from its draft")
                ids.append(Row(row.source, row.unit, turn))
        for row in ids:
            if not _ITEM_ID.fullmatch(row.id):
                self.problems.append(
                    Problem(
                        row.source, row.id, "an id is lower case words joined by - or _"
                    )
                )
        _duplicates(ids, self.problems, "question id")

    def question_slot(
        self, data: dict[str, Any], report: _Report, *, conversation: bool
    ) -> None:
        """Check that a question's slot exists and has its family.

        ``plain`` and ``paraphrase`` slots are one pool (ruling 9): a slot of
        either family holds a question of either.

        :param data: the question or conversation
        :param report: where problems go
        :param conversation: whether it is a conversation
        """
        family = data.get("family")
        if family not in FAMILIES:
            report(f"family must be one of {', '.join(FAMILIES)}")
            return
        if (family in CONVERSATIONS) != conversation:
            report(
                "follow_up and change_of_subject are [[conversation]], "
                "every other family [[question]]"
            )
        slot_id = data.get("slot")
        if family == "linked":
            if slot_id not in self.pair_ids:
                report(f"a linked question's slot is a pair id, not {slot_id!r}")
            return
        slot = self.slots.get(slot_id) if isinstance(slot_id, str) else None
        if slot is None:
            report(f"slot {slot_id!r} is no slot")
        elif slot.data.get("family") != family and not (
            {family, slot.data.get("family")} <= POOLED
        ):
            report(f"family differs from its slot's, {slot.data.get('family')!r}")

    def reviews(self) -> None:
        """Check every review record ``reviews/<unit>-r<round>.toml``."""
        known = world_ids(self.world)
        for row in self.world.reviews:
            report = _Report(self.problems, row.source, "")
            data = row.data
            match = _REVIEW_FILE.fullmatch(PurePosixPath(row.source).name)
            if match is None:
                report("a review record is named <unit>-r<round>.toml")
                continue
            _fields(
                data,
                {
                    "unit": "text",
                    "round": "int",
                    "writer": "text",
                    "reviewer": "text",
                    "date": "date",
                    "snapshot": "text",
                    "item": "tables",
                },
                {},
                report,
            )
            if data.get("unit") != match[1] or data.get("round") != int(match[2]):
                report("unit and round must match the file's name")
            if isinstance(data.get("snapshot"), str) and not _SHA256.fullmatch(
                data["snapshot"]
            ):
                report("snapshot is a sha256 in lower-case hex")
            items = data.get("item")
            if not isinstance(items, list):
                continue
            ids: Counter[object] = Counter()
            for entry in items:
                if isinstance(entry, dict):
                    self.review_item(row, entry, known)
                    ids[entry.get("id")] += 1
            for item_id, count in ids.items():
                if count > 1:
                    self.problems.append(
                        Problem(
                            row.source, str(item_id), "item occurs twice in a record"
                        )
                    )

    def review_item(self, row: Row, entry: dict[str, Any], known: set) -> None:
        """Check one item of a review record.

        :param row: the record
        :param entry: the item
        :param known: every id or ref an item may name
        """
        report = _Report(self.problems, row.source, str(entry.get("id", "")))
        _fields(
            entry,
            {"id": "text", "revision": "text", "verdicts": "table", "reason": "text"},
            {
                "suggestion": "text",
                "names": "tables",
                "points": "tables",
                "premises": "list",
                "alone": "text",
                "together": "text",
            },
            report,
        )
        item_id = entry.get("id")
        if (
            self.at("questions")
            and isinstance(item_id, str)
            and item_id not in known
            and not _CRITERION.fullmatch(item_id)
            and not dropped_question(self.world, item_id, row.data.get("unit"))
            and item_id not in self.dropped
        ):
            report("names no item of the world")
        revision = entry.get("revision")
        if isinstance(revision, str) and not _SHA256.fullmatch(revision):
            report("revision is a sha256 in lower-case hex")
        verdicts = entry.get("verdicts")
        if isinstance(verdicts, dict):
            if not verdicts:
                report("verdicts is empty")
            for criterion, verdict in verdicts.items():
                if not _CRITERION.fullmatch(criterion):
                    report(f"verdict key {criterion!r} is no criterion such as A11")
                if verdict not in VERDICTS:
                    report(f"verdict must be one of {', '.join(VERDICTS)}")
        for name in _tables(entry.get("names")):
            if (
                _fields(name, {"text": "text", "roster": "str"}, {}, report)
                and name["roster"]
                and name["roster"] not in self.roster_ids
                and name["roster"] not in self.renamed
            ):
                report(f"names: {name['roster']!r} is no roster id")
        for points in _tables(entry.get("points")):
            if _fields(points, dict.fromkeys(POINTS, "text"), {}, report) and any(
                points[point] not in VERDICTS for point in POINTS
            ):
                report(f"each point is one of {', '.join(VERDICTS)}")
        for name in ("alone", "together"):
            if name in entry and entry[name] not in CLARITY:
                report(f"{name} must be one of {', '.join(CLARITY)}")

    def override_rows(self) -> None:
        """Check ``reviews/overrides.toml``: the owner's rulings on reviewed points.

        Each entry names a question or conversation, one of B5's points, and
        the number of the ruling. Whether the item exists is checked from
        stage ``questions`` on, as for review records.
        """
        seen: Counter[tuple[object, object]] = Counter()
        for row in self.world.overrides:
            data = row.data
            report = _Report(self.problems, row.source, str(data.get("item", "")))
            if not _fields(
                data, {"item": "text", "point": "text", "ruling": "int"}, {}, report
            ):
                continue
            if data["point"] not in POINTS:
                report(f"point must be one of {', '.join(POINTS)}")
            if data["ruling"] < 1:
                report("ruling is the number of a ruling, 1 or more")
            items = {r.id for r in self.world.questions + self.world.conversations}
            if self.at("questions") and data["item"] not in items:
                report("names no question or conversation")
            seen[data["item"], data["point"]] += 1
        for (item, point), count in seen.items():
            if count > 1:
                self.problems.append(
                    Problem(OVERRIDES, str(item), f"point {point} is overruled twice")
                )

    def history_rows(self) -> None:
        """Check ``reviews/history.toml``: ids dropped or renamed after a review.

        A dropped id gives where that was decided, and must no longer be in
        the world. A renamed id gives its old and new id and where that was
        decided. No id is listed twice.
        """
        known = world_ids(self.world)
        seen: Counter[object] = Counter()
        for row in self.world.dropped:
            data = row.data
            report = _Report(self.problems, row.source, str(data.get("id", "")))
            if not _fields(data, {"id": "text", "where": "text"}, {}, report):
                continue
            if data["id"] in known:
                report("is listed as dropped but is still in the world")
            seen[data["id"]] += 1
        for row in self.world.renamed:
            data = row.data
            report = _Report(self.problems, row.source, str(data.get("old", "")))
            if _fields(
                data, {"old": "text", "new": "text", "where": "text"}, {}, report
            ):
                seen[data["old"]] += 1
        for item_id, count in seen.items():
            if count > 1:
                self.problems.append(Problem(HISTORY, str(item_id), "is listed twice"))


def world_ids(world: World) -> set[str]:
    """List every id or ref a review item may name.

    :param world: the world
    :returns: engram and file refs, and the ids of facts, roster entries,
        events, pairs, slots, questions and conversations
    """
    return (
        set(world.engrams)
        | set(world.files)
        | {row.id for row in world.facts}
        | {row.id for row in world.roster}
        | {row.id for row in world.events}
        | {row.id for row in world.pairs}
        | {row.id for row in world.slots}
        | {row.id for row in world.questions + world.conversations}
    )


def dropped_ids(world: World) -> set[str]:
    """List the ids ``reviews/history.toml`` gives as dropped (ruling 16).

    :param world: the world
    :returns: the ids
    """
    return {
        row.data["id"] for row in world.dropped if isinstance(row.data.get("id"), str)
    }


def renamed_ids(world: World) -> set[str]:
    """List the old ids ``reviews/history.toml`` gives as renamed (ruling 16).

    :param world: the world
    :returns: the old ids
    """
    return {
        row.data["old"] for row in world.renamed if isinstance(row.data.get("old"), str)
    }


def history_items(world: World) -> list[tuple[str, str]]:
    """List the review entries accepted because history lists them (ruling 16).

    An entry counts when its id is listed as dropped and is not in the world,
    or when a ``names`` entry uses a listed old roster id that is no roster
    id any more.

    :param world: the world
    :returns: per entry, the record it stands in and the id it names
    """
    known = world_ids(world)
    dropped, renamed = dropped_ids(world), renamed_ids(world)
    roster = {row.id for row in world.roster}
    found: list[tuple[str, str]] = []
    for row in world.reviews:
        for entry in _tables(row.data.get("item")):
            item_id = entry.get("id")
            if item_id in dropped and item_id not in known:
                found.append((row.source, item_id))
            for name in _tables(entry.get("names")):
                old = name.get("roster")
                if old in renamed and old not in roster:
                    found.append((row.source, old))
    return found


def dropped_question(world: World, item_id: str, unit: object) -> bool:
    """Tell whether an id is that of a question that was dropped (ruling 12).

    Such an id has the form ``<unit>-<number>`` of a question id, its unit
    has a drafts file with at least one draft, the record that names it is
    that unit's own record, and it stands in no questions file any more.

    A draft carries no question id, so the drafts file cannot show which
    number a dropped question had; the unit is the closest evidence there is.

    :param world: the world
    :param item_id: an id a review record names
    :param unit: the ``unit`` of the record that names it
    :returns: whether it is a dropped question's id
    """
    prefix, sep, number = item_id.rpartition("-")
    return (
        bool(sep)
        and number.isdigit()
        and prefix == unit
        and prefix in {row.unit for row in world.drafts}
        and item_id not in {r.id for r in world.questions + world.conversations}
    )


def dropped_items(world: World) -> list[tuple[str, str]]:
    """List the review items that name a dropped question (ruling 12).

    :param world: the world
    :returns: per item, the record it stands in and the question's id
    """
    return [
        (row.source, entry["id"])
        for row in world.reviews
        for entry in _tables(row.data.get("item"))
        if isinstance(entry.get("id"), str)
        and dropped_question(world, entry["id"], row.data.get("unit"))
    ]


def stage_of(where: str) -> str:
    """Give the stage that brings a world file in.

    :param where: the file, relative to the world folder
    :returns: one of :data:`STAGES`; review records and unknown files count
        from ``roster`` on, as review records are checked at every stage
    """
    first = where.split("/", 1)[0]
    if first in ("slots", "drafts", "questions"):
        return "questions"
    if first in ("engrams", "files", "manifest"):
        return "world"
    if first in ("facts", "outline", "links"):
        return "facts"
    return "roster"


def check_schema(world: World, stage: str | None = None) -> list[Problem]:
    """Check that every file of a world has the right form.

    The stage decides which formats are checked, and how a ref is checked:
    at ``roster`` its form only; at ``facts`` it must be declared in an
    outline or ``links/pairs.toml``; from ``world`` on it must name an
    existing engram or file. Review records are checked at every stage.

    :param world: the world, from :func:`load_world`
    :param stage: one of :data:`STAGES`, or None for everything
    :returns: every problem, reading problems first; empty when all is well
    :raises ValueError: for an unknown stage
    """
    return _Checker(world, stage).run()


# --- the export files -------------------------------------------------------------


def check_export(data: object) -> list[str]:
    """Check the form of ``export.json``, as ``world.py export`` writes it.

    :param data: the parsed file
    :returns: what is wrong; empty when all is well
    """
    problems: list[str] = []
    if not isinstance(data, dict):
        return ["the export is a JSON object"]
    report = problems.append
    for key in data.keys() - {"format", "schema_version", "digest", "spaces"}:
        report(f"unknown key {key!r}")
    if data.get("format") != EXPORT_FORMAT:
        report(f"format must be {EXPORT_FORMAT!r}")
    if data.get("schema_version") != EXPORT_VERSION:
        report(f"schema_version must be {EXPORT_VERSION}")
    if not isinstance(data.get("digest"), str) or not _SHA256.fullmatch(data["digest"]):
        report("digest is a sha256 in lower-case hex")
    spaces = data.get("spaces")
    if not isinstance(spaces, list) or not all(isinstance(s, dict) for s in spaces):
        report("spaces is a list of objects")
        return problems
    aliases = [space.get("alias") for space in spaces]
    if sorted(map(str, aliases)) != sorted(SPACES):
        report(f"spaces are {', '.join(SPACES)}, each once")
    filenames: Counter[str] = Counter()
    for space in spaces:
        alias = str(space.get("alias"))
        for key in space.keys() - {"alias", "engrams", "files"}:
            report(f"{alias}: unknown key {key!r}")
        engrams = space.get("engrams")
        files = space.get("files")
        if not isinstance(engrams, list) or not isinstance(files, list):
            report(f"{alias}: engrams and files are lists")
            continue
        paths = {e.get("path") for e in engrams if isinstance(e, dict)}
        for engram in engrams:
            _export_engram(alias, engram, paths, report)
        for item in files:
            _export_file(alias, item, paths, report)
            if isinstance(item, dict) and isinstance(item.get("filename"), str):
                filenames[item["filename"]] += 1
    for filename, count in filenames.items():
        if count > 1:
            report(f"file {filename!r} occurs more than once")
    return problems


def _export_engram(alias: str, engram: object, paths: set, report) -> None:
    """Check one engram of the export.

    :param alias: its space
    :param engram: the engram object
    :param paths: every engram path in that space
    :param report: where a problem goes
    """
    if not isinstance(engram, dict):
        report(f"{alias}: an engram is an object")
        return
    path = engram.get("path")
    where = f"{alias}/{path}"
    wanted = {"path", "title", "tags", "date", "body", "relations"}
    for key in wanted ^ engram.keys():
        report(f"{where}: {'unknown' if key in engram else 'missing'} key {key!r}")
    if engram_ref_problem(where) is not None:
        report(f"{where}: {engram_ref_problem(where)}")
    for key in ("title", "body"):
        if not isinstance(engram.get(key), str):
            report(f"{where}: {key} is a string")
    if not _is_str_list(engram.get("tags")):
        report(f"{where}: tags is a list of strings")
    if iso_date(engram.get("date")) is None:
        report(f"{where}: date is an ISO date")
    relations = engram.get("relations")
    if not isinstance(relations, dict) or relations.keys() - {"replaces"}:
        report(f"{where}: relations holds only replaces")
        return
    targets = relations.get("replaces", [])
    if not _is_str_list(targets):
        report(f"{where}: replaces is a list of strings")
        return
    for target in resolve_references(targets, alias):
        if target["space"] != alias or target["path"] not in paths:
            report(f"{where}: replaces {target['path']!r}, which is not in {alias}")


def _export_file(alias: str, item: object, paths: set, report) -> None:
    """Check one file of the export.

    :param alias: its space
    :param item: the file object
    :param paths: every engram path in that space
    :param report: where a problem goes
    """
    if not isinstance(item, dict):
        report(f"{alias}: a file is an object")
        return
    where = f"{alias}/file/{item.get('filename')}"
    wanted = {"filename", "description", "date", "text", "attached_to"}
    for key in wanted ^ item.keys():
        report(f"{where}: {'unknown' if key in item else 'missing'} key {key!r}")
    if file_ref_problem(where) is not None:
        report(f"{where}: {file_ref_problem(where)}")
    for key in ("description", "text"):
        if not isinstance(item.get(key), str):
            report(f"{where}: {key} is a string")
    if iso_date(item.get("date")) is None:
        report(f"{where}: date is an ISO date")
    if item.get("attached_to") not in paths:
        report(f"{where}: attached_to names no engram path in {alias}")


def expected_ref_problem(ref: str) -> str | None:
    """Check one expected ref of an exported question.

    An engram is ``<space>/<path>``; a file is
    ``<space>/file/world-<digest 12>/<filename>``.

    :param ref: the ref
    :returns: what is wrong, or None
    """
    space, _, rest = ref.partition("/")
    if rest.startswith("file/"):
        if space not in SPACES or not _FILE_KEY.fullmatch(rest[5:]):
            return f"{ref!r} is not <space>/file/world-<12 hex>/<name>"
        return None
    return engram_ref_problem(ref)


def check_questions_export(data: object) -> list[str]:
    """Check the form of ``questions.json``, as ``measure_recall.py`` reads it.

    One entry per turn: ``id``, ``text``, ``expected`` refs, ``kind`` (the
    family) and, on file questions only, ``answer``. A file ref is
    ``<space>/file/world-<digest 12>/<filename>``.

    :param data: the parsed file
    :returns: what is wrong; empty when all is well
    """
    if not isinstance(data, list):
        return ["the questions are a JSON list"]
    problems: list[str] = []
    report = problems.append
    ids: Counter[object] = Counter()
    for entry in data:
        if not isinstance(entry, dict):
            report("a question is an object")
            continue
        where = str(entry.get("id"))
        ids[entry.get("id")] += 1
        for key in entry.keys() - {"id", "text", "expected", "kind", "answer"}:
            report(f"{where}: unknown key {key!r}")
        if not _is_text(entry.get("id")) or not _is_text(entry.get("text")):
            report(f"{where}: id and text are strings")
        if entry.get("kind") not in FAMILIES:
            report(f"{where}: kind is a family")
        expected = entry.get("expected")
        if not _is_str_list(expected) or not expected:
            report(f"{where}: expected is a list of refs")
            continue
        for ref in expected:
            if (problem := expected_ref_problem(ref)) is not None:
                report(f"{where}: {problem}")
        files = any(ref.partition("/")[2].startswith("file/") for ref in expected)
        if files != ("answer" in entry):
            report(f"{where}: answer is there exactly when a file is expected")
        if "answer" in entry and not _is_text(entry["answer"]):
            report(f"{where}: answer is a string")
    for question_id, count in ids.items():
        if count > 1:
            report(f"{question_id}: id occurs more than once")
    return problems


def _recall_question_problems(entry: object, where: str) -> list[str]:
    """Check one question of ``recall_sets.json``.

    :param entry: the question
    :param where: where it stands, for the messages
    :returns: what is wrong
    """
    if not isinstance(entry, dict):
        return [f"{where}: a question is an object"]
    where = f"{where} {entry.get('id')}"
    problems = [
        f"{where}: unknown key {key!r}"
        for key in sorted(entry.keys() - {"id", "text", "expected", "answer", "set"})
    ]
    if not _is_text(entry.get("id")) or not _is_text(entry.get("text")):
        problems.append(f"{where}: id and text are strings")
    if entry.get("set") not in FAMILIES:
        problems.append(f"{where}: set is a family")
    if "answer" in entry and not _is_text(entry["answer"]):
        problems.append(f"{where}: answer is a string")
    expected = entry.get("expected")
    if not _is_str_list(expected) or not expected:
        return [*problems, f"{where}: expected is a list of refs"]
    for ref in expected:
        if (problem := expected_ref_problem(ref)) is not None:
            problems.append(f"{where}: {problem}")
    return problems


def check_recall_sets(data: object) -> list[str]:
    """Check the form of ``recall_sets.json``, as the measuring script reads it.

    An item is a single question, ``{"id", "text", "expected", "answer",
    "set"}`` with ``answer`` optional, or a conversation, ``{"session":
    [question, ...]}`` with at least two questions. ``set`` is a family. An
    id occurs once in the whole file.

    :param data: the parsed file
    :returns: what is wrong; empty when all is well
    """
    if not isinstance(data, list):
        return ["the sets are a JSON list"]
    problems: list[str] = []
    ids: Counter[object] = Counter()
    for number, item in enumerate(data, 1):
        where = f"item {number}"
        if isinstance(item, dict) and "session" in item:
            session = item["session"]
            if item.keys() != {"session"}:
                problems.append(f"{where}: a session has only the key 'session'")
            if not isinstance(session, list) or len(session) < 2:
                problems.append(f"{where}: a session is a list of two or more")
                continue
            entries = session
        else:
            entries = [item]
        for entry in entries:
            problems += _recall_question_problems(entry, where)
            if isinstance(entry, dict):
                ids[entry.get("id")] += 1
    for question_id, count in ids.items():
        if count > 1:
            problems.append(f"{question_id}: id occurs more than once")
    return problems
