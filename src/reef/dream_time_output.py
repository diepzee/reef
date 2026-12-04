"""Validate structured time decisions before any text enters the journal."""

import re

from reef.dream_time import Clause, only_selected_changed
from reef.dreams import DreamRefused, missing_facts

_PLANNING_WORDS = {
    "was",
    "were",
    "had",
    "been",
    "planned",
    "scheduled",
    "originally",
    "for",
    "on",
    "the",
    "a",
    "an",
    "to",
    "date",
    "outcome",
    "unknown",
    "stond",
    "stonden",
    "gepland",
    "waren",
    "oorspronkelijk",
    "eerder",
    "voor",
    "op",
    "de",
    "het",
    "een",
    "te",
    "datum",
    "uitkomst",
    "onbekend",
}
_DUTCH = re.compile(
    r"\b(komt|komen|zal|zullen|gepland|moet|moeten|uiterlijk|januari|februari|maart|mei|juni|juli|augustus|oktober)\b",
    re.IGNORECASE,
)


def validate_output(
    body: str, clauses: list[Clause], outcomes: list[list[dict]], output: dict
) -> str:
    """Require a current note and supported status for every edited clause.

    Construct the note from exact original spans, so the model cannot change
    headings or append prose elsewhere. Planned clauses cannot introduce
    content words: this also rejects a fabricated outcome hidden after a plan.

    :param body: original note
    :param clauses: selected spans
    :param outcomes: allowed evidence separately for each clause
    :param output: untrusted structured provider output
    :returns: validated complete note, or the unchanged historical record
    :raises DreamRefused: with a closed output or evidence code
    """
    if (
        not isinstance(output, dict)
        or type(output.get("describes_present")) is not bool
    ):
        raise DreamRefused("model_invalid")
    decisions = output.get("clauses")
    if not isinstance(decisions, list):
        raise DreamRefused("model_invalid")
    if not output["describes_present"]:
        if decisions:
            raise DreamRefused("model_invalid")
        return body
    if len(decisions) != len(clauses):
        raise DreamRefused("model_invalid")
    replacements = []
    for i, (clause, decision) in enumerate(zip(clauses, decisions, strict=True)):
        if (
            not isinstance(decision, dict)
            or type(decision.get("index")) is not int
            or decision["index"] != i
        ):
            raise DreamRefused("model_invalid")
        text = decision.get("text")
        if not isinstance(text, str):
            raise DreamRefused("model_invalid")
        if decision.get("status") == "unchanged":
            if text != clause.text or decision.get("evidence_id") is not None:
                raise DreamRefused("unchanged_clause_edited")
            replacements.append(clause.text)
            continue
        original_words = set(re.findall(r"\w+", clause.text.casefold()))
        allowed = original_words | _PLANNING_WORDS
        if decision.get("status") == "planned":
            pattern = (
                r"\b(?:was|waren|stond|stonden) gepland\b"
                if _DUTCH.search(clause.text)
                else r"\b(?:was|were) (?:planned|scheduled)\b"
            )
            if decision.get("evidence_id") is not None or not re.search(
                pattern, text, re.IGNORECASE
            ):
                raise DreamRefused("unsupported_outcome")
        elif decision.get("status") == "happened":
            record = next(
                (e for e in outcomes[i] if e["id"] == decision.get("evidence_id")), None
            )
            if record is None or f"[[{record['path']}]]" not in text:
                raise DreamRefused("unsupported_outcome")
            allowed |= set(
                re.findall(r"\w+", (record["text"] + record["path"]).casefold())
            )
        else:
            raise DreamRefused("unsupported_outcome")
        if set(re.findall(r"\w+", text.casefold())) - allowed:
            raise DreamRefused("unsupported_outcome")
        replacements.append(text)
    rewritten = body
    for clause, text in reversed(list(zip(clauses, replacements, strict=True))):
        rewritten = rewritten[: clause.start] + text + rewritten[clause.end :]
    if not only_selected_changed(body, rewritten, clauses):
        raise DreamRefused("unselected_change")
    if missing_facts(body, rewritten):
        raise DreamRefused("facts_lost")
    return rewritten
