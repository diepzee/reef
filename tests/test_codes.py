"""Which words of a question are codes a person typed exactly."""

import pytest

from reef.codes import codes


@pytest.mark.parametrize(
    "word",
    [
        "RUG-35",
        "hk-310452",
        "1SAG4471203",
        "2HNV952",
        "mv-25-0418",
        "VK-044",
        "kw-pn2-2025",
        "2027-031",
        "22914",
        "hilde.verhaegen@hydrolune.example",
        "https://reefwith.me/x",
    ],
)
def test_a_code_is_found(word):
    assert codes(f"wat weet ik over {word}?") == [word]


@pytest.mark.parametrize(
    "word",
    [
        "2026",
        "2025-26",
        "2025-2026",
        "17/11",
        "17-11-2026",
        "17.11.2026",
        "10km",
        "5ml",
        "30min",
        "3de",
        "2nd",
        "2316",
        "4172",
        "ADR",
        "000",
        "-35",
    ],
)
def test_a_year_date_amount_or_short_number_is_no_code(word):
    assert codes(f"wat weet ik over {word}?") == []


def test_punctuation_around_a_code_is_dropped():
    assert codes('Ticket (RUG-35), "hk-310452".') == ["RUG-35", "hk-310452"]


def test_each_code_once_in_order():
    assert codes("RUG-35 en VK-044 en RUG-35") == ["RUG-35", "VK-044"]


def test_no_code_in_ordinary_words():
    assert codes("When does Mila's ID card expire?") == []
