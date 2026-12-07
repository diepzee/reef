"""Find past calendar references, leaving temporal meaning to the model.

The selector knows Dutch and English calendar expressions. It deliberately
excludes files, dated paths, replaced notes, recap sections, clauses the dream
already labelled, and clauses dated on or before the note was written that
hold no plan wording. It never reads an eval ledger; the same selector runs in
production and in the measuring runner.
"""

import re
from dataclasses import dataclass
from datetime import date

from reef.dreams import _GRAMMAR

MONTHS = {
    name.casefold(): number
    for number, names in enumerate(
        [
            "January januari",
            "February februari",
            "March maart",
            "April april",
            "May mei",
            "June juni",
            "July juli",
            "August augustus",
            "September september",
            "October oktober",
            "November november",
            "December december",
        ],
        1,
    )
    for name in names.split()
}
_MONTH = "|".join(MONTHS)
_MONTH_NUMBER = r"(?:0?[1-9]|1[0-2])"
_DAY_NUMBER = r"(?:0?[1-9]|[12]\d|3[01])"
_PATH_DATE = re.compile(
    rf"(?<!\d)(?:20\d{{2}}[-_/]{_MONTH_NUMBER}(?:[-_/]{_DAY_NUMBER})?|"
    rf"{_DAY_NUMBER}[-_/]{_MONTH_NUMBER}[-_/]20\d{{2}}|"
    rf"(?:{_MONTH})[-_ /]20\d{{2}}|20\d{{2}}[-_ /](?:{_MONTH}))(?!\d)",
    re.IGNORECASE,
)
_DATE = re.compile(
    rf"\b(?:(?P<iso>20\d{{2}}-\d{{2}}-\d{{2}})|"
    rf"(?P<day>\d{{1,2}})\s+(?P<month>{_MONTH})(?:\s+(?P<year>20\d{{2}}))?)\b",
    re.IGNORECASE,
)
_LINK = re.compile(r"\[\[.*?\]\]")
_FUTURE = re.compile(
    r"\b(will|comes|coming|goes live|starts?|planned|scheduled|due|launch|deadline|delivery|pickup|"
    r"away from|on holiday|to be finished|vertrek|verzamelen|begint|beginnen|"
    r"komt|komen|zal|zullen|moet|moeten|gepland|uiterlijk|levering|vieren|"
    r"vervalt|na de garantie|voor die datum|afwezig|gesloten|ondertekening|eerste aflossing|"
    r"missen school|weer aan het werk|nog doen)\b",
    re.IGNORECASE,
)
_RECAP = re.compile(
    r"(?:achteraf|terugblik|verslag|nabeschouwing|na afloop|hoe het ging|"
    r"how it went|afterwards|retrospective|recap|what went (?:well|wrong))",
    re.IGNORECASE,
)
"""Clearly retrospective headings, matched in full; "Results" or "Outcome" are not."""
_LIST_ITEM = re.compile(r"\s*(?:[-*+] |\d+[.)] )")
_FENCE = re.compile(r" {0,3}(?:```|~~~)")
_TABLE_DELIMITER = re.compile(r"\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")
"""A GFM table's delimiter row, such as ``--- | ---``."""
_NUMBERED = re.compile(r"\s*\d+[.)] ")
_ABBREVIATION = re.compile(
    r"(?:\b(?:i\.e|e\.g|o\.a|ca|bv|etc|vs|nr|dr|mr|mrs|ms|zgn|enz)|\b[^\W\d_])$",
    re.IGNORECASE,
)
"""Words before a full stop that does not end a sentence."""
MARKERS = {
    "nl": {
        "planned": " (gepland; uitkomst hier niet vastgelegd)",
        "expired": " (verlopen)",
        "happened": " (gepland; uitkomst: {outcome}, zie [[{path}]])",
        "happened_here": " (gepland; uitkomst: {outcome})",
    },
    "en": {
        "planned": " (planned; outcome not recorded here)",
        "expired": " (expired)",
        "happened": " (planned; outcome: {outcome}, see [[{path}]])",
        "happened_here": " (planned; outcome: {outcome})",
    },
}
"""The labels code inserts after a dated sentence; the model never writes note text."""
_MARKED = re.compile(r"\((?:gepland|planned); |\((?:verlopen|expired)\)")
_DUTCH = frozenset(
    [
        "de",
        "het",
        "een",
        "en",
        "van",
        "niet",
        "op",
        "te",
        "voor",
        "met",
        "zijn",
        "er",
        "dat",
        "die",
        "ook",
        "nog",
        "maar",
        "naar",
        "bij",
        "om",
        "wat",
        "ik",
        "je",
        "aan",
        "uit",
        "wordt",
        "worden",
        "moet",
        "moeten",
        "komt",
        "komen",
        "zal",
        "zullen",
        "wij",
        "ons",
        "onze",
        "tot",
        "na",
        "dan",
        "als",
        "nu",
        "al",
        "geen",
        "wel",
        "deze",
        "dit",
    ]
)
_ENGLISH = frozenset(
    [
        "the",
        "a",
        "an",
        "and",
        "not",
        "on",
        "to",
        "for",
        "with",
        "are",
        "be",
        "there",
        "that",
        "this",
        "also",
        "still",
        "but",
        "at",
        "what",
        "i",
        "you",
        "from",
        "will",
        "must",
        "comes",
        "come",
        "our",
        "us",
        "until",
        "after",
        "then",
        "when",
        "by",
        "now",
        "no",
        "any",
        "it",
        "its",
        "has",
        "have",
    ]
)
_DUTCH_MONTHS = frozenset(
    ["januari", "februari", "maart", "mei", "juni", "juli", "augustus", "oktober"]
)
_ENGLISH_MONTHS = frozenset(
    ["january", "february", "march", "may", "june", "july", "august", "october"]
)
_OUTCOME = re.compile(
    r"\b(completed|finished|delivered|cancelled|canceled|went live|launched|"
    r"released|signed|received|done|afgerond|geleverd|geannuleerd|afgezegd|"
    r"ondertekend|ontvangen|klaar|doorgegaan|verkocht|afgehaald|opgehaald|"
    r"gedaan)\b",
    re.IGNORECASE,
)
_EVIDENCE_STOP = (
    set(MONTHS)
    | _GRAMMAR
    | {"planned", "gepland", "scheduled", "after", "before", "nog", "still"}
)
EVIDENCE_CHARS = 400
"""Most characters of one evidence block sent to the model."""


