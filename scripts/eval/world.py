"""Check the eval world against its acceptance criteria, count it and search it.

Run from the repository root::

    uv run python scripts/eval/world.py validate [--stage STAGE] [--complete] [--items]
    uv run python scripts/eval/world.py stats [--usage] [--words UNIT ...]
        [--snapshot] [--diff OLD NEW] [--watch]
    uv run python scripts/eval/world.py find WORDS
    uv run python scripts/eval/world.py export [--out DIR]

``export`` writes ``export.json``, which ``scripts/eval/seed.py --private``
loads, ``questions.json``, which ``scripts/measure_recall.py`` reads, and
``recall_sets.json``, the questions as sets and sessions for the measuring
script of RUG-25. By default it writes them in ``eval/world/build/``, which
git ignores.

``validate`` prints one line per criterion, ``<id> <holds|fails|stale>
<measure>``, and exits with 0 only when every line holds. ``stale`` means a
record was made before something it rests on changed; it does not hold. The rules are
section 6 of ``eval/world/plan/PLAN.md``; the criteria are
``eval/world/ACCEPTANCE.md``. The form of each file is checked first, by
``world_schema``; that is the ``schema`` line.

Nothing here touches a database or the network.
"""

import argparse
import hashlib
import json
import math
import re
import statistics
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import cached_property
from pathlib import Path
from typing import Any

import world_schema
from world_schema import (
    FAMILIES,
    FROZEN,
    PHONE,
    POINTS,
    REVIEWER,
    STAGES,
    VERDICTS,
    WRITER,
    World,
    check_schema,
    load_world,
)

from reef.codes import codes
from reef.indexfields import reference_targets, resolve_references
from reef.reading.formats import text_parts
from reef.reading.kinds import likely_kind

REPO = Path(__file__).resolve().parents[2]
"""The repository's root folder."""

WORLD = REPO / "eval" / "world"
"""The world folder."""

PAGE_CHARS = 20_000
"""Reef's default page size, ``REEF_FILE_TEXT_PAGE_CHARS``."""

B6_RECORD = Path("build") / "b6.json"
"""Where the B6 record lives, inside the world folder."""

B6_CALL = (
    "search_engrams(principal, text, limit=5, semantic=False, rerank=False, files=True)"
)
"""The one search call B6 uses."""

B6_SETTINGS: dict[str, object] = {
    "REEF_FILE_TEXT": True,
    "REEF_SEARCH_FILES_IN_FIVE": 3,
    "REEF_FILE_TEXT_PAGE_CHARS": 20_000,
    "REEF_EMBEDDING_URL": "",
}
"""The pinned settings of B6, as read back from Reef at run time.

``REEF_SEARCH_MAX_RESULTS`` is pinned too, but only to 5 or more."""

B6_LIMIT = 5
"""The effective limit of the B6 search: an answer is found in the first five."""

INPUTS = ("eval/world", "src/reef", "scripts/eval", "tests/test_eval_world.py")
"""What the B6 record's inputs digest, besides ``pyproject.toml``."""

FREQUENCY_WORDS = frozenset(
    {"vandaag", "gisteren", "morgen", "today", "yesterday", "tomorrow"}
)
"""B4: words that make an answer depend on the real date."""

_STOP_TEXT = """
    aan al alle alles als altijd andere ben bij bijvoorbeeld daar daarna dan dat
    de deze die dit doch doen door dus een eens eigen en enkel er ga gaan gaat
    geen gewoon had heb hebben heeft hem het hier hij hoe hoeveel hun iemand
    iets ik in is ja je jij jou jouw juist kan kon kunnen laat later lang maar
    me meer men met mij mijn moet moeten na naar niet niets nog nu of om omdat
    ons onze ook op over owv per reeds rond tegen terug toch toen tot u uit uw
    van veel voor vooral waar waarom wanneer want waren was wat we weer wel
    welk welke werd wie wij wil willen word worden wordt zal ze zei zelf zich
    zij zijn zo zoals zonder zou zouden
    about above after again against all also am an and any are as at be been
    before being below between both but by can could did do does doing done
    down during each few for from further get got had has have having he her
    here hers him his how i if in into is it its itself just let me more most
    my no nor not now of off on once only or other our ours out over own same
    she should so some such than that the their theirs them then there these
    they this those through to too under until up very was we were what when
    where which while who whom why will with would you your yours again ago
    still yet
"""
STOP_WORDS = frozenset(_STOP_TEXT.split())
"""Words too common to tell texts apart. Frozen at G0: never change it after."""

_DUTCH, _, _ENGLISH = _STOP_TEXT.partition("about above")
_ENGLISH = "about above" + _ENGLISH
DUTCH_WORDS = frozenset(_DUTCH.split()) - frozenset(_ENGLISH.split())
"""Stop words that are Dutch only: A7 tells a note's language by them."""

ENGLISH_WORDS = frozenset(_ENGLISH.split()) - frozenset(_DUTCH.split())
"""Stop words that are English only: A7 tells a note's language by them."""

MONTHS = (
    "jan|feb|mrt|maart|apr|april|mei|jun|juni|jul|juli|aug|sep|sept|okt|oktober"
    "|nov|dec|januari|februari|augustus|september|november|december"
    "|mar|march|may|june|july|oct|october|january|february|august"
)
"""Month names and short forms, Dutch and English, for dated log entries."""

DATED_ENTRY = re.compile(
    r"^[ \t]*(?:[-*+]|#{1,6}|\d+[.)])?[ \t]*(?:\*\*)?"
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?"
    rf"|\d{{1,2}}\.? (?:{MONTHS})\b)",
    re.IGNORECASE | re.MULTILINE,
)
"""A line that starts with a date: a dated entry of a log (A7)."""

LOG_ENTRIES = 2
"""The dated entries a log needs to count as one (A7)."""

MINIMA = {
    "plain": 40,
    "paraphrase": 20,
    "cross_language": 20,
    "identifier": 15,
    "updated": 20,
    "replaced": 12,
    "follow_up": 25,
    "change_of_subject": 12,
    "linked": 8,
    "file": 15,
    "two_engrams": 12,
    "code": 15,
}
"""B3: the smallest size of each family (``paraphrase`` and ``linked`` as
rulings 9 and 10 in ``reviews/RULINGS.md`` set them, ``code`` as ruling 21)."""

LEDGER_TURNS = 307
"""The planned number of turns, which the ledger's targets are scaled from."""

LEDGER_DISTINCT = 125
"""Distinct expected engrams the ledger needs at the planned turns."""

LEDGER_CLUSTERED = 123
"""Turns expecting a clustered engram the ledger needs at the planned turns."""

SITTING_WORDS = 60_000
"""The most words of material in one review sitting."""

KINDS_ORDER = world_schema.KINDS
"""Kinds of engram, in the order of A7."""


@dataclass(frozen=True)
class Bar:
    """The numbers each criterion needs. The defaults are ``ACCEPTANCE.md``.

    Tests pass a lower bar to check a tiny world against the same rules.
    """

    engrams: int = 240
    shared: int = 40
    files: int = 12
    span_months: int = 14
    kinds: int = 6
    per_kind: int = 15
    language_share: float = 0.25
    median_words: tuple[int, int] = (120, 350)
    long_words: int = 600
    long_share: float = 0.10
    short_words: int = 80
    short_share: float = 0.10
    average_links: float = 1.5
    linkless: int = 15
    planned_links: int = 425
    cluster_size: int = 3
    clustered_share: float = 0.60
    replaced: int = 12
    updated: int = 20
    good_share: float = 0.95
    minima: tuple[tuple[str, int], ...] = tuple(MINIMA.items())
    cap: int = 4
    expected_share: float = 0.5
    clustered_turn_share: float = 0.40
    plain_found: float = 0.70
    all_found: tuple[float, float] = (0.35, 0.80)


BAR = Bar()
"""The bar of ``ACCEPTANCE.md``."""


@dataclass
class Line:
    """One line of ``validate``: a criterion, whether it holds, and what was measured.

    :param id: the criterion, such as ``A9``, or ``schema``
    :param status: ``holds``, ``fails`` or ``stale``
    :param measure: what was measured and what is needed
    :param items: the items that fail, one line each
    :param set_aside: reviewed points the owner's rulings count as good
    """

    id: str
    status: str
    measure: str
    items: list[str] = field(default_factory=list)
    set_aside: int = 0

    def __str__(self) -> str:
        """Write the line as ``validate`` prints it.

        :returns: ``<id> <status> <measure>``
        """
        return f"{self.id} {self.status} {self.measure}"


@dataclass(frozen=True)
class Turn:
    """One question as B1, B3, B4 and B6 see it: a single question or a turn.

    :param id: the question's or turn's id
    :param entry: the id of the question or conversation it belongs to
    :param family: the family
    :param number: 1 or 2 in a conversation, else None
    :param data: the question's or turn's fields
    :param source: the file it is in
    """

    id: str
    entry: str
    family: str
    number: int | None
    data: dict[str, Any]
    source: str

    @property
    def text(self) -> str:
        """Give the question's text.

        :returns: the text, or ``""``
        """
        value = self.data.get("text")
        return value if isinstance(value, str) else ""

    @property
    def expect(self) -> list[dict[str, Any]]:
        """Give the expected items, each with ``ref`` and ``facts``.

        :returns: the well-formed ones
        """
        return [
            e
            for e in self.data.get("expect", [])
            if isinstance(e, dict) and isinstance(e.get("ref"), str)
        ]

    @property
    def refs(self) -> list[str]:
        """Give the refs of the expected items.

        :returns: the refs, in order
        """
        return [e["ref"] for e in self.expect]

    @property
    def facts(self) -> list[str]:
        """Give the facts the question asks about.

        :returns: the fact ids
        """
        return _strs(self.data.get("facts"))


# --- small helpers ---------------------------------------------------------------


def _strs(value: object) -> list[str]:
    """Return the strings of a list, or nothing when it is not a list.

    :param value: any value
    :returns: the strings in it
    """
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def squash(text: str) -> str:
    """Make each run of white space one space, keeping case.

    :param text: any text
    :returns: the text as anchors and check phrases are matched
    """
    return " ".join(text.split())


def stands_in(phrase: str, text: str) -> bool:
    """Tell whether a phrase stands literally in a text.

    White-space runs count as one space; case counts.

    :param phrase: an anchor or check phrase
    :param text: the text
    :returns: whether it is there
    """
    phrase = squash(phrase)
    return bool(phrase) and phrase in squash(text)


def tokens(text: str) -> list[str]:
    """Split a text into lower-case tokens on every non-letter, non-digit.

    :param text: any text
    :returns: the tokens, in order
    """
    return re.findall(r"[^\W_]+", text.lower())


def distinctive(text: str) -> set[str]:
    """Give a text's distinctive tokens: three or more characters, no stop word.

    :param text: any text
    :returns: the tokens
    """
    return {t for t in tokens(text) if len(t) >= 3 and t not in STOP_WORDS}


def _wording(text: str) -> set[str]:
    """Give the distinctive words of a text that hold a letter.

    :param text: an anchor
    :returns: its words, without numbers
    """
    return {t for t in distinctive(text) if re.search(r"[^\W\d_]", t)}


def tokens_match(a: str, b: str) -> bool:
    """Tell whether two tokens match.

    They match when equal, or when one starts with the other and the shorter
    has four or more letters.

    :param a: a token
    :param b: another token
    :returns: whether they match
    """
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return len(short) >= 4 and long.startswith(short)


def shared_tokens(left: Iterable[str], right: Iterable[str]) -> set[str]:
    """Give the tokens of the left side that match a token on the right.

    :param left: tokens
    :param right: other tokens
    :returns: the left tokens that match
    """
    right = set(right)
    return {a for a in set(left) if any(tokens_match(a, b) for b in right)}


def _phrase_pattern(phrase: str, *, ignore_case: bool = False) -> re.Pattern[str]:
    """Build a pattern that finds a phrase as whole words.

    :param phrase: the phrase; white space in it matches any white space
    :param ignore_case: whether case may differ
    :returns: the pattern
    """
    body = r"\s+".join(re.escape(part) for part in phrase.split())
    flags = re.IGNORECASE if ignore_case else 0
    return re.compile(rf"(?<![^\W_]){body}(?![^\W_])", flags)


def _has_phrase(phrase: str, text: str, *, ignore_case: bool = False) -> bool:
    """Tell whether a phrase stands in a text as whole words.

    :param phrase: the phrase
    :param text: the text
    :param ignore_case: whether case may differ
    :returns: whether it is there
    """
    return bool(phrase.split()) and bool(
        _phrase_pattern(phrase, ignore_case=ignore_case).search(text)
    )


def _json_default(value: object) -> str:
    """Write a TOML date as JSON.

    :param value: a value JSON cannot write
    :returns: its ISO form
    :raises TypeError: for anything else
    """
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"cannot write {type(value).__name__}")


def canonical(value: object) -> str:
    """Write a value as canonical JSON, so equal values hash the same.

    :param value: TOML data
    :returns: the JSON text
    """
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=_json_default)


def sha256(data: str | bytes) -> str:
    """Hash text or bytes.

    :param data: the text (as UTF-8) or bytes
    :returns: the sha256 in lower-case hex
    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def tree_digest(path: Path, skip: Iterable[str] = ()) -> str:
    """Hash a file, or every file under a folder, leaving generated files out.

    :param path: the file or folder
    :param skip: names of folders right under ``path`` to leave out
    :returns: the sha256; that of nothing when the path is missing
    """
    if path.is_file():
        return sha256(path.read_bytes())
    digest = hashlib.sha256()
    if path.is_dir():
        skipped = set(skip)
        for item in sorted(path.rglob("*")):
            relative = item.relative_to(path)
            if (
                not item.is_file()
                or relative.parts[0] in skipped
                or "__pycache__" in relative.parts
                or item.suffix == ".pyc"
                or item.name == ".DS_Store"
            ):
                continue
            digest.update(relative.as_posix().encode() + b"\0")
            digest.update(sha256(item.read_bytes()).encode() + b"\n")
    return digest.hexdigest()


def input_digests(world_root: Path, repo: Path) -> dict[str, str]:
    """Hash what the B6 record rests on.

    :param world_root: the world folder; ``reviews/`` and ``build/`` are left out
    :param repo: the repository root
    :returns: per input, its sha256
    """
    digests = {"eval/world": tree_digest(world_root, ("reviews", "build"))}
    for name in INPUTS[1:]:
        digests[name] = tree_digest(repo / name)
    digests["pyproject.toml"] = tree_digest(repo / "pyproject.toml")
    return digests


def months_between(start: date, end: date) -> int:
    """Count whole calendar months from one day to a later one.

    :param start: the first day
    :param end: the last day
    :returns: the whole months between them
    """
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - 1 if end.day < start.day else months


def is_day(value: object) -> bool:
    """Tell whether a value is a day: a TOML date without a time.

    :param value: any value
    :returns: whether it is one
    """
    return isinstance(value, date) and not isinstance(value, datetime)


def fact_start(data: dict[str, Any]) -> date | None:
    """Give when a fact starts: its date, or its period's start.

    :param data: the fact
    :returns: the start, or None
    """
    if is_day(data.get("date")):
        return data["date"]
    period = data.get("period")
    if isinstance(period, list) and period and is_day(period[0]):
        return period[0]
    return None


def same_value(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Tell whether two facts have the same value, compared by their type.

    Amounts and numbers as decimals, dates as ISO dates, codes and names
    case-folded without spaces or hyphens, texts case-folded with white space
    collapsed.

    :param a: a fact
    :param b: another fact
    :returns: whether the values are the same
    """
    kind = a.get("type")
    if kind != b.get("type"):
        return False
    left, right = str(a.get("value", "")), str(b.get("value", ""))
    if kind in ("amount", "number"):
        try:
            return Decimal(left) == Decimal(right)
        except InvalidOperation:
            return left == right
    if kind in ("code", "name"):
        return (
            re.sub(r"[\s-]", "", left).casefold()
            == re.sub(r"[\s-]", "", right).casefold()
        )
    if kind == "text":
        return squash(left).casefold() == squash(right).casefold()
    return left == right


