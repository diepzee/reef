"""Regressions for language-independent checklist selection."""

from datetime import date

import pytest

from reef.dream_time import select_clauses

TODAY = date(2027, 3, 15)


@pytest.mark.parametrize(
    "title",
    [
        "Meeting with notary",
        "Reservation restaurant Saturday",
        "Overleg",
        "Boeking",
        "Unclassified",
    ],
)
@pytest.mark.parametrize(
    "body", ["Nora will visit on 4 May 2026.", "Nora komt op 4 mei 2026."]
)
def test_titles_do_not_decide_eligibility(title, body):
    """The same dated sentence stays eligible under any title in either language."""
    assert select_clauses("plain", title, body, TODAY)


@pytest.mark.parametrize(
    "body",
    [
        "As of 2 January 2026: Nora comes on 4 May 2026.",
        "Stand van zaken op 2 januari 2026: Nora komt op 4 mei 2026.",
    ],
)
def test_dated_introductions_remain_for_model_assessment(body):
    """A heading-like phrase alone cannot settle a sentence's current intent."""
    assert select_clauses("plain", "Status", body, TODAY)


@pytest.mark.parametrize(
    "body", ["Nora comes on 4 May 2026.", "Nora komt op 4 mei 2026."]
)
@pytest.mark.parametrize("marker", ["- [x]", "* [X]", "+ [x]", "1. [x]", "1) [X]"])
def test_checked_task_is_complete_in_both_languages(body, marker):
    """A checked Markdown task marks completion independently of its wording."""
    assert not select_clauses("plain", "Tasks", f"{marker} {body}", TODAY)
    assert select_clauses("plain", "Tasks", f"- [ ] {body}", TODAY)


def test_checkbox_text_requires_task_syntax():
    """An inline bracket or word prefix is not a checked Markdown task."""
    for body in ("[x] Nora comes on 4 May 2026.", "- [x]ylophone comes on 4 May 2026."):
        assert select_clauses("plain", "Tasks", body, TODAY)


def test_long_link_cannot_create_a_record_classification():
    """An arbitrary prefix boundary inside a link must not hide a later plan."""
    body = (
        "A decision: [["
        + "a" * 270
        + "-2026-01-01-archive-continued.md]].\n\nNora comes on 4 May 2026."
    )
    assert body.index("2026-01-01") < 300 < body.index("]]")
    clauses = select_clauses("plain", "Current", body, TODAY)
    assert any("Nora" in c.text for c in clauses)
