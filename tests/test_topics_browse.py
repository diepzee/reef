"""Pure baseline checks; use just test-py --noconftest, with no DB connection."""

import copy
import json
import os

import pytest
import topics_browse as browse


@pytest.mark.parametrize("database", ["reef", "reef_test", "reef_topics_fiction_163"])
def test_refuse_other_database(monkeypatch, database):
    monkeypatch.setenv(
        "DATABASE_URL", f"postgresql://reef:reef@localhost:5433/{database}"
    )
    with pytest.raises(ValueError, match="Only the fixed"):
        browse.configure()


def test_clean_settings_and_pin_before_import(monkeypatch):
    for key in list(os.environ):
        if "DATABASE" in key or key.startswith("RAILWAY_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("REEF_RERANK_MIN_ENGRAMS", "0")
    monkeypatch.setenv("REEF_RERANK_PASSAGES", "1")
    monkeypatch.setenv("REEF_DREAM_ENABLED", "true")
    browse.configure()
    assert os.environ["DATABASE_URL"] == browse.DSN
    assert os.environ["REEF_SEARCH_PARTS"] == "true"
    assert os.environ["REEF_DREAM_ENABLED"] == "false"
    assert "REEF_RERANK_PASSAGES" not in os.environ
    assert "REEF_RERANK_MIN_ENGRAMS" not in os.environ


def test_vetting_is_verbatim_and_preserves_original():
    first = {"item_id": "q-01", "engram_ids": ["a"], "expected_answer": "original"}
    draft = {"questions": [{"id": "q", "question": "old", "expected_items": [first]}]}
    original = copy.deepcopy(draft)
    corrected = {
        **first,
        "engram_ids": ["a", "b"],
        "expected_answer": "Exact corrected text.",
    }
    added = {
        "item_id": "q-02",
        "engram_ids": ["b"],
        "expected_answer": "Exact added text.",
    }
    vetting = [
        {
            "id": "q",
            "verdict": "fix",
            "fixed_question": "Exact question?",
            "expected_corrections": [corrected],
            "expected_add": [added],
        }
    ]
    q = browse.apply_vetting(draft, vetting)["questions"][0]
    assert draft == original
    assert q["question"] == "Exact question?"
    assert q["expected_items"] == [corrected, added]
    assert q["expected_engram_count"] == 2
    assert q["minimum_sufficient_engram_count"] == 1
    vetting[0]["expected_corrections"] = []
    vetting[0]["expected_remove"] = ["q-01"]
    assert browse.apply_vetting(draft, vetting)["questions"][0]["expected_items"] == [
        added
    ]


def test_unknown_vetting_ids_fail():
    with pytest.raises(ValueError, match="IDs"):
        browse.apply_vetting({"questions": [{"id": "q"}]}, [])


def test_count_first_protocol_only_with_unicode():
    payload = {"operating_protocol": "First\n€ protocol", "spaces": [{"name": "é"}]}
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    calls = [{"output_text": text}, {"output_text": text}, {"output_text": "error"}]
    counts = browse.character_counts(calls)
    rest = json.dumps(
        {"spaces": payload["spaces"]}, ensure_ascii=False, separators=(",", ":")
    )
    assert counts["characters"] == len(rest) + len(text) + len("error")
    assert counts["characters_total"] == 2 * len(text) + len("error")


def test_read_allowlist_excludes_all_writes():
    assert "open" in browse.READ_METHODS
    assert not browse.READ_METHODS & {
        "remember",
        "write",
        "correct",
        "log",
        "share",
        "undo",
        "forget",
        "instruct",
        "store_file",
    }


def test_tool_medians_include_zero():
    rows = [
        {
            "kind": "list",
            "question_id": "q",
            "calls": 2,
            "characters": 20,
            "seconds": 4,
            "calls_by_kind": {"load_index": 1, "open": 1},
        },
        {
            "kind": "list",
            "question_id": "q",
            "calls": 1,
            "characters": 10,
            "seconds": 2,
            "calls_by_kind": {"load_index": 1},
        },
    ]
    result = browse.summarize(rows)["by_kind"]["list"]
    assert result["median_calls_by_kind"]["open"] == 0.5
    assert result["median_calls"] == 1.5
    assert result["median_characters"] == 15
    assert result["questions"] == 1 and result["sessions"] == 2