def page_texts(data: bytes, filename: str) -> list[str]:
    """Read a file's pages as Reef's worker does.

    :param data: the file's bytes
    :param filename: its name
    :returns: the pages; none when Reef does not read it
    """
    try:
        return text_parts(data, likely_kind(data, filename), PAGE_CHARS)
    except ValueError:
        return []


_DATE_IN_TEXT = re.compile(
    r"(?<!\d)(?<!\d[./-])"
    r"(?:\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
    r"|(?:0?[1-9]|[12]\d|3[01])([/.-])(?:0?[1-9]|1[0-2])\1\d{4})"
    r"(?![\d]|[./-]\d)"
)
"""A date in a text: ``YYYY-MM-DD``, or ``D/M/YYYY`` with ``/``, ``.`` or ``-``.

A date joined to other digits by ``.``, ``/`` or ``-`` is part of a longer
number and no date. A space before it does not join it: ``Slot 2
2026-05-20`` holds a date."""
_NUMBER_RUN = re.compile(r"(?<![\d+(])\+?\(?\d+\)?(?:[ ./-]?\(?\d+\)?)*")
"""A run of digit groups joined by one space, dot, slash or hyphen, or led by
``+``. A group may stand in brackets, as in ``0471 (23) 45 67``."""
_EMAIL = re.compile(r"[^\s<>()\[\]\"'`,;]+@[^\s<>()\[\]\"'`,;@]+")
"""An ``@`` string: commas and semicolons end it, so a list splits."""
_ENTITY_OR_TAG = re.compile(r"&#?\w+;|</?[A-Za-z][^<>\n]*>")
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_WIKI_LINK = re.compile(r"\[\[[^\[\]\n]*\]\]")
_UPDATE_AT = re.compile(r"\*\*Update (\d{4}-\d{2}-\d{2}):\*\*")
_LINE_START = re.compile(r"[ \t]*(?:(?:[-*+>#|]+|\d+[.)])[ \t]*|\*\*|[\"'(\[])*")


def shows_value(anchor: str, data: dict[str, Any]) -> bool:
    """Tell whether an anchor shows a fact's value, as far as text can tell.

    An amount or number shows when its digits form a run in the anchor's
    digits, so ``16900`` shows in ``16.900 euro``. Any other value shows when
    it stands in the anchor, case-folded without spaces or hyphens.

    :param anchor: the anchor as written
    :param data: the fact
    :returns: whether the anchor shows the value
    """
    value = str(data.get("value", ""))
    if data.get("type") in ("amount", "number"):
        wanted = digits(value.rstrip("0").rstrip(".") if "." in value else value)
        return bool(wanted) and wanted in digits(anchor)
    key = re.sub(r"[\s-]", "", value).casefold()
    return bool(key) and key in re.sub(r"[\s-]", "", anchor).casefold()


_SENTENCE_START = re.compile(r"[.!?:][\"')\]*]*\s+[\"'(\[*]*$")


def name_key(text: str) -> str:
    """Write a name the way names are compared.

    Each word keeps its first letter as written; the rest is lower case, and
    white space is squashed.

    :param text: a name as written
    :returns: the key
    """
    return " ".join(part[0] + part[1:].lower() for part in text.split())


def digits(text: str) -> str:
    """Keep only the digits of a text.

    :param text: any text
    :returns: its digits, in order
    """
    return "".join(c for c in text if c.isdigit())


def blank(pattern: re.Pattern[str], text: str) -> str:
    """Replace each match of a pattern by spaces, so offsets stay.

    :param pattern: what to blank
    :param text: the text
    :returns: the text with the matches blanked
    """
    return pattern.sub(lambda m: " " * len(m[0]), text)


def prose_lines(text: str) -> list[tuple[int, str]]:
    """Give the lines of a Markdown text that are not inside a code fence.

    :param text: the text
    :returns: per line outside a fence, its index and its text
    """
    found, fence = [], None
    for index, line in enumerate(text.splitlines()):
        match = _FENCE.match(line)
        if match:
            fence = None if fence == match[1] else fence or match[1]
            continue
        if fence is None:
            found.append((index, line))
    return found


def count_words(text: str) -> int:
    """Count the words of a text, as A7 measures length.

    A word is a run of characters between white space that holds a letter
    or a digit, once HTML entities such as ``&nbsp;`` and tags are taken out.
    Markdown marks such as ``-`` or ``#`` hold neither, so they are no words.
    A wiki link is one word.

    :param text: the text
    :returns: the words
    """
    text = _ENTITY_OR_TAG.sub(" ", text)
    return sum(1 for word in text.split() if re.search(r"[^\W_]", word))


def language_of(text: str) -> str | None:
    """Tell a text's language by its Dutch-only and English-only stop words.

    :param text: the text
    :returns: ``nl`` or ``en`` when one has more of them, else None
    """
    found = tokens(text)
    dutch = sum(1 for t in found if t in DUTCH_WORDS)
    english = sum(1 for t in found if t in ENGLISH_WORDS)
    if dutch == english:
        return None
    return "nl" if dutch > english else "en"


def phone_candidates(text: str) -> list[tuple[int, int, str]]:
    """Find every run of digits that could be a phone number.

    Dates are taken out first. A candidate is a run of digit groups joined
    by one space, dot, slash or hyphen, or led by ``+``, with eight or more
    digits.

    :param text: the text
    :returns: per candidate its start, end and text
    """
    masked = _DATE_IN_TEXT.sub(lambda m: "#" * len(m[0]), text)
    found = []
    for match in _NUMBER_RUN.finditer(masked):
        start, end = match.start(), match.end()
        run = match[0]
        # Brackets around the whole run, or one left open, belong to the
        # sentence, not to the number.
        while run.startswith("(") and run.count("(") > run.count(")"):
            run, start = run[1:], start + 1
        while run.endswith(")") and run.count(")") > run.count("("):
            run, end = run[:-1], end - 1
        if run.startswith("(") and run.endswith(")") and run.count("(") == 1:
            run, start, end = run[1:-1], start + 1, end - 1
        if len(digits(run)) >= 8:
            found.append((start, end, run))
    return found


# --- the checks ------------------------------------------------------------------


