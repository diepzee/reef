"""Find past calendar references, leaving temporal meaning to the model.

The selector knows Dutch and English calendar expressions. It deliberately
excludes files, dated paths, replaced notes, recap sections, clauses the dream
already labelled, and clauses dated on or before the note was written that
hold no plan wording. It never reads an eval ledger; the same selector runs in
production and in the measuring runner.
"""

import json
import re
from dataclasses import dataclass
from datetime import date
from itertools import zip_longest

from markdown_it import MarkdownIt

from reef.dreams import _GRAMMAR
from reef.indexfields import reference_targets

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
_COMPLETED_ITEM = re.compile(r"\s*(?:[-+*]|\d+[.)])\s+\[[xX]\](?:\s|$)")
"""A checked Markdown task explicitly marks completion, in either language."""
_MARKDOWN = MarkdownIt("commonmark").enable("table")
"""CommonMark with GFM tables: the source of every block's line range."""
_TABLE_DELIMITER = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*$")
"""A table delimiter row with at least two cells, such as ``--- | ---`` or ``- | -``."""
_FRONT_MATTER = ("---", "+++")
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
_EVIDENCE_STOP = (
    set(MONTHS)
    | _GRAMMAR
    | {"planned", "gepland", "scheduled", "after", "before", "nog", "still"}
)
EVIDENCE_CHARS = 400
"""Keep the existing maximum excerpt length; do not extend a truncated quote."""
# Explicit context budgets, not relevance thresholds: roughly 200/600 tokens
# at four UTF-8 bytes/token. Count the whole serialized evidence array,
# including IDs, paths, escaped characters, keys, commas and brackets.
EVIDENCE_BUDGET = 800
REQUEST_EVIDENCE_BUDGET = 2400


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


def _lines(body: str) -> list[str]:
    """Split into lines as the Markdown parser does, keeping line ends.

    Only ``\\r\\n``, ``\\r`` and ``\\n`` end a line; ``str.splitlines``
    would also break on U+2028, form feeds and others, and shift offsets.

    :param body: one note
    :returns: its lines, joined back they give the body exactly
    """
    return re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", body)


def _front_matter(lines: list[str]) -> int:
    """Count the lines of a leading YAML or TOML front matter block.

    A ``---`` or ``+++`` fence counts only when the lines between hold keys
    (``key:`` or ``key =``), so a note opening with a divider is still prose.

    :param lines: the note's lines
    :returns: how many lines it takes, or 0 without one
    """
    if not lines or lines[0].strip() not in _FRONT_MATTER:
        return 0
    for i in range(1, len(lines)):
        if lines[i].strip() == lines[0].strip():
            inner = [line for line in lines[1:i] if line.strip()]
            keyed = inner and re.match(r"\s*[\w.-]+\s*[:=]", inner[0])
            fits = all(re.match(r"\s*[\w.-]+\s*[:=]|\s+\S|- ", line) for line in inner)
            return i + 1 if keyed and fits else 0
    return 0


def _table_lines(lines: list[str]) -> set[int]:
    """Find table lines the parser may read as a list, such as ``- | -``.

    A belt-and-braces guard: a delimiter row with a ``|``, the line before
    it when it holds ``|``, and the following lines holding ``|``.

    :param lines: the note's lines
    :returns: indexes of every line that may belong to a table
    """
    found = set()
    for i, line in enumerate(lines):
        if i and "|" in line and _TABLE_DELIMITER.match(line) and "|" in lines[i - 1]:
            found.update((i - 1, i))
            j = i + 1
            while j < len(lines) and lines[j].strip() and "|" in lines[j]:
                found.add(j)
                j += 1
    return found


