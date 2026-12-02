"""The words of a question that a person typed exactly: codes.

A code is a ticket, customer, policy or file number, a number plate, a
meter number or an e-mail address. Search keeps an engram or file that holds
one at its place by words, so a typed code is not pushed down by results
that are only close in meaning. See ``docs/specs/2026-12-02-codes-keep-their-place-design.md``.
"""

import re

#: Stripped from both ends of a word before it is judged.
_EDGES = "?,.!:;()[]{}<>\"'"

_LETTER = re.compile(r"[^\W\d_]")
_DIGIT = re.compile(r"\d")
_INNER_SEPARATOR = re.compile(r"\w[-_./]\w")
_ADDRESS = re.compile(r"[^\W\d_]@[^\W\d_]|://")

#: Words with a digit that are not codes: a year or a school or tax year, a
#: date, and a number with a short unit or ordinal ending.
_NOT_CODES = (
    re.compile(r"\d{4}(?:-\d{2}|-\d{4})?"),
    re.compile(r"\d{1,2}[-/.]\d{1,2}(?:[-/.]\d{2,4})?"),
    re.compile(r"\d+[^\W\d_]{1,3}"),
)


def is_code(word: str) -> bool:
    """Tell whether one word, already stripped, is a code.

    :param word: a word of a question
    :returns: True for an e-mail address or web address, or a word with a
        digit and a letter, an inner separator, or five characters or more,
        unless it is a year, a date or an amount with a short unit
    """
    if _ADDRESS.search(word):
        return True
    if not _DIGIT.search(word) or any(p.fullmatch(word) for p in _NOT_CODES):
        return False
    return bool(_LETTER.search(word) or _INNER_SEPARATOR.search(word) or len(word) >= 5)


def codes(question: str) -> list[str]:
    """Find the codes in a question.

    :param question: the question as typed
    :returns: each code once, in the order typed
    """
    found: list[str] = []
    for raw in question.split():
        word = raw.strip(_EDGES)
        if word and is_code(word) and word not in found:
            found.append(word)
    return found