class Checks:
    """Every machine check of ``ACCEPTANCE.md`` on one world.

    Each method named after a criterion returns its :class:`Line`.

    :param world: the world, from ``world_schema.load_world``
    :param bar: the numbers each criterion needs
    :param repo: the repository root, for the B6 record's inputs
    """

    def __init__(self, world: World, bar: Bar = BAR, repo: Path | None = None) -> None:
        """Index the world for the checks.

        :param world: the world
        :param bar: the numbers each criterion needs
        :param repo: the repository root; by default two folders above the world
        """
        self.world = world
        self.bar = bar
        self.repo = repo if repo is not None else world.root.parent.parent
        self.facts: dict[str, dict[str, Any]] = {}
        for row in world.facts:
            self.facts.setdefault(row.id, row.data)
        self.entries: dict[str, dict[str, Any]] = {}
        for row in world.manifest_engrams + world.manifest_files:
            self.entries.setdefault(row.id, row.data)
        self.pairs = {row.id: row.data for row in world.pairs}
        self.roster = {row.id: row.data for row in world.roster}

    # --- lookups -----------------------------------------------------------------

    def assignments(self, ref: str) -> list[tuple[str, str]]:
        """List every fact an item's manifest entry assigns, as written.

        A fact listed twice gives two pairs, so each anchor can be checked.

        :param ref: an engram or file ref
        :returns: per listed fact, its id and anchor, in file order
        """
        entry = self.entries.get(ref, {})
        facts = entry.get("facts")
        return [
            (e["id"], e["anchor"])
            for e in (facts if isinstance(facts, list) else [])
            if isinstance(e, dict)
            and isinstance(e.get("id"), str)
            and isinstance(e.get("anchor"), str)
        ]

    def stated(self, ref: str) -> dict[str, str]:
        """Give the facts an item's manifest entry states, with their anchors.

        :param ref: an engram or file ref
        :returns: per fact id, its anchor
        """
        return dict(self.assignments(ref))

    @cached_property
    def pages(self) -> dict[str, list[str]]:
        """Read every stored file's pages.

        :returns: per file ref, its pages
        """
        return {
            ref: page_texts(item.data, item.filename)
            for ref, item in self.world.files.items()
        }

    def texts(self, ref: str) -> list[str]:
        """Give the texts an anchor may stand in: title and body, or the pages.

        :param ref: an engram or file ref
        :returns: the texts; none for an unknown ref
        """
        if (engram := self.world.engrams.get(ref)) is not None:
            return [engram.title, engram.text]
        return self.pages.get(ref, [])

    def holds_phrase(self, ref: str, phrase: str) -> bool:
        """Tell whether a phrase stands in one of an item's texts.

        :param ref: an engram or file ref
        :param phrase: the anchor or check phrase
        :returns: whether it does
        """
        return any(stands_in(phrase, text) for text in self.texts(ref))

    @cached_property
    def links(self) -> dict[str, list[str]]:
        """Resolve each engram's wiki links in its own space, as Reef stores them.

        A link to the engram itself is left out: Reef makes no edge for it.

        :returns: per engram ref, the distinct refs its body links to
        """
        found = {}
        for ref, engram in self.world.engrams.items():
            targets = resolve_references(reference_targets(engram.text), engram.space)
            found[ref] = [
                target
                for target in dict.fromkeys(
                    f"{t['space']}/{t['path']}" for t in targets
                )
                if target != ref
            ]
        return found

    @cached_property
    def unresolved(self) -> dict[str, list[str]]:
        """Find wiki links that name no path, such as ``[[gezin:]]``.

        :returns: per engram ref, the targets as written that resolve to nothing
        """
        found = {}
        for ref, engram in self.world.engrams.items():
            bad = [
                target
                for target in reference_targets(engram.text)
                if not resolve_references([target], engram.space)
            ]
            if bad:
                found[ref] = bad
        return found

    @cached_property
    def turns(self) -> list[Turn]:
        """List every question and every turn of a conversation.

        :returns: the turns, in file order
        """
        found = []
        for row in self.world.questions:
            found.append(
                Turn(
                    row.id,
                    row.id,
                    str(row.data.get("family")),
                    None,
                    row.data,
                    row.source,
                )
            )
        for row in self.world.conversations:
            for number, turn in enumerate(row.data.get("turn", []), 1):
                if isinstance(turn, dict):
                    found.append(
                        Turn(
                            str(turn.get("id", f"{row.id}-{number}")),
                            row.id,
                            str(row.data.get("family")),
                            number,
                            turn,
                            row.source,
                        )
                    )
        return found

    def words(self, ref: str) -> int:
        """Count the words of an engram's body, without front matter and block.

        :param ref: the engram's ref
        :returns: the words
        """
        return count_words(self.world.engrams[ref].text)

    def language(self, ref: str) -> str | None:
        """Give an engram's language from its manifest entry.

        :param ref: the engram's ref
        :returns: ``nl``, ``en`` or None
        """
        return self.entries.get(ref, {}).get("language")

    # --- schema ------------------------------------------------------------------

    def schema(self, stage: str | None) -> Line:
        """Check the form of every file the stage reaches.

        :param stage: the stage, or None for all
        :returns: the line
        """
        problems = [str(p) for p in check_schema(self.world, stage)]
        status = "fails" if problems else "holds"
        measure = f"problems={len(problems)} need=0"
        if stage in (None, "questions"):
            dropped = len(world_schema.dropped_items(self.world))
            measure += f" review items of dropped questions={dropped}"
            history = len(world_schema.history_items(self.world))
            measure += f" review entries of dropped or renamed ids={history}"
        return Line("schema", status, measure, problems)

    # --- A: the world ------------------------------------------------------------

    def a1(self) -> Line:
        """A1: at least 240 engrams, 40 of them shared, and 12 files.

        :returns: the line
        """
        spaces = Counter(engram.space for engram in self.world.engrams.values())
        engrams, shared = len(self.world.engrams), spaces["gezin"]
        files = sum(
            1
            for item in self.world.files.values()
            if item.filename.rpartition(".")[2] in world_schema.FILE_FORMATS
        )
        bar = self.bar
        ok = (
            engrams >= bar.engrams
            and shared >= bar.shared
            and files >= bar.files
            and spaces["personal"] > 0
        )
        return Line(
            "A1",
            "holds" if ok else "fails",
            f"engrams={engrams} gezin={shared} personal={spaces['personal']} "
            f"files={files} need engrams>={bar.engrams} gezin>={bar.shared} "
            f"files>={bar.files}",
        )

    def a2(self) -> Line:
        """A2: one manifest entry per item, anchors that stand, every fact stated.

        :returns: the line
        """
        items: list[str] = []
        listed = Counter(
            row.id for row in self.world.manifest_engrams + self.world.manifest_files
        )
        refs = list(self.world.engrams) + list(self.world.files)
        for ref in refs:
            if listed[ref] != 1:
                items.append(f"{ref}: {listed[ref]} manifest entries, need 1")
        for ref in listed.keys() - set(refs):
            items.append(f"{ref}: manifest entry names no item")
        for ref, pages in self.pages.items():
            if len(pages) != 1:
                items.append(f"{ref}: gives {len(pages)} pages, need 1")
        anchors = good = 0
        for ref in refs:
            for fact_id, anchor in self.assignments(ref):
                anchors += 1
                if self.holds_phrase(ref, anchor):
                    good += 1
                else:
                    items.append(f"{ref}: anchor of {fact_id} not found: {anchor!r}")
        items += self._a2_fields()
        stated = {fact for ref in refs for fact in self.stated(ref)}
        missing = sorted(self.facts.keys() - stated)
        items += [f"{fact_id}: stated in no engram or file" for fact_id in missing]
        return Line(
            "A2",
            "fails" if items or not refs else "holds",
            f"anchors={good}/{anchors} facts stated={len(self.facts) - len(missing)}"
            f"/{len(self.facts)}",
            items,
        )

    def _a2_fields(self) -> list[str]:
        """Check what A2 asks of each fact and each manifest entry.

        A fact has an id, a statement, a domain, and a date or a period. A
        manifest entry lists its facts, each with an id and an anchor.

        :returns: one line per fault
        """
        items = []
        for row in self.world.facts:
            data, name = row.data, row.id or row.source
            for key in ("id", "statement", "domain"):
                value = data.get(key)
                if not isinstance(value, str) or not value.strip():
                    items.append(f"{name}: has no {key}")
            dated = is_day(data.get("date"))
            period = data.get("period")
            spans = (
                isinstance(period, list)
                and len(period) == 2
                and all(is_day(d) for d in period)
            )
            if dated == spans:
                items.append(f"{name}: needs a date or a period")
        for row in self.world.manifest_engrams + self.world.manifest_files:
            facts = row.data.get("facts")
            name = row.id or row.source
            if not isinstance(facts, list) or not facts:
                items.append(f"{name}: the manifest entry lists no facts")
                continue
            for entry in facts:
                if (
                    not isinstance(entry, dict)
                    or not isinstance(entry.get("id"), str)
                    or not isinstance(entry.get("anchor"), str)
                    or not entry["anchor"].strip()
                ):
                    items.append(f"{name}: a listed fact needs an id and an anchor")
        return items

    def a4(self) -> Line:
        """A4: phone numbers, e-mail addresses and names are made up.

        :returns: the line
        """
        items: list[str] = []
        for ref in list(self.world.engrams) + list(self.world.files):
            items += self._phones(ref)
            items += self._emails(ref)
        unlisted, mentions = self._names()
        items += unlisted
        items += mentions
        items += self._named_in_records()
        return Line(
            "A4",
            "fails" if items or not self.world.engrams else "holds",
            f"problems={len(items)} need=0 engrams={len(self.world.engrams)} need>0",
            items,
        )

    def _scan_texts(self, ref: str) -> list[str]:
        """Give an item's texts as A4 scans them for phones and e-mail.

        Wiki links are blanked: a path such as ``zwemles-2025-2026.md`` is
        not a number written in the text.

        :param ref: an engram or file ref
        :returns: the title and body, or the pages, with the same offsets
        """
        return [blank(_WIKI_LINK, text) for text in self.texts(ref)]

    def name_texts(self, ref: str) -> list[str]:
        """Give an item's texts as A4 scans them for names.

        Wiki links and e-mail addresses are blanked: a path or an address is
        not a name written in the text.

        :param ref: an engram or file ref
        :returns: the texts, with the same offsets
        """
        return [blank(_WIKI_LINK, blank(_EMAIL, text)) for text in self.texts(ref)]

    def _phones(self, ref: str) -> list[str]:
        """Find number runs in an item that are not made-up phone numbers.

        A run is let through when it is the value of a ``code``, ``amount``
        or ``number`` fact, inside that fact's anchor, when the anchor holds a
        word besides digits and stands in the item exactly once.

        :param ref: an engram or file ref
        :returns: one line per bad occurrence
        """
        texts = self._scan_texts(ref)
        spans: list[tuple[int, int, int, str]] = []
        for fact_id, anchor in self.stated(ref).items():
            fact = self.facts.get(fact_id, {})
            if fact.get("type") not in ("code", "amount", "number") or not re.search(
                r"[^\W\d_]", anchor
            ):
                continue
            pattern = _phrase_pattern(anchor)
            hits = [
                (index, m.start(), m.end())
                for index, text in enumerate(texts)
                for m in pattern.finditer(text)
            ]
            if len(hits) == 1:
                spans.append((*hits[0], digits(str(fact.get("value", "")))))
        bad = []
        for index, text in enumerate(texts):
            for start, end, run in phone_candidates(text):
                if PHONE.fullmatch(run):
                    continue
                if any(
                    i == index and s <= start and end <= e and digits(run) == value
                    for i, s, e, value in spans
                ):
                    continue
                bad.append(f"{ref}: {run!r} is not a phone number like 000 00 00 NN")
        return bad

    def _emails(self, ref: str) -> list[str]:
        """Find e-mail addresses in an item that do not end in ``.example``.

        :param ref: an engram or file ref
        :returns: one line per bad address
        """
        bad = []
        for text in self._scan_texts(ref):
            for match in _EMAIL.finditer(text):
                address = match[0].rstrip(".,;:!?*")
                if not address.endswith(".example"):
                    bad.append(f"{ref}: e-mail {address!r} does not end in .example")
        return bad

    @cached_property
    def _name_patterns(self) -> tuple[re.Pattern[str] | None, re.Pattern[str] | None]:
        """Build the patterns for allowed capitalised text and for roster names.

        A name matches with the case of each word's first letter as written
        in the roster; the other letters may have any case. So ``Bram
        VERCAUTEREN`` is Bram Vercauteren, and ``porto`` is not Porto.

        :returns: allowed text (names, aliases, addresses, words), and names
            and aliases only; None when there is nothing to find
        """
        allowed: set[str] = set()
        names: set[str] = set()
        for data in self.roster.values():
            for text in [data.get("name"), *_strs(data.get("aliases"))]:
                if isinstance(text, str) and text.split():
                    names.add(squash(text))
            if isinstance(data.get("address"), str) and data["address"].split():
                allowed.add(squash(data["address"]))
        for row in self.world.words:
            if isinstance(row.data.get("text"), str) and row.data["text"].split():
                allowed.add(squash(row.data["text"]))
        allowed |= names

        def word(part: str) -> str:
            """Match one word: its first letter as written, the rest in any case.

            :param part: the word
            :returns: the pattern
            """
            rest = f"(?i:{re.escape(part[1:])})" if len(part) > 1 else ""
            return re.escape(part[0]) + rest

        def build(phrases: set[str]) -> re.Pattern[str] | None:
            """Join phrases into one pattern, longest first.

            :param phrases: the phrases
            :returns: the pattern, or None for no phrases
            """
            if not phrases:
                return None
            parts = [
                r"\s+".join(word(p) for p in phrase.split())
                for phrase in sorted(phrases, key=lambda p: (-len(p), p))
            ]
            return re.compile(rf"(?<![^\W_])(?:{'|'.join(parts)})(?![^\W_])")

        return build(allowed), build(names)

    @cached_property
    def _name_ids(self) -> dict[str, set[str]]:
        """Map each roster name and alias to the ids that carry it.

        :returns: per name, by :func:`name_key`, the roster ids
        """
        ids: dict[str, set[str]] = defaultdict(set)
        for roster_id, data in self.roster.items():
            for text in [data.get("name"), *_strs(data.get("aliases"))]:
                if isinstance(text, str) and text.split():
                    ids[name_key(text)].add(roster_id)
        return ids

    @cached_property
    def _lower_words(self) -> set[str]:
        """Collect every token written in lower case anywhere in the world.

        Wiki links and e-mail addresses are left out.

        :returns: the tokens
        """
        found: set[str] = set()
        for ref in list(self.world.engrams) + list(self.world.files):
            for text in self.name_texts(ref):
                found |= {
                    t
                    for t in re.findall(r"[^\W_]+", text)
                    if t == t.lower() and re.search(r"[^\W\d_]", t)
                }
        return found

    def name_forms(self, ref: str) -> dict[str, set[str]]:
        """Give each roster name or alias that stands in an item, as written.

        :param ref: an engram or file ref
        :returns: per form as written (white space squashed), its roster ids
        """
        names = self._name_patterns[1]
        found: dict[str, set[str]] = {}
        if names is None:
            return found
        for text in self.name_texts(ref):
            for match in names.finditer(text):
                form = squash(match[0])
                found[form] = self._name_ids.get(name_key(form), set())
        return found

    def mentioned(self, ref: str) -> set[str]:
        """Give the roster entries whose name or alias stands in an item.

        :param ref: an engram or file ref
        :returns: the roster ids
        """
        return set().union(*self.name_forms(ref).values(), set())

    def unlisted_names(self, ref: str) -> list[str]:
        """Find capitalised words in an item that are in no roster entry.

        A word at the start of a sentence, line, heading or list item is let
        through when the world writes it in lower case elsewhere.

        :param ref: an engram or file ref
        :returns: the words, in order
        """
        allowed = self._name_patterns[0]
        found = []
        for text in self.name_texts(ref):
            covered = (
                [(m.start(), m.end()) for m in allowed.finditer(text)]
                if allowed
                else []
            )
            for match in re.finditer(r"[^\W_]+", text):
                token, start = match[0], match.start()
                if not token[0].isupper():
                    continue
                if any(s <= start and match.end() <= e for s, e in covered):
                    continue
                line = text[text.rfind("\n", 0, start) + 1 : start]
                at_start = bool(_LINE_START.fullmatch(line)) or bool(
                    _SENTENCE_START.search(text[max(0, start - 20) : start])
                )
                if at_start and token.lower() in self._lower_words:
                    continue
                found.append(token)
        return found

    def _names(self) -> tuple[list[str], list[str]]:
        """Check names in every item, and each manifest's ``mentions``.

        :returns: lines for unlisted names, and for wrong ``mentions``
        """
        unlisted, mentions = [], []
        for ref in self.world.engrams:
            words = list(dict.fromkeys(self.unlisted_names(ref)))
            if words:
                unlisted.append(f"{ref}: names not in the roster: {', '.join(words)}")
            entry = self.entries.get(ref)
            if entry is not None:
                listed = set(_strs(entry.get("mentions")))
                found = self.mentioned(ref)
                if listed != found:
                    mentions.append(
                        f"{ref}: mentions must be {sorted(found)}, not {sorted(listed)}"
                    )
        for ref in self.world.files:
            words = list(dict.fromkeys(self.unlisted_names(ref)))
            if words:
                unlisted.append(f"{ref}: names not in the roster: {', '.join(words)}")
        return unlisted, mentions

    def _named_in_records(self) -> list[str]:
        """Check each item's current review record against the names in it.

        The record must have a ``names`` list, even an empty one: it is the
        reviewer's inventory, which also holds names written in lower case.
        Every roster name the machine finds must be in it, as written and
        with its roster id. Every entry must be a name or alias of the roster
        id it cites; ``roster = ""`` marks a name that is not in the roster.
        Names compare without regard to case.

        :returns: one line per fault
        """
        bad = []
        for ref in list(self.world.engrams) + list(self.world.files):
            record = self.current_record(ref)
            if record is None:
                continue
            if not isinstance(record.get("names"), list):
                bad.append(f"{ref}: review record has no names list")
                continue
            names = [
                (n["text"], squash(n["text"]).casefold(), n.get("roster"))
                for n in record["names"]
                if isinstance(n, dict) and isinstance(n.get("text"), str)
            ]
            for form, ids in sorted(self.name_forms(ref).items()):
                key = form.casefold()
                if not any(f == key and roster in ids for _, f, roster in names):
                    bad.append(f"{ref}: review record misses the name {form!r}")
            for text, folded, roster in names:
                if roster == "":
                    bad.append(
                        f"{ref}: review record lists {text!r}, "
                        "which is not in the roster"
                    )
                elif roster not in self._name_ids_folded.get(folded, set()):
                    bad.append(
                        f"{ref}: review record lists {text!r} as {roster!r}, "
                        "which is no name of it"
                    )
        return bad

    @cached_property
    def _name_ids_folded(self) -> dict[str, set[str]]:
        """Map each roster name and alias, case folded, to the ids that carry it.

        :returns: per folded name, the roster ids
        """
        folded: dict[str, set[str]] = defaultdict(set)
        for key, ids in self._name_ids.items():
            folded[key.casefold()] |= ids
        return folded

    def a6(self) -> Line:
        """A6: dated facts span 14 months and end on or before 30 November 2026.

        :returns: the line
        """
        days: list[date] = []
        for data in self.facts.values():
            if data.get("plan", False) is True:
                continue
            if is_day(data.get("date")):
                days.append(data["date"])
            period = data.get("period")
            if isinstance(period, list):
                days += [d for d in period if is_day(d)]
        if not days:
            return Line(
                "A6",
                "fails",
                f"span=0 months (no dated facts) need>={self.bar.span_months} "
                f"and last<={FROZEN}",
            )
        first, last = min(days), max(days)
        span = months_between(first, last)
        ok = last <= FROZEN and span >= self.bar.span_months
        return Line(
            "A6",
            "holds" if ok else "fails",
            f"span={span} months ({first} to {last}) need>={self.bar.span_months} "
            f"and last<={FROZEN}",
        )

    def a7(self) -> Line:
        """A7: kinds, languages and lengths vary.

        :returns: the line
        """
        refs = list(self.world.engrams)
        bar, n = self.bar, len(refs)
        if not refs:
            return Line(
                "A7",
                "fails",
                f"engrams=0 kinds with>={bar.per_kind}: 0 need>={bar.kinds}",
            )
        items = []
        kinds: Counter[str] = Counter()
        languages: Counter[str] = Counter()
        for ref in refs:
            kind, label = self.entries.get(ref, {}).get("kind"), self.language(ref)
            text = self.world.engrams[ref].text
            if kind == "log" and len(DATED_ENTRY.findall(text)) < LOG_ENTRIES:
                items.append(
                    f"{ref}: a log needs {LOG_ENTRIES} lines that start with a date"
                )
            else:
                kinds[str(kind)] += 1
            found = language_of(self.world.engrams[ref].title + "\n" + text)
            if found is not None and found != label:
                items.append(f"{ref}: labelled {label!r}, but written in {found!r}")
            else:
                languages[str(label)] += 1
        lengths = [self.words(ref) for ref in refs]
        full = [kind for kind in KINDS_ORDER if kinds[kind] >= bar.per_kind]
        median = statistics.median(lengths)
        long = sum(1 for w in lengths if w > bar.long_words)
        short = sum(1 for w in lengths if w < bar.short_words)
        nl, en = languages["nl"] / n, languages["en"] / n
        ok = (
            not items
            and len(full) >= bar.kinds
            and nl >= bar.language_share
            and en >= bar.language_share
            and bar.median_words[0] <= median <= bar.median_words[1]
            and long / n >= bar.long_share
            and short / n >= bar.short_share
        )
        return Line(
            "A7",
            "holds" if ok else "fails",
            f"kinds with>={bar.per_kind}: {len(full)} need>={bar.kinds}; "
            f"nl={nl:.1%} en={en:.1%} need>={bar.language_share:.0%}; "
            f"median={median:g} need {bar.median_words[0]}-{bar.median_words[1]}; "
            f"over{bar.long_words}={long / n:.1%} need>={bar.long_share:.0%} "
            f"under{bar.short_words}={short / n:.1%} need>={bar.short_share:.0%}",
            items,
        )

    def a8(self) -> Line:
        """A8: every link resolves, 1.5 links on average, 15 engrams without.

        :returns: the line
        """
        items = []
        for ref, targets in self.links.items():
            for target in targets:
                if target not in self.world.engrams:
                    items.append(f"{ref}: link to {target!r} names no engram")
        for ref, targets in sorted(self.unresolved.items()):
            items += [f"{ref}: link [[{t}]] names no path" for t in targets]
        counts = [len(targets) for targets in self.links.values()]
        if not counts:
            return Line(
                "A8",
                "fails",
                f"engrams=0 average=0.00 need>={self.bar.average_links} "
                f"none=0 need>={self.bar.linkless}",
            )
        average = sum(counts) / len(counts)
        none = counts.count(0)
        ok = (
            not items
            and average >= self.bar.average_links
            and none >= self.bar.linkless
        )
        return Line(
            "A8",
            "holds" if ok else "fails",
            f"average={average:.2f} need>={self.bar.average_links} "
            f"none={none} need>={self.bar.linkless} broken={len(items)}",
            items,
        )

    def _rivals(
        self,
        mine: Iterable[str],
        theirs: Iterable[str],
        attribute: str,
        anchors: tuple[dict[str, str], dict[str, str]] | None = None,
    ) -> bool:
        """Tell whether two sets of facts differ on an attribute, in shared words.

        :param mine: fact ids
        :param theirs: other fact ids
        :param attribute: the attribute
        :param anchors: per side, the anchor of each fact; when given, the two
            anchors must share a distinctive word that holds a letter, so not
            a piece of a value, as plan section 2 asks ("members share the
            words of a fact whose value differs")
        :returns: whether a fact of each has the attribute and they differ
        """
        for a in [f for f in mine if f in self.facts]:
            for b in [f for f in theirs if f in self.facts]:
                left, right = self.facts[a], self.facts[b]
                if not (
                    left.get("attribute") == attribute == right.get("attribute")
                    and not same_value(left, right)
                ):
                    continue
                if anchors is None:
                    return True
                words = _wording(anchors[0].get(a, "")) & _wording(
                    anchors[1].get(b, "")
                )
                if words:
                    return True
        return False

    def _cluster_members(
        self, rows: list[dict[str, Any]], facts_of, *, wording: bool = False
    ) -> tuple[set[str], list[str], list[str]]:
        """Find the engrams that count as confusable neighbours.

        :param rows: manifest or outline entries of engrams
        :param facts_of: gives the fact ids an entry states
        :param wording: whether the differing facts' anchors must share a word
        :returns: the refs that count; a line per clustered entry that breaks
            a rule of the plan; and a line per member of a cluster too small
            to count, which is only reported
        """
        rows = [row for row in rows if isinstance(row.get("ref"), str)]
        by_ref = {row["ref"]: row for row in rows}
        sizes = Counter(
            row.get("cluster")
            for row in rows
            if isinstance(row.get("cluster"), str) and row.get("cluster")
        )
        members, items, small = set(), [], []
        for row in rows:
            ref, cluster = row["ref"], row.get("cluster")
            if not isinstance(cluster, str) or not cluster:
                continue
            competes = row.get("competes")
            competes = competes if isinstance(competes, dict) else {}
            partner = by_ref.get(competes.get("ref"))
            attribute = competes.get("attribute")
            anchors = (
                (self.stated(ref), self.stated(str(competes.get("ref"))))
                if wording
                else None
            )
            if sizes[cluster] < self.bar.cluster_size:
                small.append(
                    f"{ref}: cluster {cluster!r} has {sizes[cluster]} members, "
                    "so it does not count"
                )
            elif partner is None or partner.get("cluster") != cluster:
                items.append(f"{ref}: competes partner is not in cluster {cluster!r}")
            elif not self._rivals(facts_of(row), facts_of(partner), attribute, anchors):
                items.append(
                    f"{ref}: no fact of {attribute!r} that differs from "
                    f"{competes.get('ref')}" + (" in shared words" if wording else "")
                )
            else:
                members.add(ref)
        return members, items, small

    @cached_property
    def clustered(self) -> tuple[set[str], list[str], list[str]]:
        """Find the engrams that count for A9, from the manifests.

        :returns: the refs that count, a line per one that breaks a rule, and
            a line per member of a cluster too small to count
        """
        rows = [row.data for row in self.world.manifest_engrams]
        return self._cluster_members(
            rows, lambda row: self.stated(row["ref"]), wording=True
        )

    def a9(self) -> Line:
        """A9: 60% of the engrams have confusable neighbours.

        :returns: the line
        """
        members, items, small = self.clustered
        n = len(self.world.engrams)
        share = len(members) / n if n else 0.0
        ok = not items and n > 0 and share >= self.bar.clustered_share
        return Line(
            "A9",
            "holds" if ok else "fails",
            f"clustered={len(members)}/{n} ({share:.1%}) "
            f"need>={self.bar.clustered_share:.0%}",
            items + small,
        )

    def supersede_problem(self, fact_id: str) -> str | None:
        """Say what is wrong with a fact that supersedes another.

        :param fact_id: the newer fact
        :returns: what is wrong, or None when it is a real change of value
        """
        new = self.facts.get(fact_id)
        if new is None:
            return "is no fact"
        old = self.facts.get(str(new.get("supersedes")))
        if old is None:
            return "supersedes no known fact"
        if new.get("attribute") is None or new.get("attribute") != old.get("attribute"):
            return f"has another attribute than {new['supersedes']}"
        if new.get("type") != old.get("type"):
            return f"has another type than {new['supersedes']}"
        if set(_strs(new.get("about"))) != set(_strs(old.get("about"))):
            return f"is about others than {new['supersedes']}"
        start, before = fact_start(new), fact_start(old)
        if start is None or before is None or start <= before:
            return f"does not start after {new['supersedes']}"
        if same_value(new, old):
            return f"has the same value as {new['supersedes']}"
        return None

    def _supersede_items(self) -> list[str]:
        """Check every fact that supersedes another.

        :returns: a line per one that is not a real change
        """
        items = []
        for fact_id, data in self.facts.items():
            if "supersedes" in data:
                problem = self.supersede_problem(fact_id)
                if problem is not None:
                    items.append(f"{fact_id}: {problem}")
        return items

    @cached_property
    def changes(self) -> tuple[set[tuple[str, str]], set[tuple[str, str]], list[str]]:
        """Check every replaced pair and every update in place.

        :returns: the checked replaced pairs ``(new, old)``, the checked
            updates ``(engram, new fact)``, and a line per problem
        """
        items = self._supersede_items()
        from_blocks = Counter(
            (ref, old)
            for ref, engram in self.world.engrams.items()
            for old in engram.replaces
        )
        from_manifest = Counter(
            (row.id, old)
            for row in self.world.manifest_engrams
            for old in _strs(row.data.get("replaces"))
        )
        for pair in from_blocks + from_manifest:
            if from_blocks[pair] > 1 or from_manifest[pair] > 1:
                items.append(f"{pair[0]}: replaces {pair[1]} more than once")
        for new, old in from_blocks.keys() - from_manifest.keys():
            items.append(f"{new}: replaces {old} in its block, not in the manifest")
        for new, old in from_manifest.keys() - from_blocks.keys():
            items.append(f"{new}: replaces {old} in the manifest, not in its block")
        replaced = set()
        for new, old in from_blocks.keys() & from_manifest.keys():
            written = (
                self.entries.get(new, {}).get("date"),
                self.entries.get(old, {}).get("date"),
            )
            if not all(is_day(d) for d in written) or written[0] <= written[1]:
                items.append(
                    f"{new}: replaces {old}, but is not dated after it "
                    f"({written[0]} against {written[1]})"
                )
            elif self._replaced_pair(new, old):
                replaced.add((new, old))
            else:
                items.append(
                    f"{new}: replaces {old} without a changed fact anchored in both"
                )
        updated = set()
        for row in self.world.manifest_engrams:
            updates = row.data.get("updates")
            for update in updates if isinstance(updates, list) else []:
                if not isinstance(update, dict):
                    continue
                problem = self._update_problem(row.id, update)
                if problem is None:
                    updated.add((row.id, update["new"]))
                else:
                    items.append(f"{row.id}: update {update.get('new')}: {problem}")
        return replaced, updated, items

    def _replaced_pair(self, new: str, old: str) -> bool:
        """Tell whether a replacing engram states a changed value of the old one.

        :param new: the replacing engram
        :param old: the replaced engram
        :returns: whether a fact of ``new`` replaces one of ``old``, both
            anchored where they stand
        """
        mine, theirs = self.stated(new), self.stated(old)
        for fact_id, anchor in mine.items():
            data = self.facts.get(fact_id, {})
            before = data.get("supersedes")
            if (
                data.get("change") == "replaced"
                and before in theirs
                and self.supersede_problem(fact_id) is None
                and self.holds_phrase(new, anchor)
                and self.holds_phrase(old, theirs[before])
            ):
                return True
        return False

    def _update_problem(self, ref: str, update: dict[str, Any]) -> str | None:
        """Say what is wrong with one update in place.

        :param ref: the engram
        :param update: its manifest ``updates`` entry
        :returns: what is wrong, or None
        """
        old, new, line = update.get("old"), update.get("new"), update.get("line")
        data = self.facts.get(str(new))
        stated = self.stated(ref)
        if data is None or data.get("supersedes") != old:
            return f"{new} does not supersede {old}"
        if data.get("change") != "updated":
            return f"{new} has change {data.get('change')!r}, not 'updated'"
        if (problem := self.supersede_problem(str(new))) is not None:
            return problem
        if old not in stated or new not in stated:
            return "the manifest entry does not state both facts"
        if line != fact_start(data):
            return f"line {line} is not the start of {new}, {fact_start(data)}"
        before = self.facts.get(str(old), {})
        if shows_value(stated[new], before) and not shows_value(stated[new], data):
            return f"the new anchor {stated[new]!r} shows the old value, not the new"
        engram = self.world.engrams.get(ref)
        if engram is None:
            return "names no engram"
        prose = prose_lines(engram.text)
        for index, text in prose:
            match = _UPDATE_AT.match(text)
            if match is None or match[1] != str(line):
                continue
            above = "\n".join(t for i, t in prose if i < index)
            if stands_in(stated[new], text) and stands_in(stated[old], above):
                return None
        return (
            f"no '**Update {line}:**' line holding the new anchor, "
            "with the old anchor above it"
        )

    def a10(self) -> Line:
        """A10: 12 replaced pairs and 20 engrams updated in place.

        :returns: the line
        """
        replaced, updated, items = self.changes
        engrams = {ref for ref, _ in updated}
        ok = (
            not items
            and len(replaced) >= self.bar.replaced
            and len(engrams) >= self.bar.updated
        )
        return Line(
            "A10",
            "holds" if ok else "fails",
            f"replaced={len(replaced)} need>={self.bar.replaced} "
            f"updated={len(engrams)} need>={self.bar.updated}",
            items,
        )

    # --- review records ----------------------------------------------------------

    @cached_property
    def records(self) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        """Find the latest review of each item.

        :returns: per item id, the latest record and its item entry
        """
        latest: dict[str, tuple[tuple[int, str], dict, dict]] = {}
        for row in self.world.reviews:
            order = (
                row.data.get("round") if isinstance(row.data.get("round"), int) else 0,
                row.source,
            )
            for entry in row.data.get("item", []):
                if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                    continue
                known = latest.get(entry["id"])
                if known is None or order >= known[0]:
                    latest[entry["id"]] = (order, row.data, entry)
        return {key: (record, entry) for key, (_, record, entry) in latest.items()}

    def current_record(self, item_id: str) -> dict[str, Any] | None:
        """Give an item's latest review entry when it is about the item as it is.

        :param item_id: an engram or file ref, or a question id
        :returns: the entry, or None when there is none or it is out of date
        """
        found = self.records.get(item_id)
        if found is None or found[1].get("revision") != self.revision(item_id):
            return None
        return found[1]

    def revision(self, item_id: str) -> str | None:
        """Hash an item and what its judgement rests on.

        For an engram or file: its text, manifest entry and facts. For a
        question or conversation: its fields, facts, drafts, and the revision
        of every item it expects or names as ``near``.

        :param item_id: an engram or file ref, or a question or conversation id
        :returns: the sha256, or None for an unknown item
        """
        if item_id in self.world.engrams or item_id in self.world.files:
            if item_id in self.world.engrams:
                path = self.world.root / self.world.engrams[item_id].source
                data = path.read_bytes()
            else:
                data = self.world.files[item_id].data
            entry = self.entries.get(item_id, {})
            facts = {f: self.facts.get(f) for f in sorted(self.stated(item_id))}
            return sha256(
                canonical({"text": sha256(data), "manifest": entry, "facts": facts})
            )
        row = next(
            (
                r
                for r in self.world.questions + self.world.conversations
                if r.id == item_id
            ),
            None,
        )
        if row is None:
            return None
        turns = [t for t in self.turns if t.entry == item_id]
        fact_ids = sorted(
            {f for t in turns for f in t.facts}
            | {f for t in turns for e in t.expect for f in _strs(e.get("facts"))}
        )
        refs = sorted(
            {r for t in turns for r in t.refs}
            | {r for t in turns for r in _strs(t.data.get("near"))}
        )
        drafts = [
            d.data
            for d in self.world.drafts
            if d.data.get("slot") == row.data.get("slot")
        ]
        return sha256(
            canonical(
                {
                    "item": row.data,
                    "facts": {f: self.facts.get(f) for f in fact_ids},
                    "drafts": drafts,
                    "items": {r: self.revision(r) for r in refs},
                }
            )
        )

    def _judged(self, criterion: str, item_ids: list[str], *, final: bool) -> Line:
        """Check a (J) criterion's records for a list of items.

        :param criterion: such as ``A11``
        :param item_ids: the items it judges
        :param final: whether a record counts only with the current snapshot
        :returns: the line
        """
        missing, stale, wrong, verdicts = [], [], [], Counter()
        items = []
        set_aside = 0
        digest = self.snapshot["digest"] if final else None
        for item_id in item_ids:
            found = self.records.get(item_id)
            if found is None:
                missing.append(item_id)
                continue
            record, entry = found
            if entry.get("revision") != self.revision(item_id) or (
                final and record.get("snapshot") != digest
            ):
                stale.append(item_id)
                continue
            if record.get("writer") != WRITER or record.get("reviewer") != REVIEWER:
                wrong.append(item_id)
                continue
            verdict = (entry.get("verdicts") or {}).get(criterion)
            if criterion == "B5":
                verdict, aside = self.ruled_verdict(item_id, entry)
                set_aside += aside
            if verdict is None:
                missing.append(item_id)
                continue
            verdicts[verdict] += 1
            if verdict != "good":
                items.append(f"{item_id}: {criterion} {verdict}: {entry.get('reason')}")
        items = (
            [f"{i}: no {criterion} review" for i in missing]
            + [f"{i}: writer must be {WRITER}, reviewer {REVIEWER}" for i in wrong]
            + [f"{i}: review is out of date" for i in stale]
            + items
        )
        n = len(item_ids)
        good = verdicts["good"]
        if criterion in ("A3", "A5"):
            bad_enough = verdicts["fix"] + verdicts["bad"] > 0
        else:
            bad_enough = verdicts["bad"] > 0 or (
                n > 0 and good / n < self.bar.good_share and not stale
            )
        if missing or wrong or bad_enough or not item_ids:
            status = "fails"
        elif stale:
            status = "stale"
        else:
            status = "holds"
        measure = (
            f"good={good}/{n} fix={verdicts['fix']} bad={verdicts['bad']} "
            f"missing={len(missing) + len(wrong)} stale={len(stale)}"
        )
        return Line(criterion, status, measure, items, set_aside)

    @cached_property
    def overrides(self) -> dict[str, dict[str, int]]:
        """Read the owner's rulings on reviewed points (ruling 14).

        :returns: per question or conversation id, per B5 point, the ruling
        """
        found: dict[str, dict[str, int]] = defaultdict(dict)
        for row in self.world.overrides:
            item, point = row.data.get("item"), row.data.get("point")
            ruling = row.data.get("ruling")
            if isinstance(item, str) and point in POINTS and isinstance(ruling, int):
                found[item][point] = ruling
        return dict(found)

    def ruled_verdict(
        self, item_id: str, entry: dict[str, Any]
    ) -> tuple[str | None, int]:
        """Give an item's B5 verdict once the owner's rulings count their points good.

        A ruled point counts as good in every turn's points of the record.
        When that sets a point aside, the verdict is the worst point that is
        left; otherwise it is the reviewer's verdict as written.

        :param item_id: a question or conversation id
        :param entry: its latest review entry
        :returns: the verdict, and how many points were set aside
        """
        verdict = (entry.get("verdicts") or {}).get("B5")
        ruled = self.overrides.get(item_id, {})
        raw = entry.get("points")
        points = (
            [p for p in raw if isinstance(p, dict)] if isinstance(raw, list) else []
        )
        aside = sum(
            1 for p in points for point in ruled if p.get(point) in ("fix", "bad")
        )
        if not aside:
            return verdict, 0
        values = [
            "good" if point in ruled else p.get(point)
            for p in points
            for point in POINTS
        ]
        known = [v for v in values if v in VERDICTS]
        worst = max(known, key=VERDICTS.index) if known else verdict
        return worst, aside

    def a3(self) -> Line:
        """A3 (J): no engram or file states a fact the fact base lacks.

        :returns: the line
        """
        line = self._judged(
            "A3", list(self.world.engrams) + list(self.world.files), final=False
        )
        line.measure += " need fix=0 bad=0"
        return line

    def a5(self) -> Line:
        """A5 (J): no real name.

        :returns: the line
        """
        line = self._judged(
            "A5", list(self.world.engrams) + list(self.world.files), final=False
        )
        line.measure += " need fix=0 bad=0"
        return line

    def a11(self) -> Line:
        """A11 (J): engrams read like the person's own notes.

        :returns: the line
        """
        line = self._judged(
            "A11", list(self.world.engrams) + list(self.world.files), final=False
        )
        line.measure += f" need good>={self.bar.good_share:.0%} bad=0"
        return line

    # --- B: the questions --------------------------------------------------------

    def _pair_of(self, turn: Turn) -> dict[str, Any] | None:
        """Find the pair of a linked question.

        :param turn: the question
        :returns: the pair, or None
        """
        row = next((r for r in self.world.questions if r.id == turn.entry), None)
        slot = row.data.get("slot") if row else None
        return self.pairs.get(slot) if isinstance(slot, str) else None

    def b1(self) -> Line:
        """B1: every question is traceable to facts the expected items state.

        :returns: the line
        """
        items = []
        for turn in self.turns:
            items += [f"{turn.id}: {p}" for p in self._trace(turn)]
        texts = Counter(squash(t.text).casefold() for t in self.turns)
        for turn in self.turns:
            if texts[squash(turn.text).casefold()] > 1:
                items.append(f"{turn.id}: its text occurs more than once")
        ids = Counter(t.id for t in self.turns)
        items += [f"{i}: id occurs more than once" for i, c in ids.items() if c > 1]
        return Line(
            "B1",
            "fails" if items or not self.turns else "holds",
            f"turns={len(self.turns)} problems={len(items)} need=0",
            items,
        )

    def _trace(self, turn: Turn) -> list[str]:
        """Check one turn's facts, expected items and check phrase.

        :param turn: the turn
        :returns: what is wrong
        """
        problems = self._turn_fields(turn)
        facts = set(turn.facts)
        lists = [set(_strs(e.get("facts"))) for e in turn.expect]
        unknown = facts.union(*lists) - self.facts.keys()
        problems += [
            f"names {fact_id}, which is no fact" for fact_id in sorted(unknown)
        ]
        if not turn.expect:
            return [*problems, "expects no item"]
        for entry, listed in zip(turn.expect, lists, strict=True):
            if not listed:
                problems.append(f"{entry['ref']} is given no fact to supply")
        for entry, listed in zip(turn.expect, lists, strict=True):
            missing = listed - set(self.stated(entry["ref"]))
            if missing:
                problems.append(
                    f"{entry['ref']} does not state {', '.join(sorted(missing))}"
                )
        if set().union(*lists) != facts:
            problems.append("the expected items' facts together differ from facts")
        if turn.family not in ("linked", "two_engrams"):
            for entry, listed in zip(turn.expect, lists, strict=True):
                if listed != facts:
                    problems.append(f"{entry['ref']} must supply every fact")
        check = turn.data.get("check")
        check = check if isinstance(check, str) else ""
        holders = turn.refs
        if turn.family == "linked":
            pair = self._pair_of(turn)
            if pair is None:
                problems.append("its slot is no pair")
            else:
                wanted = [
                    (pair.get("source"), {pair.get("bridge")}),
                    (pair.get("card"), {pair.get("asked")}),
                ]
                got = [
                    (e["ref"], listed)
                    for e, listed in zip(turn.expect, lists, strict=True)
                ]
                if got != wanted:
                    problems.append(
                        "expects [role engram with the bridge fact, card with the "
                        "asked fact]"
                    )
                holders = [pair.get("card")]
        if turn.family == "two_engrams":
            if len(turn.expect) != 2:
                problems.append("expects exactly two items")
            else:
                problems += self._two_apart(turn)
        if not any(
            isinstance(ref, str) and self.holds_phrase(ref, check) for ref in holders
        ):
            problems.append(f"check {check!r} stands in no expected item")
        return problems

    def _turn_fields(self, turn: Turn) -> list[str]:
        """Check that a turn has every field B1 names, each with something in it.

        :param turn: the turn
        :returns: what is missing
        """
        problems = []
        if not isinstance(turn.data.get("id"), str) or not turn.data["id"].strip():
            problems.append("has no id")
        if turn.family not in FAMILIES:
            problems.append(f"family {turn.family!r} is no family")
        if turn.data.get("language") not in world_schema.LANGUAGES:
            problems.append("has no language, nl or en")
        for key in ("text", "check"):
            value = turn.data.get(key)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"has no {key}")
        if not turn.facts:
            problems.append("asks about no fact")
        return problems

    def _two_apart(self, turn: Turn) -> list[str]:
        """Check that each of two expected items states a fact the other does not.

        :param turn: a two_engrams question
        :returns: what is wrong
        """
        first, second = turn.expect
        mine = set(_strs(first.get("facts")))
        theirs = set(_strs(second.get("facts")))
        problems = []
        if not mine - set(self.stated(second["ref"])):
            problems.append(f"{first['ref']} lists no fact {second['ref']} lacks")
        if not theirs - set(self.stated(first["ref"])):
            problems.append(f"{second['ref']} lists no fact {first['ref']} lacks")
        return problems

    def b2(self) -> Line:
        """B2: each family's own rules.

        :returns: the line
        """
        items = []
        replaced, updated, _ = self.changes
        newer = {new for new, _ in replaced}
        conversations = {row.id: row for row in self.world.conversations}
        for turn in self.turns:
            check = getattr(self, f"_b2_{turn.family}", None)
            if check is not None:
                items += [
                    f"{turn.id}: {p}"
                    for p in check(turn, newer, updated, conversations)
                ]
        items += self._role_terms_unique()
        return Line(
            "B2",
            "fails" if items or not self.turns else "holds",
            f"turns={len(self.turns)} problems={len(items)} need=0",
            items,
        )

    def name_words(self, ref: str) -> set[str]:
        """Give the words of an item's title and file name (ruling 9).

        The file name is the last part of the ref without its extension. A
        word is a distinctive token that holds a letter, so numbers are left
        out. A stored file has no title, so only its name counts.

        :param ref: an engram or file ref
        :returns: the words
        """
        engram = self.world.engrams.get(ref)
        name = ref.rpartition("/")[2].rpartition(".")[0] or ref.rpartition("/")[2]
        return _wording(engram.title if engram else "") | _wording(name)

    def _named(self, turn: Turn) -> set[str]:
        """Give the question's words that name an expected item by title or file name.

        :param turn: the question
        :returns: the question's words that match
        """
        mine = _wording(turn.text)
        return set().union(
            *(shared_tokens(mine, self.name_words(ref)) for ref in turn.refs), set()
        )

    def _b2_plain(self, turn: Turn, *_: object) -> list[str]:
        """A plain question shares a word with an expected item's title or file name.

        :param turn: the question
        :returns: what is wrong
        """
        if self._named(turn):
            return []
        return ["shares no word with the title or file name of its answer"]

    def _b2_paraphrase(self, turn: Turn, *_: object) -> list[str]:
        """A paraphrase shares no word with any expected item's title or file name.

        It may share words with the body (ruling 9).

        :param turn: the question
        :returns: what is wrong
        """
        shared = self._named(turn)
        if not shared:
            return []
        words = ", ".join(sorted(shared))
        return [f"shares {words} with the title or file name of its answer"]

    def _b2_cross_language(self, turn: Turn, *_: object) -> list[str]:
        """A cross-language question differs in language from every expected engram.

        :param turn: the question
        :returns: what is wrong
        """
        problems = [
            f"{r} is no engram; the answer stands in an engram"
            for r in turn.refs
            if r not in self.world.engrams
        ]
        language = turn.data.get("language")
        for ref in turn.refs:
            if ref in self.world.engrams and self.language(ref) == language:
                problems.append(f"{ref} is in the question's language")
        return problems

    def _b2_updated(
        self, turn: Turn, newer: set[str], updated: set[tuple[str, str]], *_: object
    ) -> list[str]:
        """An updated question asks the new value of a checked update.

        :param turn: the question
        :param newer: replacing engrams of checked pairs
        :param updated: checked updates, ``(engram, new fact)``
        :returns: what is wrong
        """
        problems = [
            f"{entry['ref']}: {fact} is not the new value of a checked update in it"
            for entry in turn.expect
            for fact in _strs(entry.get("facts"))
            if (entry["ref"], fact) not in updated
        ]
        if not any((ref, f) in updated for ref in turn.refs for f in turn.facts):
            problems.append(
                "asks no new value of a checked update of an expected engram"
            )
        return problems

    def _b2_replaced(self, turn: Turn, newer: set[str], *_: object) -> list[str]:
        """A replaced question expects the newer engram of a checked pair.

        :param turn: the question
        :param newer: replacing engrams of checked pairs
        :returns: what is wrong
        """
        if not turn.refs or not any(ref in newer for ref in turn.refs):
            return ["expects no engram that replaces another"]
        return [
            f"{ref} replaces no engram, so it cannot be expected here"
            for ref in turn.refs
            if ref not in newer
        ]

    def _b2_file(self, turn: Turn, *_: object) -> list[str]:
        """A file question expects a file, and its check phrase stands in one.

        :param turn: the question
        :returns: what is wrong
        """
        files = [r for r in turn.refs if r in self.world.files]
        if not files:
            return ["expects no file"]
        check = turn.data.get("check")
        if not isinstance(check, str) or not any(
            self.holds_phrase(r, check) for r in files
        ):
            return ["the check phrase stands in no expected file"]
        return []

    def _b2_two_engrams(self, turn: Turn, *_: object) -> list[str]:
        """A two_engrams question expects two engrams, each with a fact of its own.

        :param turn: the question
        :returns: what is wrong
        """
        engrams = [r for r in turn.refs if r in self.world.engrams]
        if len(turn.expect) != 2 or len(engrams) != 2:
            return ["expects exactly two engrams"]
        return self._two_apart(turn)

    def _b2_code(self, turn: Turn, *_: object) -> list[str]:
        """A code question types a code that stands in an expected item.

        A code is a word ``reef.codes`` finds in the question. It stands in an
        item as a whole word, whatever its case, as the word search finds it.
        The writer reads only the brief, so the brief of the question's slot
        names the code. The check phrase is not one of the codes (ruling 21).

        :param turn: the question
        :returns: what is wrong
        """
        typed = codes(turn.text)
        if not typed:
            return ["holds no word that reef.codes takes for a code"]
        problems = []
        if not any(
            _has_phrase(code, text, ignore_case=True)
            for code in typed
            for ref in turn.refs
            for text in self.texts(ref)
        ):
            problems.append(f"no expected item holds {', '.join(typed)}")
        row = next((r for r in self.world.questions if r.id == turn.entry), None)
        slot = next(
            (s for s in self.world.slots if row and s.id == row.data.get("slot")),
            None,
        )
        brief = slot.data.get("brief") if slot else None
        named = (
            {code.casefold() for code in codes(brief)}
            if isinstance(brief, str)
            else set()
        )
        if not named & {code.casefold() for code in typed}:
            problems.append("types no code that its slot's brief names")
        check = turn.data.get("check")
        if isinstance(check, str) and check.strip().casefold() in {
            code.casefold() for code in typed
        }:
            problems.append(f"the check phrase {check!r} is the code itself")
        return problems

    def _b2_follow_up(self, turn: Turn, *_: object) -> list[str]:
        """Turn two of a follow-up holds no word of its expected engrams' titles.

        :param turn: a turn
        :returns: what is wrong
        """
        if turn.number != 2:
            return []
        titles = set().union(
            *(
                tokens(self.world.engrams[r].title)
                for r in turn.refs
                if r in self.world.engrams
            ),
            set(),
        )
        shared = shared_tokens(tokens(turn.text), titles)
        return [f"names {', '.join(sorted(shared))} of the title"] if shared else []

    def _b2_change_of_subject(
        self, turn: Turn, newer: object, updated: object, conversations: dict
    ) -> list[str]:
        """The two turns of a change of subject share no item and no domain.

        :param turn: a turn; checked once, at turn two
        :param newer: unused
        :param updated: unused
        :param conversations: conversations by id
        :returns: what is wrong
        """
        if turn.number != 2:
            return []
        first = next(
            (t for t in self.turns if t.entry == turn.entry and t.number == 1), None
        )
        if first is None:
            return []
        problems = []
        if set(first.refs) & set(turn.refs):
            problems.append("shares an expected item with turn one")
        domains = {self.facts[f].get("domain") for f in first.facts if f in self.facts}
        if domains & {
            self.facts[f].get("domain") for f in turn.facts if f in self.facts
        }:
            problems.append("shares a domain with turn one")
        return problems

    def _b2_linked(self, turn: Turn, *_: object) -> list[str]:
        """A linked question: link, check phrase, and isolation (plan section 4).

        Role terms and the target's name or alias match in any case. Wiki
        links and e-mail addresses do not count as a name; a link to the card
        counts as the target. Engram titles and bodies, file pages and file
        descriptions are scanned, as Reef searches all of them.

        :param turn: the question
        :returns: what is wrong
        """
        pair = self._pair_of(turn)
        if pair is None:
            return ["its slot is no pair"]
        source, card = pair.get("source"), pair.get("card")
        terms = _strs(pair.get("role_terms"))
        problems = []
        if card not in self.links.get(str(source), []):
            problems.append(f"{source} does not link to {card}")
        check = turn.data.get("check")
        if (
            isinstance(check, str)
            and isinstance(source, str)
            and self.holds_phrase(source, check)
        ):
            problems.append("the check phrase stands in the role engram")
        target = next(
            (data for data in self.roster.values() if data.get("card") == card), None
        )
        if target is None:
            return [*problems, f"no roster entry has the card {card}"]
        names = [target.get("name"), *_strs(target.get("aliases"))]
        names = [n for n in names if isinstance(n, str) and n.split()]

        def has_term(text: str) -> bool:
            """Tell whether a role term stands in a text.

            :param text: the text
            :returns: whether one does
            """
            return any(_has_phrase(t, text, ignore_case=True) for t in terms)

        def has_name(text: str) -> bool:
            """Tell whether the target's name or an alias stands in a text.

            :param text: the text, with links and addresses blanked
            :returns: whether one does
            """
            return any(_has_phrase(n, text, ignore_case=True) for n in names)

        for ref in list(self.world.engrams) + list(self.world.files):
            if ref == source:
                continue
            texts = self.name_texts(ref) + self._file_labels(ref)
            if any(has_term(t) for t in texts) and (
                any(has_name(t) for t in texts) or card in self.links.get(ref, [])
            ):
                problems.append(f"{ref} holds a role term and the target")
        if isinstance(source, str) and any(
            has_name(t) for t in self.name_texts(source)
        ):
            problems.append(f"the role engram {source} names the target")
        problems += self._bridge(pair, has_term)
        if isinstance(card, str) and any(has_term(t) for t in self.texts(card)):
            problems.append(f"the card {card} holds a role term")
        if not has_term(turn.text):
            problems.append("the question holds no role term")
        if has_name(turn.text):
            problems.append("the question names the target")
        return problems

    def _file_labels(self, ref: str) -> list[str]:
        """Give what Reef searches of a file besides its pages.

        :param ref: an engram or file ref
        :returns: a file's name and description; nothing for an engram
        """
        if ref not in self.world.files:
            return []
        description = self.entries.get(ref, {}).get("description")
        return [self.world.files[ref].filename] + (
            [description] if isinstance(description, str) else []
        )

    def _bridge(self, pair: dict[str, Any], has_term) -> list[str]:
        """Check the bridge anchor: a role term, then a link to the card.

        :param pair: the linked pair
        :param has_term: tells whether a text holds a role term
        :returns: what is wrong
        """
        source, card = pair.get("source"), pair.get("card")
        anchor = self.stated(str(source)).get(str(pair.get("bridge")))
        if anchor is None:
            return [f"the role engram does not state the bridge {pair.get('bridge')}"]
        space = str(source).partition("/")[0]
        for match in _WIKI_LINK.finditer(anchor):
            written = match[0][2:-2]
            for target in resolve_references([written], space):
                if f"{target['space']}/{target['path']}" == card and has_term(
                    anchor[: match.start()]
                ):
                    return []
        return [
            f"the bridge anchor {anchor!r} is not a role term, then a link to {card}"
        ]

    def _role_terms_unique(self) -> list[str]:
        """Check that no role term points to two cards.

        :returns: what is wrong
        """
        cards: dict[str, set[str]] = defaultdict(set)
        for data in self.pairs.values():
            for term in _strs(data.get("role_terms")):
                cards[term.casefold()].add(str(data.get("card")))
        return [
            f"role term {term!r} points to {', '.join(sorted(found))}"
            for term, found in sorted(cards.items())
            if len(found) > 1
        ]

    def entries_per_family(self) -> Counter[str]:
        """Count the questions per family; a conversation counts once.

        A ``file`` question counts only when it expects a file.

        :returns: per family, its entries
        """
        counts: Counter[str] = Counter()
        for row in self.world.questions + self.world.conversations:
            family = str(row.data.get("family"))
            expect = row.data.get("expect")
            refs = {
                e.get("ref")
                for e in (expect if isinstance(expect, list) else [])
                if isinstance(e, dict)
            }
            if family == "file" and not refs & set(self.world.files):
                continue
            counts[family] += 1
        return counts

    def expected_engrams(self) -> Counter[str]:
        """Count the turns expecting each engram.

        :returns: per engram ref, its turns
        """
        return Counter(
            ref for t in self.turns for ref in set(t.refs) if ref in self.world.engrams
        )

    def b3(self, complete: bool) -> Line:
        """B3: no engram over-used, and with ``complete`` the family sizes and spread.

        :param complete: whether the minima are checked too
        :returns: the line
        """
        items = []
        usage = self.expected_engrams()
        cap = self.bar.cap
        items += [
            f"{ref}: expected by {count} turns, cap {cap}"
            for ref, count in sorted(usage.items())
            if count > cap
        ]
        n_engrams, n_turns = len(self.world.engrams), len(self.turns)
        members = self.clustered[0]
        clustered = sum(1 for t in self.turns if members & set(t.refs))
        measure = f"cap={max(usage.values(), default=0)} need<={cap}"
        if complete:
            sizes = self.entries_per_family()
            for family, least in self.bar.minima:
                if sizes[family] < least:
                    items.append(f"{family}: {sizes[family]} entries, need {least}")
            spread = len(usage) / n_engrams if n_engrams else 0.0
            near = clustered / n_turns if n_turns else 0.0
            if spread < self.bar.expected_share:
                items.append(
                    f"engrams expected: {len(usage)}/{n_engrams}, "
                    f"need {self.bar.expected_share:.0%}"
                )
            if near < self.bar.clustered_turn_share:
                items.append(
                    f"turns expecting a clustered engram: {clustered}/{n_turns}, "
                    f"need {self.bar.clustered_turn_share:.0%}"
                )
            measure += (
                f" expected={len(usage)}/{n_engrams} ({spread:.1%}) "
                f"need>={self.bar.expected_share:.0%} clustered turns={clustered}/"
                f"{n_turns} ({near:.1%}) need>={self.bar.clustered_turn_share:.0%} "
                f"families short={sum(1 for i in items if ' entries, need ' in i)}"
            )
        else:
            measure += " (minima not checked; add --complete)"
        return Line("B3", "fails" if items else "holds", measure, items)

    def b4(self) -> Line:
        """B4: no question depends on the real date.

        :returns: the line
        """
        items = []
        for turn in self.turns:
            found = sorted(set(tokens(turn.text)) & FREQUENCY_WORDS)
            if found:
                items.append(f"{turn.id}: holds {', '.join(found)}")
        return Line(
            "B4",
            "fails" if items or not self.turns else "holds",
            f"turns={len(self.turns)} with a relative day={len(items)} need=0",
            items,
        )

    def b5(self) -> Line:
        """B5 (J): each family 95% good and none bad, judged on the final snapshot.

        :returns: the line
        """
        lines = []
        for family in FAMILIES:
            ids = [
                row.id
                for row in self.world.questions + self.world.conversations
                if row.data.get("family") == family
            ]
            if ids:
                lines.append((family, self._judged("B5", ids, final=True)))
        if not lines:
            return Line(
                "B5", "fails", f"good=0/0 need>={self.bar.good_share:.0%} per family"
            )
        statuses = {line.status for _, line in lines}
        status = (
            "fails"
            if "fails" in statuses
            else "stale"
            if "stale" in statuses
            else "holds"
        )
        measure = "; ".join(
            f"{family} {line.measure.split(' fix=')[0].removeprefix('good=')}"
            for family, line in lines
        )
        items = [i for _, line in lines for i in line.items]
        aside = sum(line.set_aside for _, line in lines)
        return Line(
            "B5",
            status,
            f"good per family: {measure} need>={self.bar.good_share:.0%} "
            f"points set aside by a ruling={aside}",
            items,
            aside,
        )

    def b6_bounds(self) -> tuple[int, int, int]:
        """Compute B6's bounds from the current counts of turns.

        ``paraphrase`` has no bound since ruling 9; its rate is only recorded.

        :returns: the least plain turns found, and the least and most of all
            turns found
        """
        totals = Counter(turn.family for turn in self.turns)
        n = len(self.turns)
        return (
            math.ceil(self.bar.plain_found * totals["plain"]),
            math.ceil(self.bar.all_found[0] * n),
            math.floor(self.bar.all_found[1] * n),
        )

    def found_per_family(
        self, turns: list[dict[str, Any]]
    ) -> tuple[Counter[str], Counter[str]]:
        """Count per family the searched turns and those that found an answer.

        :param turns: the record's turns, each with ``id``, ``family`` and ``hits``
        :returns: the turns and the turns found, per family
        """
        expected = {turn.id: set(turn.refs) for turn in self.turns}
        totals: Counter[str] = Counter()
        found: Counter[str] = Counter()
        for turn in turns:
            totals[turn["family"]] += 1
            refs = {hit["ref"] for hit in turn["hits"][:B6_LIMIT]}
            found[turn["family"]] += bool(refs & expected.get(turn["id"], set()))
        return totals, found

    def b6(self, path: Path | None = None) -> Line:
        """B6: the record of the word search holds the bounds.

        The record must be whole and consistent: each current turn once, with
        its current family and at most five hits, each hit's kind matching
        its ref. Any other record fails; one made before an input changed is
        ``stale``, which does not hold either.

        :param path: the record; by default ``build/b6.json`` in the world
        :returns: the line
        """
        path = path or self.world.root / B6_RECORD
        plain_need, low, high = self.b6_bounds()
        need = f"turns={len(self.turns)} need plain>={plain_need} all {low}-{high}"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Line("B6", "fails", f"record=missing at {B6_RECORD} {need}")
        problem = record_problem(record)
        if problem is not None:
            return Line("B6", "fails", f"malformed record: {problem}; {need}")
        settings = settings_problems(record["settings"])
        if settings:
            return Line("B6", "fails", f"other settings: {'; '.join(settings)}; {need}")
        digests = input_digests(self.world.root, self.repo)
        changed = sorted(k for k, v in digests.items() if record["inputs"].get(k) != v)
        recorded = {t["id"]: t for t in record["turns"]}
        if changed or set(recorded) != {t.id for t in self.turns}:
            what = ", ".join(changed) or "the turn ids"
            return Line("B6", "stale", f"the record is older than {what}; {need}")
        other = sorted(t.id for t in self.turns if recorded[t.id]["family"] != t.family)
        if other:
            return Line(
                "B6",
                "fails",
                f"the record gives other families for {', '.join(other)}; {need}",
            )
        found: Counter[str] = Counter()
        totals: Counter[str] = Counter()
        items = []
        for turn in self.turns:
            hits = {hit["ref"] for hit in recorded[turn.id]["hits"]}
            totals[turn.family] += 1
            if hits & set(turn.refs):
                found[turn.family] += 1
            else:
                items.append(f"{turn.id}: not found in the first {B6_LIMIT}")
        n, total = len(self.turns), sum(found.values())
        ok = found["plain"] >= plain_need and low <= total <= high
        return Line(
            "B6",
            "holds" if ok else "fails",
            f"plain={found['plain']}/{totals['plain']} need>={plain_need} "
            f"all={total}/{n} need {low}-{high}",
            items,
        )

    # --- planned, at stage facts -------------------------------------------------

    def planned(self) -> list[Line]:
        """Check the outlines against the A lines, as planned before writing.

        :returns: lines A1, A2, A7, A8, A9 and A10, measured on the outlines
        """
        rows = [row.data for row in self.world.outline_engrams]
        bar, n = self.bar, len(rows)
        spaces = Counter(str(row.get("ref", "")).partition("/")[0] for row in rows)
        files = len(self.world.outline_files)
        ok = (
            n >= bar.engrams
            and spaces["gezin"] >= bar.shared
            and spaces["personal"] > 0
            and files >= bar.files
        )
        lines = [
            Line(
                "A1",
                "holds" if ok else "fails",
                f"planned engrams={n} gezin={spaces['gezin']} "
                f"personal={spaces['personal']} files={files} "
                f"need engrams>={bar.engrams} gezin>={bar.shared} files>={bar.files}",
            )
        ]
        planned_facts = {
            f
            for row in self.world.outline_engrams + self.world.outline_files
            for f in _strs(row.data.get("facts"))
        }
        unplanned = sorted(
            fact_id
            for fact_id, data in self.facts.items()
            if str(data.get("origin", "")).startswith("F-")
            and fact_id not in planned_facts
        )
        lines.append(
            Line(
                "A2",
                "fails" if unplanned else "holds",
                f"planned facts={len(self.facts) - len(unplanned)}/{len(self.facts)}",
                [f"{f}: in no outline" for f in unplanned],
            )
        )
        lines.append(self._planned_a7(rows))
        lines.append(self._planned_a8(rows))
        members, items, small = self._cluster_members(
            rows, lambda row: _strs(row.get("facts"))
        )
        share = len(members) / n if n else 0.0
        lines.append(
            Line(
                "A9",
                "holds" if not items and share >= bar.clustered_share else "fails",
                f"planned clustered={len(members)}/{n} ({share:.1%}) "
                f"need>={bar.clustered_share:.0%}",
                items + small,
            )
        )
        lines.append(self._planned_a10(rows))
        return lines

    def _planned_a7(self, rows: list[dict[str, Any]]) -> Line:
        """A7 as planned: kinds, languages and length bands.

        :param rows: the outline entries of engrams
        :returns: the line
        """
        bar, n = self.bar, len(rows) or 1
        kinds = Counter(row.get("kind") for row in rows)
        languages = Counter(row.get("language") for row in rows)
        lengths = Counter(row.get("length") for row in rows)
        full = [kind for kind in KINDS_ORDER if kinds[kind] >= bar.per_kind]
        nl, en = languages["nl"] / n, languages["en"] / n
        long, short = lengths["long"] / n, lengths["short"] / n
        ok = (
            bool(rows)
            and len(full) >= bar.kinds
            and min(nl, en) >= bar.language_share
            and long >= bar.long_share
            and short >= bar.short_share
        )
        return Line(
            "A7",
            "holds" if ok else "fails",
            f"planned kinds with>={bar.per_kind}: {len(full)} need>={bar.kinds}; "
            f"nl={nl:.1%} en={en:.1%} need>={bar.language_share:.0%}; "
            f"long={long:.1%} short={short:.1%} need>={bar.long_share:.0%}",
        )

    def _planned_a8(self, rows: list[dict[str, Any]]) -> Line:
        """A8 as planned: distinct link targets and engrams without links.

        :param rows: the outline entries of engrams
        :returns: the line
        """
        links = sum(len(set(_strs(row.get("links")))) for row in rows)
        none = sum(1 for row in rows if not _strs(row.get("links")))
        ok = links >= self.bar.planned_links and none >= self.bar.linkless
        return Line(
            "A8",
            "holds" if ok else "fails",
            f"planned links={links} need>={self.bar.planned_links} "
            f"none={none} need>={self.bar.linkless}",
        )

    def _planned_a10(self, rows: list[dict[str, Any]]) -> Line:
        """A10 as planned: replaced pairs and updates, each a real change.

        :param rows: the outline entries of engrams
        :returns: the line
        """
        items = self._supersede_items()
        by_ref = {row.get("ref"): row for row in rows}
        replaced = updated = 0
        for row in rows:
            ref, role = row.get("ref"), row.get("role")
            facts = _strs(row.get("facts"))
            if role in ("replacing", "replaced") and not row.get("cluster"):
                items.append(f"{ref}: {role}, but in no cluster")
            if role == "replacing":
                for old in _strs(row.get("replaces")):
                    theirs = _strs(by_ref.get(old, {}).get("facts"))
                    if by_ref.get(old, {}).get("role") != "replaced":
                        items.append(
                            f"{ref}: replaces {old}, whose role is not replaced"
                        )
                    elif any(
                        self.facts.get(f, {}).get("change") == "replaced"
                        and self.facts[f].get("supersedes") in theirs
                        and self.supersede_problem(f) is None
                        for f in facts
                    ):
                        replaced += 1
                    else:
                        items.append(f"{ref}: replaces {old} without a changed fact")
            changed = any(
                self.facts.get(f, {}).get("change") == "updated"
                and self.facts[f].get("supersedes") in facts
                and self.supersede_problem(f) is None
                for f in facts
            )
            if changed:
                updated += 1
            elif role == "updated":
                items.append(f"{ref}: updated without an updated fact and its old")
            if changed and not row.get("cluster"):
                items.append(f"{ref}: updated in place, but in no cluster")
        ok = not items and replaced >= self.bar.replaced and updated >= self.bar.updated
        return Line(
            "A10",
            "holds" if ok else "fails",
            f"planned replaced={replaced} need>={self.bar.replaced} "
            f"updated={updated} need>={self.bar.updated}",
            items,
        )

    # --- snapshot ----------------------------------------------------------------

    @cached_property
    def snapshot(self) -> dict[str, Any]:
        """Hash the corpus: engrams, files, manifest entries, facts, roster, pairs.

        :returns: ``digest``, the hashes per part, and ``revisions`` per item
            (engrams, files, questions and conversations), which the digest
            leaves out
        """
        root = self.world.root

        def file_hash(name: str) -> str:
            """Hash one file of the world, or nothing when it is missing.

            :param name: the file, relative to the world
            :returns: its sha256
            """
            path = root / name
            return sha256(path.read_bytes() if path.is_file() else b"")

        corpus = {
            "engrams": {
                ref: sha256((root / e.source).read_bytes())
                for ref, e in sorted(self.world.engrams.items())
            },
            "files": {
                ref: sha256(item.data) for ref, item in sorted(self.world.files.items())
            },
            "manifest": {
                ref: sha256(canonical(data))
                for ref, data in sorted(self.entries.items())
            },
            "facts": {
                fact_id: sha256(canonical(data))
                for fact_id, data in sorted(self.facts.items())
            },
            "roster": file_hash("roster.toml"),
            "pairs": file_hash("links/pairs.toml"),
        }
        ids = (
            list(self.world.engrams)
            + list(self.world.files)
            + [row.id for row in self.world.questions + self.world.conversations]
        )
        return {
            "digest": sha256(canonical(corpus)),
            **corpus,
            "revisions": {i: self.revision(i) for i in sorted(ids)},
        }


