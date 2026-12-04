"""Find past calendar references, leaving temporal meaning to the model.

The selector knows Dutch and English calendar expressions. It deliberately
excludes files, dated paths and replaced notes. It never reads an eval
ledger; the same selector runs in production and in the measuring runner.
"""

import re
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher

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
_OUTCOME = re.compile(
    r"\b(completed|finished|delivered|cancelled|canceled|went live|launched|"
    r"signed|received|afgerond|geleverd|geannuleerd|afgezegd|ondertekend|"
    r"ontvangen|klaar|doorgegaan)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Clause:
    """A candidate span and its latest past calendar lower bound, not an outcome."""

    start: int
    end: int
    text: str
    event_date: date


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

    :param body: one note
    :returns: start, end, text and heading for each prose block
    """
    result = []
    heading = ""
    start = 0
    offset = 0
    for line in body.splitlines(keepends=True):
        is_heading = bool(re.match(r"(?:#{1,6} |\*\*[^*]+\*\*\s*$)", line))
        boundary = (
            not line.strip() or is_heading or bool(re.match(r"(?:- |\d+\. )", line))
        )
        if boundary and offset > start:
            result.append((start, offset, body[start:offset], heading))
            start = offset
        if is_heading:
            heading = line.strip("#* \n")
        if not line.strip() or is_heading:
            start = offset + len(line)
        offset += len(line)
    if offset > start:
        result.append((start, offset, body[start:offset], heading))
    return result


def calendar_dates(text: str, year: int | None, written: date | None) -> list[date]:
    """Include partial calendar periods without deciding what their prose means.

    A month or year is represented by its first day: a period intersecting
    the past qualifies for assessment, not automatically for rewriting.
    Standalone month names use the writing year when available. Fully dated
    expressions are removed before looking for partial periods, so a future
    day does not also qualify through its year alone.

    :param text: candidate text, including calendar references in links
    :param year: event year from the note name, or the writing year
    :param written: original writing date for standalone months
    :returns: exact dates and lower bounds for partial calendar periods
    """
    result = dates(text, year)
    remaining = _DATE.sub(" ", text)
    numeric = re.compile(r"\b(\d{1,2})[-/](\d{1,2})[-/](20\d{2})\b")
    for match in numeric.finditer(remaining):
        try:
            result.append(date(int(match[3]), int(match[2]), int(match[1])))
        except ValueError:
            pass
    remaining = numeric.sub(" ", remaining)
    month_year = re.compile(rf"\b({_MONTH})[ -]+(20\d{{2}})\b", re.IGNORECASE)
    for match in month_year.finditer(remaining):
        result.append(date(int(match[2]), MONTHS[match[1].casefold()], 1))
    remaining = month_year.sub(" ", remaining)
    month_context = written.year if written else year
    if month_context:
        result.extend(
            date(month_context, MONTHS[m.group().casefold()], 1)
            for m in re.finditer(rf"\b(?:{_MONTH})\b", remaining, re.IGNORECASE)
        )
    result.extend(
        date(int(m.group()), 1, 1) for m in re.finditer(r"\b20\d{2}\b", remaining)
    )
    return result


def select_clauses(
    path: str,
    title: str,
    body: str,
    today: date,
    *,
    written: date | None = None,
    replaced: bool = False,
) -> list[Clause]:
    """Select every past-dated span outside the three hard exclusions.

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
    selected = []
    for start, end, text, _ in blocks(body):
        past = [d for d in calendar_dates(text, year, written) if d < today]
        if past:
            selected.append(Clause(start, end, text, max(past)))
    return selected


def only_selected_changed(before: str, after: str, clauses: list[Clause]) -> bool:
    """Refuse edits outside selected spans, including new trailing prose.

    :param before: original note
    :param after: proposed note
    :param clauses: permitted spans
    :returns: whether every changed character belongs to a selected span
    """
    for kind, a, b, _, _ in SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        if kind != "equal" and not any(
            c.start <= a < c.end and b <= c.end for c in clauses
        ):
            return False
    return True


def outcome_evidence(clause: Clause, notes: list, target) -> list[dict]:
    """Find same-space statements that record an outcome, not a repeated plan.

    The caller supplies only DreamReader results. Evidence is advisory: the
    rewrite must retain uncertainty when a matching outcome is not explicit.

    :param clause: the expired plan
    :param notes: notes read in this target space
    :param target: note being rewritten
    :returns: at most three short quoted records with their paths
    """
    stop = set(MONTHS) | {
        "the",
        "and",
        "for",
        "with",
        "from",
        "van",
        "voor",
        "met",
        "het",
        "was",
        "were",
        "planned",
        "gepland",
        "comes",
        "komt",
    }
    words = (
        set(re.findall(r"\b[\w-]{3,}\b", _LINK.sub("", clause.text).casefold())) - stop
    )
    evidence = []
    for note in notes:
        # Hard exclusions apply to evidence as well as rewrite targets.
        if note.path.startswith("file/") or _PATH_DATE.search(note.path):
            continue
        for _, _, text, _ in blocks(note.body):
            if text == clause.text or not _OUTCOME.search(text) or _FUTURE.search(text):
                continue
            recorded = dates(_LINK.sub("", text), note.created_at.year)
            if not recorded or max(recorded) < clause.event_date:
                continue
            overlap = words & set(re.findall(r"\b[\w-]{3,}\b", text.casefold()))
            if len(overlap) >= 2:
                evidence.append(
                    {"id": str(note.id), "path": note.path, "text": text[:2000]}
                )
    return evidence[:3]


def unsupported_outcome(before: str, after: str, evidence: list[dict]) -> bool:
    """Reject new completion claims when no corresponding evidence was supplied.

    This conservative lexical guard complements the facts check; independent
    B2 judging still measures meaning and event identity before deployment.

    :param before: original note
    :param after: proposed note
    :param evidence: outcome records given to the model
    :returns: whether the rewrite introduces an unsupported outcome word
    """
    allowed = {
        m.group().casefold()
        for m in _OUTCOME.finditer(
            before + "\n" + "\n".join(e["text"] for e in evidence)
        )
    }
    return any(m.group().casefold() not in allowed for m in _OUTCOME.finditer(after))