def blocks(body: str) -> list[tuple[int, int, str, str]]:
    """Split paragraphs and list items, keeping their exact offsets.

    A CommonMark parser with GFM tables gives the line range of every
    paragraph; a list item's own paragraph includes its marker line, never
    its nested items. Tables, code, HTML blocks and front matter hold no
    paragraph, so they are never selected. A paragraph that is one bold
    line counts as a heading.

    :param body: one note
    :returns: start, end, text and heading for each prose block
    """
    lines = _lines(body)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    skipped = _front_matter(lines)
    tables = _table_lines(lines)
    source = "\n" * skipped + "".join(lines[skipped:])
    tokens = _MARKDOWN.parse(source)
    result = []
    heading = ""
    for i, token in enumerate(tokens):
        if token.type not in {"heading_open", "paragraph_open"} or not token.map:
            continue
        first, last = token.map
        text = body[starts[first] : starts[last]]
        inline = tokens[i + 1].content
        if token.type == "heading_open" or re.fullmatch(r"\*\*[^*]+\*\*", inline):
            heading = inline.strip("#* ")
            continue
        if first < skipped or tables & set(range(first, last)):
            continue
        result.append((starts[first], starts[last], text, heading))
    return result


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


def _shielded(text: str) -> list[tuple[int, int]]:
    """Find spans a label must not split: brackets, inline code and links.

    An unclosed bracket runs to the end of the text.

    :param text: one block
    :returns: start and end of every span
    """
    spans = [m.span() for m in re.finditer(r"(`+).+?\1", text, re.DOTALL)]
    spans += [m.span() for m in re.finditer(r"\[\[.*?\]\]|\[[^\]]*\]\([^)]*\)", text)]
    opened = []
    pairs = {")": "(", "]": "["}
    for i, char in enumerate(text):
        if char in "([":
            opened.append((char, i))
        elif char in pairs and opened and opened[-1][0] == pairs[char]:
            spans.append((opened.pop()[1], i + 1))
    spans += [(i, len(text) + 1) for _, i in opened]
    return spans