def record_problem(record: object) -> str | None:
    """Say what is wrong with the shape of a B6 record.

    :param record: the parsed ``build/b6.json``
    :returns: what is wrong, or None
    """
    if not isinstance(record, dict):
        return "not a JSON object"
    for key, kind in (("inputs", dict), ("settings", dict), ("turns", list)):
        if not isinstance(record.get(key), kind):
            return f"{key} is missing or of the wrong kind"
    seen: set[str] = set()
    for turn in record["turns"]:
        if (
            not isinstance(turn, dict)
            or not isinstance(turn.get("id"), str)
            or not isinstance(turn.get("family"), str)
            or not isinstance(turn.get("hits"), list)
        ):
            return "a turn needs id, family and hits"
        if turn["id"] in seen:
            return f"turn {turn['id']} occurs twice"
        seen.add(turn["id"])
        if len(turn["hits"]) > B6_LIMIT:
            return f"turn {turn['id']} has more than {B6_LIMIT} hits"
        for hit in turn["hits"]:
            if (
                not isinstance(hit, dict)
                or hit.get("kind") not in ("engram", "file")
                or not isinstance(hit.get("ref"), str)
            ):
                return f"turn {turn['id']}: a hit is {{kind, ref}}"
            if (hit["kind"] == "file") != ("/file/" in hit["ref"]):
                real = "a file" if "/file/" in hit["ref"] else "an engram"
                return (
                    f"turn {turn['id']}: hit {hit['ref']!r} is marked "
                    f"{hit['kind']}, but it is {real}"
                )
    return None