@dataclass(frozen=True)
class Clause:
    """A candidate span and its latest past calendar lower bound, not an outcome."""

    start: int
    end: int
    text: str
    event_date: date
    written_after: bool = False
    """The note was written on or after this date, so it likely records it."""
    insert_at: int = -1
    """Offset in the note where a label goes: the end of the dated sentence."""


def dates(text: str, year: int | None) -> list[date]:
    """Read explicit dates, using a known note year for omitted years.

    :param text: prose with links removed
    :param year: the note's calendar context, if known
    :returns: valid dates in text order
    """
    result = []
    for match in _DATE.finditer(text):
        try:
            if match["iso"]:
                result.append(date.fromisoformat(match["iso"]))
            elif match["year"] or year:
                result.append(
                    date(
                        int(match["year"] or year),
                        MONTHS[match["month"].casefold()],
                        int(match["day"]),
                    )
                )
        except ValueError:
            continue
    return result


def blocks(body: str) -> list[tuple[int, int, str, str]]:
    """Split paragraphs and list items, keeping their exact offsets.

    Code fences, tables and HTML blocks are left out entirely: a label
    inside them would break them or land on the wrong row. List items may
    start with ``-``, ``*``, ``+`` or a number, at any indent; a numbered
    line only starts an item after a blank line or inside a list, not in
    the middle of a wrapped paragraph.

    :param body: one note
    :returns: start, end, text and heading for each prose block
    """
    lines = body.splitlines(keepends=True)
    table = _table_lines(lines)
    result = []
    heading = ""
    start = 0
    offset = 0
    fenced = html = False
    in_list = False
    previous_blank = True
    for number, line in enumerate(lines):
        fence = not html and bool(_FENCE.match(line))
        # An HTML block runs until a blank line, as in Markdown.
        html = (
            not fenced
            and not fence
            and (
                bool(line.strip()) and (html or bool(re.match(r"\s*<[A-Za-z/!]", line)))
            )
        )
        skip = fence or fenced or html or number in table
        if fence:
            fenced = not fenced
        is_heading = not skip and bool(re.match(r"(?:#{1,6} |\*\*[^*]+\*\*\s*$)", line))
        # A numbered line inside a wrapped paragraph is not a new item.
        item = bool(_LIST_ITEM.match(line)) and (
            not _NUMBERED.match(line) or previous_blank or in_list
        )
        boundary = skip or not line.strip() or is_heading or item
        if item:
            in_list = True
        elif skip or not line.strip() or is_heading:
            in_list = False
        previous_blank = skip or not line.strip() or is_heading
        if boundary and offset > start:
            result.append((start, offset, body[start:offset], heading))
            start = offset
        if is_heading:
            heading = line.strip("#* \n")
        if skip or not line.strip() or is_heading:
            start = offset + len(line)
        offset += len(line)
    if offset > start:
        result.append((start, offset, body[start:offset], heading))
    return result


