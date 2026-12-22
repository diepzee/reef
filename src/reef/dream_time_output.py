"""Validate structured time decisions, then let code write the labels.

The model only says, per clause, whether a passed date is a plan, an
expiry or a recorded outcome. Code inserts a fixed label in the note's
language after the dated sentence, so the model never copies or rewrites
note text and nothing of the original can be lost.
"""

import re
import unicodedata

from reef.dream_time import MARKERS, Clause, language
from reef.dreams import DreamRefused, missing_facts

STATUSES = frozenset({"planned", "expired", "happened"})
"""What the model may decide for a clause it lists as stale."""

OUTCOME_LIMIT = 200
"""Most characters of a recorded outcome the model may quote."""

_MARKUP = re.compile(r"[\[\]<>*_`|\\{}^]|~~")
"""What could start a link, a tag, emphasis, code, a table or an escape."""


def _plain(outcome: str) -> bool:
    """Tell whether an outcome can enter a label without changing the note.

    Ordinary punctuation, currency and percent signs, round brackets and
    quotation marks pass. Markup characters, control and format characters,
    and line breaks do not.

    :param outcome: the model's outcome
    :returns: whether the text is safe to insert
    """
    return not _MARKUP.search(outcome) and not any(
        unicodedata.category(character)[0] == "C"
        or unicodedata.category(character) in ("Zl", "Zp")
        for character in outcome
    )


def _normal(text: str) -> str:
    """Fold case and collapse whitespace, so a quote can be compared.

    :param text: any text
    :returns: the comparable form
    """
    return " ".join(text.split()).casefold()


_NEGATION = re.compile(
    r"(?<!\w)(?:not|no|never|nor|neither|none|nobody|nothing|without|cannot|"
    r"niet|geen|nooit|niets|niemand|nergens|zonder|noch)(?!\w)|n['’]t(?!\w)"
)
"""Negations, contractions too; one before the quote in its sentence may flip it."""
_HEDGE = re.compile(
    r"(?<!\w)(?:supposed to|expected to|planned to|scheduled to|intended to|"
    r"meant to|due to be|should|would|could|might|will|shall|"
    r"zou|zouden|zal|zullen|moet|moeten|verwacht|gepland|voorzien|"
    r"normaal gezien|hopelijk)(?!\w)"
)
"""Hedge or plan wording: a quote after it repeats a plan, not an outcome."""


def _quoted(outcome: str, record: str) -> bool:
    """Tell whether an outcome is a whole-word span of the record, not negated.

    The quote is refused where the record's sentence holding it has a
    negation before it ("not yet delivered", "wasn't delivered", "niet op
    tijd geleverd"), since quoting past it would flip the meaning, or hedge
    or plan wording ("was supposed to be delivered", "zou geleverd worden"),
    since that repeats a plan.

    :param outcome: the model's outcome
    :param record: the evidence record's text
    :returns: whether some occurrence starts and ends on word boundaries and
        has no negation or hedge before it in its sentence
    """
    quote, text = _normal(outcome), _normal(record)
    if not quote:
        return False
    for match in re.finditer(rf"(?<!\w){re.escape(quote)}(?!\w)", text):
        ends = [m.end() for m in re.finditer(r"[.!?;](?=\s)", text[: match.start()])]
        sentence = text[ends[-1] if ends else 0 : match.start()]
        if not _NEGATION.search(sentence) and not _HEDGE.search(sentence):
            return True
    return False


def validate_output(
    body: str, clauses: list[Clause], outcomes: list[list[dict]], output: dict
) -> str:
    """Check the model's decisions and build the labelled note in code.

    Only clauses the model lists change; every other clause stays exact.
    A planned or expired clause gets a fixed label. A happened clause also
    gets a short outcome, which must be copied word for word from the one
    evidence record it names, so it cannot drop a "not" or invert a result.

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
            or not _plain(outcome)
        ):
            raise DreamRefused("model_invalid", clause=index, check="outcome_shape")
        if not _quoted(outcome.strip(" ."), record["text"]):
            raise DreamRefused(
                "unsupported_outcome", clause=index, check="outcome_not_quoted"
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
