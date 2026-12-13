"""Temporary RUG-149 evaluation variants; production stays on the baseline.

Only the evaluation runner enters :func:`evaluation_variant`. There is no
public tool parameter or deployment setting. Remove the switch and losing
variants after the owner's blind comparison, before merging.
"""

import re
from contextlib import contextmanager
from contextvars import ContextVar

from reef import sections
from reef.indexfields import summary

variant: ContextVar[str] = ContextVar("recall_eval_variant", default="before")
PASSAGE_CHARS = 1500
EXTRA_CHARS = 7500
# Preserve the existing maximum of fifty original passages, including files.
TOTAL_CHARS = 75000
OPEN_INSTRUCTION = (
    "When recall marks an engram passage as partial, open relevant results before "
    "declaring a detail absent, or giving a complete list or comparison that the "
    "passages do not establish. Use open with the supplied refs; do not infer "
    "that missing text means missing facts."
)


@contextmanager
def evaluation_variant(name: str):
    """Select one variant for this evaluation context only.

    :param name: before, V1, V2 or V3
    :returns: a context manager restoring the previous choice
    :raises ValueError: for an unknown variant
    """
    if name not in {"before", "V1", "V2", "V3"}:
        raise ValueError("Unknown recall evaluation variant.")
    token = variant.set(name)
    try:
        yield
    finally:
        variant.reset(token)


def more_passages() -> bool:
    """Return whether the selected evaluation adds section passages."""
    return variant.get() in {"V1", "V3"}


def _plain(text: str) -> str:
    """Normalize whitespace for containment, retaining values and punctuation.

    :param text: supplied passage or section
    :returns: comparable text
    """
    return " ".join(text.split())


def enrich(
    payloads: list[dict], rows: list[dict], texts: list[dict], anchors: dict, query: str
) -> list[dict]:
    """Add bounded passages or opening guidance after ranking, under RLS.

    :param payloads: existing payloads in final rank order
    :param rows: corresponding source rows, already scoped by search
    :param texts: bodies read for only these authorized hits
    :param anchors: closest existing anchors, including the aggregate if ranked
    :param query: unchanged question
    :returns: enriched payloads, with file payloads untouched
    """
    choice = variant.get()
    if choice == "before":
        return payloads
    by_id = {row["id"]: row for row in texts}
    candidates = {}
    for index, (hit, row) in enumerate(zip(payloads, rows, strict=True)):
        if hit["kind"] == "file" or row["id"] not in by_id:
            continue
        source = by_id[row["id"]]
        body = source["body"] or ""
        if choice in {"V2", "V3"}:
            partial = bool(body.strip()) and _plain(body) not in _plain(hit["passage"])
            hit.update(engram_chars=len(body), passage_is_partial=partial)
            if partial:
                hit["read_more"] = {
                    "tool": "open",
                    "arguments": {"refs": [f"{hit['space']}/{hit['path']}"]},
                }
        if not more_passages() or len(body) <= PASSAGE_CHARS:
            continue
        pieces = [
            p
            for p in sections.split(
                source["title"] or "", source["description"] or summary(body), body
            )
            if p.anchor is not None
        ]
        closest = anchors.get(row["id"], [])
        ordered = [p for anchor in closest for p in pieces if p.anchor == anchor]
        if not ordered:
            words = set(re.findall(r"\w+", query.casefold()))
            scored = [
                (len(words & set(re.findall(r"\w+", p.text.casefold()))), p)
                for p in pieces
            ]
            ordered = [
                p for score, p in sorted(scored, key=lambda pair: -pair[0]) if score > 0
            ]
        supplied = [_plain(hit["passage"])]
        choices = []
        for piece in ordered:
            text = piece.text[:PASSAGE_CHARS]
            body_text = _plain(
                piece.body[
                    : max(0, PASSAGE_CHARS - (len(piece.text) - len(piece.body)))
                ]
            )
            if not body_text or any(body_text in previous for previous in supplied):
                continue
            choices.append(text)
            supplied.append(_plain(text))
            if len(choices) == 2:
                break
        candidates[index] = choices
    remaining = min(
        EXTRA_CHARS, max(0, TOTAL_CHARS - sum(len(h["passage"]) for h in payloads))
    )
    for turn in range(2):
        for index, choices in candidates.items():
            if turn < len(choices) and remaining:
                text = choices[turn][:remaining]
                payloads[index].setdefault("additional_passages", []).append(text)
                remaining -= len(text)
    return payloads