def _table_lines(lines: list[str]) -> set[int]:
    """Find the lines of GFM tables, with or without leading pipes.

    A table is a header line holding ``|``, a delimiter row such as
    ``--- | ---``, and the following lines holding ``|``. Any line that
    starts with ``|`` counts as a table line too.

    :param lines: the note's lines
    :returns: indexes of every line that belongs to a table
    """
    found = {i for i, line in enumerate(lines) if line.lstrip().startswith("|")}
    for i, line in enumerate(lines):
        if i and "|" in line and _TABLE_DELIMITER.match(line) and "|" in lines[i - 1]:
            found.update((i - 1, i))
            j = i + 1
            while j < len(lines) and lines[j].strip() and "|" in lines[j]:
                found.add(j)
                j += 1
    return found


def _blank(pattern: re.Pattern, text: str) -> str:
    """Replace matches with spaces of the same length, keeping offsets.

    :param pattern: what to hide
    :param text: candidate text
    :returns: text of the same length
    """
    return pattern.sub(lambda m: " " * len(m.group()), text)


def date_spans(
    text: str, year: int | None, written: date | None
) -> list[tuple[int, int, date]]:
    """Find calendar references with their offsets, including partial periods.

    A month or year is represented by its first day: a period intersecting
    the past qualifies for assessment, not automatically for rewriting.
    Standalone month names use the writing year when available. Fully dated
    expressions are hidden before looking for partial periods, so a future
    day does not also qualify through its year alone.

    :param text: candidate text, including calendar references in links
    :param year: event year from the note name, or the writing year
    :param written: original writing date for standalone months
    :returns: start, end and date (or lower bound) of each reference
    """
    result = []
    for match in _DATE.finditer(text):
        found = dates(match.group(), year)
        if found:
            result.append((match.start(), match.end(), found[0]))
    remaining = _blank(_DATE, text)
    numeric = re.compile(r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d{2})\b")
    for match in numeric.finditer(remaining):
        try:
            when = date(int(match[3]), int(match[2]), int(match[1]))
        except ValueError:
            continue
        result.append((match.start(), match.end(), when))
    remaining = _blank(numeric, remaining)
    month_year = re.compile(rf"\b({_MONTH})[ -]+(20\d{{2}})\b", re.IGNORECASE)
    for match in month_year.finditer(remaining):
        when = date(int(match[2]), MONTHS[match[1].casefold()], 1)
        result.append((match.start(), match.end(), when))
    remaining = _blank(month_year, remaining)
    month_context = written.year if written else year
    if month_context:
        result.extend(
            (m.start(), m.end(), date(month_context, MONTHS[m.group().casefold()], 1))
            for m in re.finditer(rf"\b(?:{_MONTH})\b", remaining, re.IGNORECASE)
        )
    result.extend(
        (m.start(), m.end(), date(int(m.group()), 1, 1))
        for m in re.finditer(r"\b20\d{2}\b", remaining)
    )
    return result


def calendar_dates(text: str, year: int | None, written: date | None) -> list[date]:
    """Read every calendar reference as a date, without its offsets.

    :param text: candidate text, including calendar references in links
    :param year: event year from the note name, or the writing year
    :param written: original writing date for standalone months
    :returns: exact dates and lower bounds for partial calendar periods
    """
    return [when for _, _, when in date_spans(text, year, written)]


def _depth(text: str, at: int) -> int:
    """Count parentheses still open at an offset.

    :param text: one block
    :param at: offset
    :returns: how many ``(`` are open there
    """
    depth = 0
    for char in text[:at]:
        depth += char == "("
        depth -= char == ")" and depth > 0
    return depth