def settings_problems(settings: dict[str, Any]) -> list[str]:
    """Compare a B6 record's settings with the pinned ones.

    :param settings: the record's ``settings``
    :returns: one line per setting that differs
    """
    problems = []
    if settings.get("call") != B6_CALL:
        problems.append(f"call is {settings.get('call')!r}")
    for key, wanted in B6_SETTINGS.items():
        if settings.get(key) != wanted or type(settings.get(key)) is not type(wanted):
            problems.append(f"{key}={settings.get(key)!r}, need {wanted!r}")
    most = settings.get("REEF_SEARCH_MAX_RESULTS")
    if not isinstance(most, int) or isinstance(most, bool) or most < B6_LIMIT:
        problems.append(f"REEF_SEARCH_MAX_RESULTS={most!r}, need {B6_LIMIT} or more")
    if settings.get("effective_limit") != B6_LIMIT:
        problems.append(
            f"effective_limit={settings.get('effective_limit')!r}, need {B6_LIMIT}"
        )
    return problems


# --- validate ----------------------------------------------------------------------


def validate(
    world: World,
    stage: str | None = None,
    *,
    complete: bool | None = None,
    bar: Bar = BAR,
    repo: Path | None = None,
) -> list[Line]:
    """Check a world at a stage, one line per criterion.

    ``roster`` checks the form only. ``facts`` adds A6 and the outline's
    plan against A1, A2, A7, A8, A9 and A10. ``world`` checks every A line on
    the written engrams and files. ``questions`` adds B1 to B5; B3's minima
    only with ``complete``. Without a stage, everything is checked, minima
    and B6 included.

    :param world: the world, from ``world_schema.load_world``
    :param stage: one of ``world_schema.STAGES``, or None for everything
    :param complete: whether B3's minima are checked; by default only
        without a stage
    :param bar: the numbers each criterion needs
    :param repo: the repository root, for B6
    :returns: the lines, in criterion order
    :raises ValueError: for an unknown stage
    """
    if stage is not None and stage not in STAGES:
        raise ValueError(f"stage must be one of {', '.join(STAGES)}")
    complete = stage is None if complete is None else complete
    checks = Checks(world, bar, repo)
    level = STAGES.index(stage) if stage else len(STAGES)
    lines = [_guarded("schema", lambda: checks.schema(stage))]
    if level == STAGES.index("facts"):
        try:
            planned = {line.id: line for line in checks.planned()}
        except Exception as error:  # noqa: BLE001 - any fault in the input
            planned = {
                key: _stopped(key, error)
                for key in ("A1", "A2", "A7", "A8", "A9", "A10")
            }
        lines += [planned["A1"], planned["A2"], _guarded("A6", checks.a6)]
        lines += [planned[i] for i in ("A7", "A8", "A9", "A10")]
    if level >= STAGES.index("world"):
        for key in ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "A10", "A11"):
            lines.append(_guarded(key, getattr(checks, key.lower())))
    if level >= STAGES.index("questions"):
        lines += [
            _guarded("B1", checks.b1),
            _guarded("B2", checks.b2),
            _guarded("B3", lambda: checks.b3(complete)),
            _guarded("B4", checks.b4),
            _guarded("B5", checks.b5),
        ]
    if stage is None:
        lines.append(_guarded("B6", checks.b6))
    return lines