def _insertion(text: str, end: int) -> int:
    """Find where a label goes: the end of the sentence holding the date.

    The block is one paragraph or list item with its wrapped lines, so the
    search never leaves it. A full stop after a known abbreviation, a single
    letter (an initial) or before a lowercase word does not end a sentence.
    Without a sentence end, the label goes at the end of the block. It never
    lands inside brackets, inline code or a link; with no safe place, it
    returns -1 and the clause is not selected.

    :param text: one paragraph or list item
    :param end: offset just after the date reference
    :returns: offset in the block, or -1
    """
    spans = _shielded(text)

    def safe(at: int) -> bool:
        """Tell whether an offset lies outside every shielded span.

        :param at: offset in the block
        :returns: whether a label may go there
        """
        return not any(start < at < stop for start, stop in spans)

    for stop in re.finditer(r"[.!?](?=\s|$)", text):
        if stop.start() < end or not safe(stop.start()):
            continue
        if stop.group() == "." and (
            _ABBREVIATION.search(text[: stop.start()])
            or text[stop.end() :].lstrip()[:1].islower()
        ):
            continue
        return stop.start()
    at = len(text.rstrip())
    return at if safe(at) else -1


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
        if _COMPLETED_ITEM.match(text):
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
        insert_at = _insertion(text, anchor)
        if insert_at < 0:
            continue
        selected.append(
            Clause(
                start,
                end,
                text,
                latest,
                written_after=after,
                insert_at=start + insert_at,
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
    :returns: casefolded content words, including short capitalised names
    """
    words = re.findall(r"[^\W\d_]{2,}", _LINK.sub("", text))
    return (
        {w.casefold() for w in words if len(w) >= 3 or w[0].isupper()}
        - _EVIDENCE_STOP
        - _DUTCH
        - _ENGLISH
    )


def outcome_evidence(clause: Clause, notes: list, target) -> list[dict]:
    """Rank candidate outcome excerpts; the request builder applies byte budgets.

    Future wording is never evidence. An unlinked external block must share
    two distinct content terms with the clause; a linked block still needs
    one. Titles alone cannot qualify a block. Own later blocks may refer back
    by pronoun, so identity and position supply their document context.
    Eligibility is not proof of an outcome: the model must judge that.

    :param clause: the elapsed plan
    :param notes: only this space's DreamReader.read results
    :param target: engram being assessed
    :returns: candidate records, including citeable later target blocks
    """
    # DreamReader.read enforces Engram.space_id == its bound space.id before
    # returning these inputs. Do not pretend optional fields enforce scope.
    words = _keywords(clause.text)
    links = set(reference_targets(target.body))
    candidates = []
    for note in notes:
        if note.path.startswith("file/"):
            continue
        own = note.id == target.id
        linked = note.path in links or target.path in reference_targets(note.body)
        for start, _, text, heading in blocks(note.body):
            if own and start < clause.end:
                continue
            if _FUTURE.search(text):
                continue
            recorded = dates(_LINK.sub("", heading + " " + text), note.created_at.year)
            # Original creation time cannot date a later edit to the target.
            # External records without prose dates use their writing date.
            if recorded:
                if max(recorded) < clause.event_date:
                    continue
            elif not own and note.created_at.date() < clause.event_date:
                continue
            terms = _keywords(text)
            # A bare reference supplies no outcome, including in the target.
            if not terms:
                continue
            shared = words & terms
            if not own and len(shared) < (1 if linked else 2):
                continue
            # More distinct clause terms outrank a weak link; links only break
            # ties, so a hub's unrelated blocks cannot consume the budget.
            excerpt = (heading + "\n" + text if heading else text)[:EVIDENCE_CHARS]
            candidates.append(
                (
                    len(shared),
                    own,
                    linked,
                    note.path,
                    start,
                    {
                        "note": str(note.id),
                        "path": note.path,
                        "own": own,
                        "text": excerpt,
                    },
                )
            )
    candidates.sort(key=lambda c: (-c[0], -c[1], -c[2], c[3], c[4]))
    return [record for *_, record in candidates]


def _wire_evidence(records: list[dict]) -> list[dict]:
    """Return exactly the evidence fields sent to the model.

    :param records: internal records with assigned request IDs
    :returns: public IDs, paths and excerpts
    """
    return [{"id": r["id"], "path": r["path"], "text": r["text"]} for r in records]


def _evidence_bytes(records: list[dict]) -> int:
    """Measure the compact UTF-8 JSON array, including record metadata.

    :param records: records being considered for a clause or request
    :returns: bytes of the actual evidence representation
    """
    return len(
        json.dumps(
            _wire_evidence(records), ensure_ascii=False, separators=(",", ":")
        ).encode()
    )


def build_request(
    note,
    clauses: list[Clause],
    evidence: list[list[dict]],
    today: date,
) -> tuple[dict, list[list[dict]]]:
    """Build the model's input, sending each clause and evidence block once.

    Clauses are marked in place in the note, so their text is not repeated.
    Evidence shared by clauses is listed once, under a short id. Serialized
    evidence arrays are bounded per clause and per request. Own excerpts are
    deliberately citeable even though their text also appears in the target.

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
    per_clause = [[] for _ in evidence]
    # Round-robin allocation shares the finite context budget across clauses.
    for rank in zip_longest(*evidence):
        for index, record in enumerate(rank):
            if record is None:
                continue
            key = (record["note"], record["text"])
            proposed = records.get(key) or {**record, "id": f"e{len(records) + 1}"}
            if proposed in per_clause[index]:
                continue
            if _evidence_bytes([*per_clause[index], proposed]) > EVIDENCE_BUDGET:
                continue
            if key not in records:
                if (
                    _evidence_bytes([*records.values(), proposed])
                    > REQUEST_EVIDENCE_BUDGET
                ):
                    continue
                records[key] = proposed
            per_clause[index].append(proposed)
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
        "evidence": _wire_evidence(list(records.values())),
    }
    return request, per_clause