def _insertion(text: str, end: int) -> int:
    """Find where a label goes: the end of the sentence holding the date.

    The block is one paragraph or list item, with its soft-wrapped lines but
    without nested items, tables, code or HTML, so the search may cross
    wrapped lines but never leaves it. A full stop after an abbreviation or
    before a lowercase word does not end a sentence. Without a sentence end,
    the label goes at the end of the block. It never lands inside
    parentheses: then it goes before the opening one, unless that is before
    the date, when it goes at the end of the block.

    :param text: one paragraph or list item
    :param end: offset just after the date reference
    :returns: offset in the block
    """
    for link in _LINK.finditer(text):
        if link.start() < end <= link.end():
            end = link.end()
    at = len(text.rstrip())
    for stop in re.finditer(r"[.!?](?=\s|$)", text):
        if stop.start() < end or _depth(text, stop.start()):
            continue
        rest = text[stop.end() :].lstrip()[:1]
        letter = re.search(r"(?<!\w)([^\W\d_])$", text[: stop.start()])
        # "gate A. Lunch": a capital letter, then a capital, ends a sentence.
        initial = bool(letter) and letter[1].isupper() and rest.isupper()
        if stop.group() == "." and (
            (_ABBREVIATION.search(text[: stop.start()]) and not initial)
            or re.match(r"\s+[^\W\d_]", text[stop.end() :])
            and text[stop.end() :].lstrip()[:1].islower()
        ):
            continue
        at = stop.start()
        break
    if _depth(text, at):
        opened = at
        while _depth(text, opened):
            opened = text.rindex("(", 0, opened)
        before = len(text[:opened].rstrip())
        # Never before the date: then the end of the block.
        at = before if before >= end else len(text.rstrip())
    return at


def language(text: str, note: str) -> str:
    """Tell Dutch from English by common words, first in the clause, then the note.

    :param text: the clause
    :param note: the whole note, for a clause too short to tell
    :returns: ``nl`` or ``en``
    """
    note_words = re.findall(r"[^\W\d_]+", _LINK.sub("", note).casefold())
    for words in (
        re.findall(r"[^\W\d_]+", _LINK.sub("", text).casefold()),
        note_words,
    ):
        dutch = sum(w in _DUTCH for w in words)
        english = sum(w in _ENGLISH for w in words)
        if dutch != english:
            return "nl" if dutch > english else "en"
    # No common words decide it: month names, then the Dutch "ij".
    dutch_months = sum(w in _DUTCH_MONTHS for w in note_words)
    english_months = sum(w in _ENGLISH_MONTHS for w in note_words)
    if dutch_months != english_months:
        return "nl" if dutch_months > english_months else "en"
    return "nl" if any("ij" in w for w in note_words) else "en"


def select_clauses(
    path: str,
    title: str,
    body: str,
    today: date,
    *,
    written: date | None = None,
    replaced: bool = False,
) -> list[Clause]:
    """Select past-dated spans outside the hard exclusions and known records.

    Besides files, dated paths and replaced notes, three kinds of span are
    records, not plans: a section under a recap heading and everything
    before it; a span the dream already labelled; and a span dated on or
    before the note was written that holds no plan wording.

    :param path: the note's path, never a stored file
    :param title: its title
    :param body: its complete text
    :param today: the real date, or the measurement's frozen date
    :param written: original writing date for a year omitted from the prose
    :param replaced: whether a newer note replaces this one
    :returns: nonoverlapping candidates, including historical or already fine text
    """
    prose = _LINK.sub("", body)
    if replaced or path.startswith("file/") or _PATH_DATE.search(path):
        return []
    years = re.findall(r"\b20\d{2}\b", path + " " + title)
    year = int(years[0]) if years else written.year if written else None
    if year is None:
        known = dates(prose, None)
        year = max(known).year if known else None
    parts = blocks(body)
    recaps = [start for start, _, _, heading in parts if _RECAP.fullmatch(heading)]
    selected = []
    for start, end, text, heading in parts:
        # A recap records what happened; anything before it is history too.
        if _RECAP.fullmatch(heading) or any(r >= end for r in recaps):
            continue
        # The dream already labelled this clause: never label it twice.
        if _MARKED.search(text):
            continue
        past = [s for s in date_spans(text, year, written) if s[2] < today]
        if not past:
            continue
        latest = max(when for _, _, when in past)
        after = written is not None and latest <= written
        # Written on or after its date, a clause without plan wording is a
        # record of that moment, not a plan.
        if after and not _FUTURE.search(text):
            continue
        anchor = max(e for _, e, when in past if when == latest)
        selected.append(
            Clause(
                start,
                end,
                text,
                latest,
                written_after=after,
                insert_at=start + _insertion(text, anchor),
            )
        )
    return selected