def _stopped(criterion: str, error: Exception) -> Line:
    """Turn a check that stopped on malformed input into a failing line.

    :param criterion: the criterion
    :param error: what stopped it
    :returns: the line
    """
    return Line(
        criterion,
        "fails",
        f"checked=0 need a well-formed world (stopped: {type(error).__name__}: "
        f"{error}); see the schema line",
    )


def _guarded(criterion: str, check) -> Line:
    """Run one check; malformed input fails its line instead of stopping all.

    :param criterion: the criterion
    :param check: gives the line
    :returns: the line
    """
    try:
        return check()
    except Exception as error:  # noqa: BLE001 - any fault in the input
        return _stopped(criterion, error)


# --- stats -------------------------------------------------------------------------


def domain_of(ref: str) -> str:
    """Give the domain of an engram from its folder.

    :param ref: the engram's ref
    :returns: the domain, or the folder when it is no domain folder
    """
    folder = ref.split("/")[1] if ref.count("/") >= 2 else ""
    names = {v: k for k, v in world_schema.FOLDERS.items()}
    return names.get(folder, folder)


def _share(part: int, whole: int) -> str:
    """Write a part of a whole as a percentage.

    :param part: the part
    :param whole: the whole
    :returns: such as ``12.5%``
    """
    return f"{part / whole:.1%}" if whole else "-"


