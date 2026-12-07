"""Validate structured time decisions, then let code write the labels.

The model only says, per clause, whether a passed date is a plan, an
expiry or a recorded outcome. Code inserts a fixed label in the note's
language after the dated sentence, so the model never copies or rewrites
note text and nothing of the original can be lost.
"""

import re

from reef.dream_time import MARKERS, Clause, language
from reef.dreams import _GRAMMAR, DreamRefused, missing_facts

STATUSES = frozenset({"planned", "expired", "happened"})
"""What the model may decide for a clause it lists as stale."""

OUTCOME_LIMIT = 200
"""Most characters of a recorded outcome the model may quote."""

_OUTCOME_WORDS = _GRAMMAR | {
    "op",
    "om",
    "tot",
    "naar",
    "door",
    "ging",
    "gingen",
    "went",
    "ahead",
    "took",
    "place",
    "vond",
    "plaats",
    "happened",
    "gebeurd",
}
"""Function words an outcome may add to the words of its evidence and clause."""


def _words(text: str) -> set[str]:
    """Split into casefolded words, as the outcome check compares them.

    :param text: any text
    :returns: its words
    """
    return set(re.findall(r"\w+", text.casefold()))


def validate_output(
    body: str, clauses: list[Clause], outcomes: list[list[dict]], output: dict
) -> str:
    """Check the model's decisions and build the labelled note in code.

    Only clauses the model lists change; every other clause stays exact.
    A planned or expired clause gets a fixed label. A happened clause also
    gets a short outcome, which may only use words of the clause, of the
    one evidence record it names, and common function words.

    :param body: original note
    :param clauses: selected spans
    :param outcomes: allowed evidence separately for each clause
    :param output: untrusted structured provider output
    :returns: validated complete note, or the unchanged note
    :raises DreamRefused: with a closed code, the clause index and the failed check
    """
    if (
        not isinstance(output, dict)
        or type(output.get("describes_present")) is not bool
        or not isinstance(output.get("changes"), list)
    ):
        raise DreamRefused("model_invalid", check="shape")
    changes = output["changes"]
    if not output["describes_present"]:
        if changes:
            raise DreamRefused("model_invalid", check="record_with_changes")
        return body
    inserts: dict[int, str] = {}
    for change in changes:
        index = change.get("index") if isinstance(change, dict) else None
        if type(index) is not int or not 0 <= index < len(clauses):
            raise DreamRefused("model_invalid", check="index")
        if index in inserts:
            raise DreamRefused("model_invalid", clause=index, check="duplicate")
        status = change.get("status")
        evidence_id = change.get("evidence_id")
        outcome = change.get("outcome")
        if status not in STATUSES:
            raise DreamRefused("model_invalid", clause=index, check="status")
        clause = clauses[index]
        labels = MARKERS[language(clause.text, body)]
        if status != "happened":
            if evidence_id is not None or outcome:
                raise DreamRefused(
                    "unsupported_outcome", clause=index, check="outcome_without_status"
                )
            inserts[index] = labels[status]
            continue
        record = next((e for e in outcomes[index] if e["id"] == evidence_id), None)
        if record is None:
            raise DreamRefused(
                "unsupported_outcome", clause=index, check="evidence_unknown"
            )
        if (
            not isinstance(outcome, str)
            or not outcome.strip()
            or len(outcome) > OUTCOME_LIMIT
            or re.search(r"[\n()\[\]]", outcome)
        ):
            raise DreamRefused("model_invalid", clause=index, check="outcome_shape")
        allowed = _OUTCOME_WORDS | _words(clause.text) | _words(record["text"])
        if _words(outcome) - allowed:
            raise DreamRefused(
                "unsupported_outcome", clause=index, check="outcome_words"
            )
        inserts[index] = labels[
            "happened_here" if record["own"] else "happened"
        ].format(outcome=outcome.strip().rstrip("."), path=record["path"])
    rewritten = body
    for index in sorted(inserts, key=lambda i: clauses[i].insert_at, reverse=True):
        clause = clauses[index]
        at = clause.insert_at
        # Labels are the only change, and each lands inside its own clause.
        if not clause.start < at <= clause.end:
            raise DreamRefused("unselected_change", clause=index, check="position")
        rewritten = rewritten[:at] + inserts[index] + rewritten[at:]
    if missing_facts(body, rewritten):
        raise DreamRefused("facts_lost", check="facts")
    return rewritten