def priority(clauses: list[Clause]) -> int:
    """Rank a note by how many of its clauses use plan wording.

    :param clauses: the note's selected spans
    :returns: the count; higher goes to the model first
    """
    return sum(bool(_FUTURE.search(c.text)) for c in clauses)


def _keywords(text: str) -> set[str]:
    """Pick the words that can tie an outcome to a plan: no dates or grammar.

    :param text: a clause or block
    :returns: casefolded words of four letters or more
    """
    words = re.findall(r"[^\W\d_][\w-]{3,}", _LINK.sub("", text).casefold())
    return set(words) - _EVIDENCE_STOP


def outcome_evidence(clause: Clause, notes: list, target) -> list[dict]:
    """Find same-space statements that record an outcome, not a repeated plan.

    The caller supplies only DreamReader results. Evidence is advisory: a
    happened label still needs the model to name one record, and the outcome
    it quotes may only use that record's words. The target note counts only
    for what it records after the clause.

    :param clause: the expired plan
    :param notes: notes read in this target space
    :param target: note being rewritten
    :returns: at most two short records with their note id and path
    """
    words = _keywords(clause.text)
    evidence = []
    for note in notes:
        # Hard exclusions apply to evidence as well as rewrite targets.
        if note.path.startswith("file/") or _PATH_DATE.search(note.path):
            continue
        own = note.id == target.id
        for start, _, text, _ in blocks(note.body):
            if own and start < clause.end:
                continue
            if not _OUTCOME.search(text) or _FUTURE.search(text):
                continue
            recorded = dates(_LINK.sub("", text), note.created_at.year)
            if not recorded or max(recorded) < clause.event_date:
                continue
            if len(words & _keywords(text)) >= 2:
                evidence.append(
                    {
                        "note": str(note.id),
                        "path": note.path,
                        "own": own,
                        "text": text[:EVIDENCE_CHARS],
                    }
                )
    return evidence[:2]


def build_request(
    note,
    clauses: list[Clause],
    evidence: list[list[dict]],
    today: date,
) -> tuple[dict, list[list[dict]]]:
    """Build the model's input, sending each clause and evidence block once.

    Clauses are marked in place in the note, so their text is not repeated.
    Evidence shared by clauses is listed once, under a short id.

    :param note: the target note, with path, title, body and created_at
    :param clauses: its selected spans
    :param evidence: the evidence found for each clause
    :param today: the real date, or the measurement's frozen date
    :returns: the request, and each clause's evidence with its short id
    """
    marked = note.body
    for i, clause in reversed(list(enumerate(clauses))):
        end = clause.start + len(clause.text.rstrip())
        marked = (
            marked[: clause.start]
            + f"⟦{i}⟧"
            + marked[clause.start : end]
            + f"⟦/{i}⟧"
            + marked[end:]
        )
    records: dict[tuple[str, str], dict] = {}
    per_clause = []
    for found in evidence:
        listed = []
        for record in found:
            key = (record["note"], record["text"])
            if key not in records:
                records[key] = {**record, "id": f"e{len(records) + 1}"}
            listed.append(records[key])
        per_clause.append(listed)
    items = []
    for i, clause in enumerate(clauses):
        item: dict = {"index": i, "date": clause.event_date.isoformat()}
        if clause.written_after:
            item["written_after"] = True
        if per_clause[i]:
            item["evidence"] = [r["id"] for r in per_clause[i]]
        items.append(item)
    request = {
        "today": today.isoformat(),
        "path": note.path,
        "title": note.title,
        "written": note.created_at.date().isoformat(),
        "note": marked,
        "clauses": items,
        "evidence": [
            {"id": r["id"], "path": r["path"], "text": r["text"]}
            for r in records.values()
        ],
    }
    return request, per_clause