def stats_lines(checks: Checks) -> list[str]:
    """Count the world: engrams, kinds, languages, lengths, links, facts, questions.

    :param checks: the checks of the world
    :returns: the lines to print
    """
    world = checks.world
    refs = list(world.engrams)
    n = len(refs)
    spaces = Counter(world.engrams[r].space for r in refs)
    kinds = Counter(checks.entries.get(r, {}).get("kind") for r in refs)
    languages = Counter(checks.language(r) for r in refs)
    lengths = [checks.words(r) for r in refs]
    links = [len(checks.links[r]) for r in refs]
    replaced, updated, _ = checks.changes
    members = checks.clustered[0]
    clusters = Counter(
        row.data.get("cluster")
        for row in world.manifest_engrams
        if row.data.get("cluster")
    )
    lines = [
        f"engrams {n}: " + ", ".join(f"{s} {spaces[s]}" for s in world_schema.SPACES),
        f"files {len(world.files)}: "
        + ", ".join(
            f"{k} {v}"
            for k, v in sorted(
                Counter(
                    f.filename.rpartition(".")[2] for f in world.files.values()
                ).items()
            )
        ),
        "domains: "
        + ", ".join(
            f"{d} {c}" for d, c in sorted(Counter(map(domain_of, refs)).items())
        ),
        "kinds: " + ", ".join(f"{k} {kinds[k]}" for k in KINDS_ORDER),
        "languages: "
        + ", ".join(
            f"{lang} {languages[lang]} ({_share(languages[lang], n)})"
            for lang in world_schema.LANGUAGES
        ),
    ]
    if lengths:
        lines.append(
            f"words: median {statistics.median(lengths):g}, "
            f"over {BAR.long_words} {sum(w > BAR.long_words for w in lengths)}, "
            f"under {BAR.short_words} {sum(w < BAR.short_words for w in lengths)}, "
            f"150-300 {sum(150 <= w <= 300 for w in lengths)}"
        )
        lines.append(f"links: average {sum(links) / n:.2f}, none {links.count(0)}")
    lines += [
        f"clusters {len(clusters)}: "
        + ", ".join(f"{c} {k}" for c, k in sorted(clusters.items())),
        f"clustered (A9) {len(members)} ({_share(len(members), n)})",
        (
            f"replaced pairs {len(replaced)}, engrams updated in place "
            f"{len({r for r, _ in updated})}"
        ),
        f"facts {len(checks.facts)}: "
        + ", ".join(
            f"{d} {c}"
            for d, c in sorted(
                Counter(f.get("domain") for f in checks.facts.values()).items(),
                key=lambda x: str(x[0]),
            )
        ),
        f"plans {sum(1 for f in checks.facts.values() if f.get('plan'))}",
        (
            f"roster {len(world.roster)}, events {len(world.events)}, "
            f"pairs {len(world.pairs)}, slots {len(world.slots)}, "
            f"drafts {len(world.drafts)}"
        ),
    ]
    sizes = checks.entries_per_family()
    turns = Counter(t.family for t in checks.turns)
    lines.append(
        f"questions {sum(sizes.values())} entries, {len(checks.turns)} turns: "
        + ", ".join(f"{f} {sizes[f]}/{turns[f]}" for f in FAMILIES)
    )
    lines.append(b6_rates_line(checks))
    return lines


def b6_rates_line(checks: Checks) -> str:
    """Give the share of turns found per family, from the B6 record.

    :param checks: the checks of the world
    :returns: one line; it says so when there is no usable record
    """
    try:
        record = json.loads((checks.world.root / B6_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"B6 found per family: no record at {B6_RECORD}"
    if (problem := record_problem(record)) is not None:
        return f"B6 found per family: malformed record ({problem})"
    totals, found = checks.found_per_family(record["turns"])
    rates = ", ".join(
        f"{f} {found[f]}/{totals[f]} ({_share(found[f], totals[f])})" for f in FAMILIES
    )
    return f"B6 found per family (B6 {checks.b6().status}): {rates}"


def usage_lines(checks: Checks) -> list[str]:
    """Print the ledger: slots, turns per engram, and B3's deficits.

    :param checks: the checks of the world
    :returns: the lines to print
    """
    world = checks.world
    planned: Counter[str] = Counter()
    slots: Counter[str] = Counter()
    for row in world.slots:
        slots[str(row.data.get("family"))] += 1
        parts = (
            row.data.get("turn")
            if isinstance(row.data.get("turn"), list)
            else [row.data]
        )
        for part in parts:
            if isinstance(part, dict):
                planned.update(set(_strs(part.get("expect"))))
    for data in checks.pairs.values():
        planned.update({str(data.get("source")), str(data.get("card"))})
    written = checks.expected_engrams()
    sizes = checks.entries_per_family()
    n_turns = len(checks.turns)
    lines = ["family: slots, written, need"]
    for family, least in checks.bar.minima:
        count = slots[family] + (len(checks.pairs) if family == "linked" else 0)
        short = max(0, least - sizes[family])
        lines.append(
            f"  {family}: {count}, {sizes[family]}, {least}"
            + (f"  deficit {short}" if short else "")
        )
    distinct = math.ceil(LEDGER_DISTINCT * n_turns / LEDGER_TURNS)
    clustered_need = math.ceil(LEDGER_CLUSTERED * n_turns / LEDGER_TURNS)
    members = checks.clustered[0]
    clustered = sum(1 for t in checks.turns if members & set(t.refs))
    b3_distinct = math.ceil(checks.bar.expected_share * len(world.engrams))
    b3_clustered = math.ceil(checks.bar.clustered_turn_share * n_turns)

    def need(have: int, wanted: int, label: str) -> str:
        """Write one need, with its deficit when short.

        :param have: what there is
        :param wanted: what is needed
        :param label: what it is
        :returns: the line
        """
        short = f"  deficit {wanted - have}" if have < wanted else ""
        return f"{label} {have}, need {wanted}{short}"

    lines += [
        "B3 as measured now:",
        need(
            len(written),
            b3_distinct,
            f"  distinct expected engrams (half of {len(world.engrams)})",
        ),
        need(
            clustered,
            b3_clustered,
            f"  turns expecting a clustered engram (40% of {n_turns})",
        ),
        f"plan's ledger, scaled to {n_turns} turns:",
        need(len(written), distinct, "  distinct expected engrams"),
        need(clustered, clustered_need, "  turns expecting a clustered engram"),
    ]
    over = [
        f"  {ref}: written {written[ref]}, planned {planned[ref]}"
        for ref in sorted(set(written) | set(planned))
        if written[ref] > checks.bar.cap or planned[ref] > checks.bar.cap - 1
    ]
    lines.append(f"over the cap ({checks.bar.cap} written, 3 planned): {len(over)}")
    lines += over
    unused = len(set(world.engrams) - set(written) - set(planned))
    lines.append(f"engrams neither planned nor written: {unused}")
    return lines


def unit_items(checks: Checks, unit: str) -> dict[str, str]:
    """Gather the material of one unit for a review sitting.

    :param checks: the checks of the world
    :param unit: such as ``E-house-a``, ``R1``, ``L0`` or ``plain-a``
    :returns: per file or item, its text
    """
    world, root = checks.world, checks.world.root
    material: dict[str, str] = {}

    def add(name: str) -> None:
        """Add one file of the world, when it is there.

        :param name: the file, relative to the world
        """
        path = root / name
        if path.is_file():
            material[name] = path.read_text(encoding="utf-8", errors="replace")

    def add_item(ref: str) -> None:
        """Add an engram's or file's text.

        :param ref: its ref
        """
        if ref in world.engrams:
            add(world.engrams[ref].source)
        elif ref in world.files:
            material[ref] = "\n".join(checks.pages.get(ref, []))

    if unit == "R1":
        add("roster.toml")
        add("timeline.toml")
    elif unit == "L0":
        add("links/pairs.toml")
    for folder in ("facts", "outline", "manifest", "slots", "drafts", "questions"):
        add(f"{folder}/{unit}.toml")
    for row in world.manifest_engrams + world.manifest_files:
        if row.unit == unit:
            add_item(row.id)
    for turn in checks.turns:
        if Path(turn.source).stem == unit:
            for ref in turn.refs + _strs(turn.data.get("near")):
                add_item(ref)
    return material


def words_lines(checks: Checks, units: list[str]) -> list[str]:
    """Count the words of material of the units in one review sitting.

    :param checks: the checks of the world
    :param units: the units of the sitting
    :returns: the lines to print
    """
    material: dict[str, str] = {}
    lines = []
    for unit in units:
        mine = unit_items(checks, unit)
        lines.append(
            f"{unit}: {sum(len(t.split()) for t in mine.values())} words "
            f"in {len(mine)} files"
        )
        material |= mine
    total = sum(len(t.split()) for t in material.values())
    verdict = "over" if total > SITTING_WORDS else "within"
    lines.append(f"sitting: {total} words, {verdict} {SITTING_WORDS}")
    return lines


def write_snapshot(checks: Checks) -> Path:
    """Write ``reviews/snapshots/<digest>.json``.

    :param checks: the checks of the world
    :returns: the file written
    """
    snapshot = checks.snapshot
    path = checks.world.root / "reviews" / "snapshots" / f"{snapshot['digest']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    return path


def read_snapshot(root: Path, name: str) -> dict[str, Any]:
    """Read a snapshot by its path or its digest.

    :param root: the world folder
    :param name: a path, or a digest under ``reviews/snapshots/``
    :returns: the snapshot
    :raises FileNotFoundError: when there is none
    """
    path = Path(name)
    if not path.is_file():
        path = root / "reviews" / "snapshots" / f"{name.removesuffix('.json')}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """List every part that changed between two snapshots.

    :param old: the older snapshot
    :param new: the newer snapshot
    :returns: one line per change: ``changed``, ``added`` or ``removed`` and
        the part
    """
    lines = []
    for part in ("engrams", "files", "manifest", "facts"):
        before, after = old.get(part, {}), new.get(part, {})
        for key in sorted(before.keys() | after.keys()):
            if key not in before:
                lines.append(f"added {part} {key}")
            elif key not in after:
                lines.append(f"removed {part} {key}")
            elif before[key] != after[key]:
                lines.append(f"changed {part} {key}")
    for part in ("roster", "pairs"):
        if old.get(part) != new.get(part):
            lines.append(f"changed {part}")
    return lines


def watch_lines(checks: Checks) -> list[str]:
    """Hint which question records may need an early recheck.

    A hint is a question whose latest record has an older snapshot, and an
    engram or file changed since that shares words, names or role terms with
    it. Hints decide nothing.

    :param checks: the checks of the world
    :returns: the lines to print
    """
    current = checks.snapshot
    root = checks.world.root
    names = [
        squash(text)
        for data in checks.roster.values()
        for text in [data.get("name"), *_strs(data.get("aliases"))]
        if isinstance(text, str) and text.split()
    ]
    terms = [t for data in checks.pairs.values() for t in _strs(data.get("role_terms"))]
    lines = []
    for row in checks.world.questions + checks.world.conversations:
        found = checks.records.get(row.id)
        if found is None:
            continue
        snapshot = found[0].get("snapshot")
        if snapshot == current["digest"]:
            continue
        try:
            old = read_snapshot(root, str(snapshot))
        except (OSError, ValueError):
            lines.append(f"{row.id}: snapshot {str(snapshot)[:12]} not found")
            continue
        changed = {
            line.split(" ", 2)[2]
            for line in snapshot_changes(old, current)
            if line.split(" ")[1] in ("engrams", "files", "manifest")
        }
        text = " ".join(t.text for t in checks.turns if t.entry == row.id)
        mine = distinctive(text)
        for ref in sorted(changed):
            texts = " ".join(checks.texts(ref))
            why = sorted(shared_tokens(mine, distinctive(texts)))
            why += [n for n in names if _has_phrase(n, text) and _has_phrase(n, texts)]
            why += [
                t
                for t in terms
                if _has_phrase(t, text, ignore_case=True)
                and _has_phrase(t, texts, ignore_case=True)
            ]
            if why:
                lines.append(f"{row.id}: {ref} shares {', '.join(dict.fromkeys(why))}")
    return lines


# --- find --------------------------------------------------------------------------


def find_lines(checks: Checks, words: list[str]) -> list[str]:
    """List every item, path, title, alias and file holding all the words.

    Words match as tokens do: equal, or one the start of the other when the
    shorter has four or more letters. Case does not count.

    :param checks: the checks of the world
    :param words: the words searched for
    :returns: one line per place found
    """
    wanted = [t for w in words for t in tokens(w)]

    def holds(text: str) -> bool:
        """Tell whether a text holds every word.

        :param text: the text
        :returns: whether it does
        """
        have = set(tokens(text))
        return all(any(tokens_match(w, h) for h in have) for w in wanted)

    world = checks.world
    lines = []
    for ref, engram in sorted(world.engrams.items()):
        for where, text in (
            ("path", ref),
            ("title", engram.title),
            ("body", engram.text),
        ):
            if holds(text):
                lines.append(f"engram {ref}: {where}")
    for ref in sorted(world.files):
        entry = checks.entries.get(ref, {})
        for where, text in (
            ("name", ref),
            ("description", str(entry.get("description", ""))),
            ("text", "\n".join(checks.pages.get(ref, []))),
        ):
            if holds(text):
                lines.append(f"file {ref}: {where}")
    for row in world.roster:
        for where in ("name", "aliases", "roles", "address"):
            value = row.data.get(where)
            texts = _strs(value) if isinstance(value, list) else [str(value or "")]
            if any(holds(t) for t in texts):
                lines.append(f"roster {row.id}: {where}")
    for row in world.words:
        if holds(str(row.data.get("text", ""))):
            lines.append(f"word {row.data.get('text')}")
    for data in checks.pairs.values():
        if any(holds(t) for t in _strs(data.get("role_terms"))):
            lines.append(f"pair {data.get('id')}: role_terms")
    return lines


# --- export ------------------------------------------------------------------------

BUILD = Path("build")
"""Where ``export`` writes by default, inside the world folder. Git ignores it."""


def file_key(digest: str, filename: str) -> str:
    """Give the object key a world file is stored under.

    The key holds the first 12 characters of the export's digest, so two
    loads of different worlds never share a key.

    :param digest: the export's digest
    :param filename: the file's name
    :returns: ``world-<digest 12>/<filename>``
    """
    return f"world-{digest[:12]}/{filename}"


def _inner(ref: str, space: str) -> str:
    """Write a ref as Reef writes a link from inside a space.

    :param ref: ``<space>/<path>``
    :param space: the space the link is written in
    :returns: the path for a ref in that space, else ``<space>:<path>``
    """
    target_space, _, path = ref.partition("/")
    return path if target_space == space else f"{target_space}:{path}"


def _expected(world: World, digest: str, refs: list[str]) -> list[str]:
    """Write expected items as the measuring scripts read them.

    :param world: the world
    :param digest: the export's digest
    :param refs: engram and file refs
    :returns: an engram as its ref, a file as ``<space>/file/<key>``
    """
    expected = []
    for ref in refs:
        if (item := world.files.get(ref)) is not None:
            expected.append(f"{item.space}/file/{file_key(digest, item.filename)}")
        else:
            expected.append(ref)
    return expected


def export_world(world: World) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Write a world in the two formats Reef's scripts read.

    The engrams and files come in path order per space; the loader puts them
    in date order. An engram's body leaves its relation block out: the block
    is given as ``relations``. The digest is the sha256 of the spaces as
    canonical JSON, so equal content gives an equal digest.

    :param world: the world, from ``world_schema.load_world``
    :returns: ``export.json`` and ``questions.json``, as parsed JSON
    :raises ValueError: when an engram or file has no manifest entry with a
        date, or a file names no engram it is attached to
    """
    checks = Checks(world)
    missing = [
        ref
        for ref in list(world.engrams) + list(world.files)
        if not is_day(checks.entries.get(ref, {}).get("date"))
    ]
    for ref in world.files:
        attached = checks.entries.get(ref, {}).get("attached_to")
        if not isinstance(attached, str) or attached not in world.engrams:
            missing.append(f"{ref} (attached_to)")
    if missing:
        raise ValueError(
            "no manifest entry with a date for: " + ", ".join(sorted(missing))
        )
    spaces = []
    for alias in world_schema.SPACES:
        engrams = [
            {
                "path": engram.path,
                "title": engram.title,
                "tags": list(engram.tags),
                "date": checks.entries[ref]["date"].isoformat(),
                "body": engram.text,
                "relations": (
                    {"replaces": [_inner(r, alias) for r in engram.replaces]}
                    if engram.replaces
                    else {}
                ),
            }
            for ref, engram in sorted(world.engrams.items())
            if engram.space == alias
        ]
        files = [
            {
                "filename": item.filename,
                "description": checks.entries[ref].get("description", ""),
                "date": checks.entries[ref]["date"].isoformat(),
                "text": item.data.decode("utf-8"),
                "attached_to": _inner(checks.entries[ref]["attached_to"], alias),
            }
            for ref, item in sorted(world.files.items())
            if item.space == alias
        ]
        spaces.append({"alias": alias, "engrams": engrams, "files": files})
    digest = sha256(canonical(spaces))
    export = {
        "format": world_schema.EXPORT_FORMAT,
        "schema_version": world_schema.EXPORT_VERSION,
        "digest": digest,
        "spaces": spaces,
    }
    questions = []
    for turn in sorted(checks.turns, key=lambda t: t.id):
        entry: dict[str, Any] = {
            "id": turn.id,
            "text": turn.text,
            "expected": _expected(world, digest, turn.refs),
            "kind": turn.family,
        }
        if any(ref in world.files for ref in turn.refs):
            entry["answer"] = str(turn.data.get("check", ""))
        questions.append(entry)
    return export, questions


def export_sets(world: World, digest: str) -> list[dict[str, Any]]:
    """Write the questions as sets and sessions (ruling 18).

    A single question becomes ``{"id", "text", "expected", "answer",
    "set"}``, with ``set`` its family and ``answer`` its check phrase. A
    conversation becomes ``{"session": [...]}``, its turns in order. A
    ``linked`` question expects only the item its check phrase stands in;
    every other question expects what ``questions.json`` gives it. Items
    come in the order of their question's or conversation's id.

    :param world: the world, from ``world_schema.load_world``
    :param digest: the export's digest, for the keys of files
    :returns: ``recall_sets.json``, as parsed JSON
    :raises ValueError: when the check phrase of a linked question stands in
        none or more than one of its expected items
    """
    checks = Checks(world)
    entries: dict[str, list[Turn]] = defaultdict(list)
    for turn in checks.turns:
        entries[turn.entry].append(turn)
    wrong = []
    items: list[dict[str, Any]] = []
    for entry_id in sorted(entries):
        questions = []
        for turn in sorted(entries[entry_id], key=lambda t: t.number or 0):
            check = turn.data.get("check")
            refs = turn.refs
            if turn.family == "linked":
                refs = [
                    ref
                    for ref in refs
                    if isinstance(check, str) and checks.holds_phrase(ref, check)
                ]
                if len(refs) != 1:
                    wrong.append(turn.id)
            question: dict[str, Any] = {
                "id": turn.id,
                "text": turn.text,
                "expected": _expected(world, digest, refs),
            }
            if isinstance(check, str) and check:
                question["answer"] = check
            question["set"] = turn.family
            questions.append(question)
        if entries[entry_id][0].number is not None:
            items.append({"session": questions})
        else:
            items.append(questions[0])
    if wrong:
        raise ValueError(
            "the check phrase stands in not exactly one expected item of: "
            + ", ".join(wrong)
        )
    return items


def write_export(world: World, out: Path) -> tuple[Path, ...]:
    """Write ``export.json``, ``questions.json`` and ``recall_sets.json``.

    :param world: the world
    :param out: the folder; made when it is missing
    :returns: the paths of the three files
    :raises ValueError: as :func:`export_world` and :func:`export_sets` do
    """
    export, questions = export_world(world)
    sets = export_sets(world, export["digest"])
    out.mkdir(parents=True, exist_ok=True)
    paths = (out / "export.json", out / "questions.json", out / "recall_sets.json")
    for path, data in zip(paths, (export, questions, sets), strict=True):
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return paths


# --- command line ------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    """Build the command line.

    :returns: the parser
    """
    parser = argparse.ArgumentParser(
        prog="world.py", description="Check, count and search the eval world."
    )
    parser.add_argument(
        "--world", type=Path, default=WORLD, help="the world folder (eval/world)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="check every machine-checked line")
    check.add_argument("--stage", choices=STAGES, help="check only what exists by then")
    check.add_argument(
        "--complete", action="store_true", help="at --stage questions, add B3's minima"
    )
    check.add_argument("--items", action="store_true", help="also list failing items")
    stats = commands.add_parser("stats", help="counts and spreads")
    stats.add_argument(
        "--usage", action="store_true", help="the ledger and B3 deficits"
    )
    stats.add_argument("--words", nargs="+", metavar="UNIT", help="a sitting's size")
    stats.add_argument("--snapshot", action="store_true", help="write a snapshot")
    stats.add_argument("--diff", nargs=2, metavar=("OLD", "NEW"), help="two snapshots")
    stats.add_argument("--watch", action="store_true", help="records to recheck early")
    find = commands.add_parser("find", help="every place that holds the words")
    find.add_argument("words", nargs="+")
    export = commands.add_parser("export", help="write the world for Reef's scripts")
    export.add_argument(
        "--out", type=Path, help="the folder to write in (default: build/ in the world)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command.

    :param argv: the arguments, without the program's name
    :returns: the exit code: 0 when ``validate`` holds on every line
    """
    args = _parser().parse_args(argv)
    world = load_world(args.world)
    if args.command == "validate":
        lines = validate(
            world, args.stage, complete=args.complete or args.stage is None
        )
        for line in lines:
            print(line)
            if args.items and line.status != "holds":
                for item in line.items:
                    print(f"  {item}")
        return 0 if all(line.status == "holds" for line in lines) else 1
    if args.command == "export":
        try:
            paths = write_export(world, args.out or args.world / BUILD)
        except ValueError as error:
            print(f"cannot export: {error}", file=sys.stderr)
            return 1
        for path in paths:
            print(f"wrote {path}")
        return 0
    checks = Checks(world)
    if args.command == "find":
        for line in find_lines(checks, args.words):
            print(line)
        return 0
    if args.diff:
        old = read_snapshot(args.world, args.diff[0])
        new = read_snapshot(args.world, args.diff[1])
        for line in snapshot_changes(old, new):
            print(line)
        return 0
    if args.snapshot:
        print(f"snapshot {write_snapshot(checks).relative_to(args.world)}")
    if args.words:
        for line in words_lines(checks, args.words):
            print(line)
    if args.usage:
        for line in usage_lines(checks):
            print(line)
    if args.watch:
        for line in watch_lines(checks) or ["no hints"]:
            print(line)
    if not (args.snapshot or args.words or args.usage or args.watch):
        for line in stats_lines(checks):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
