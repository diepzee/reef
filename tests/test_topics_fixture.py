"""Pure checks; run with just test-py --noconftest to avoid other databases."""

import copy
import os
from collections import Counter
from pathlib import Path

import dream_scale as scale
import pytest
import topics_fixture as fixture
from topics_metrics import index_followups, summarize
from topics_script import SUBJECTS, schedule, validate_batch


@pytest.mark.parametrize(
    "dsn",
    [
        "postgresql://reef:reef@localhost:5433/reef",
        "postgresql://reef:reef@localhost:5433/reef_test",
        "postgresql://reef:reef@remote:5433/reef_topics_fiction_163",
        "postgresql://postgres:postgres@localhost:5433/reef_topics_fiction_163",
        fixture.DSN + "?host=remote",
    ],
)
def test_refuse_wrong_connection_before_product_import(monkeypatch, dsn):
    """A configured non-fiction connection must never be silently rebound."""
    monkeypatch.setenv("DATABASE_URL", dsn)
    with pytest.raises(scale.PilotError, match="Only the topics"):
        fixture.configure()


def test_pin_database_and_disable_dream(monkeypatch):
    """A clean process pins the application DSN before any runtime import."""
    for key in list(os.environ):
        if "DATABASE" in key or key.startswith("RAILWAY_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("REEF_DREAM_ENABLED", "1")
    fixture.configure()
    assert os.environ["DATABASE_URL"] == fixture.DSN
    assert os.environ["REEF_DREAM_ENABLED"] == "0"


def test_draft_schedule_has_deep_repeated_subjects_and_oneoffs():
    """Every subject spans the full period; one-offs are interleaved throughout."""
    events = schedule()
    counts = Counter(e["subject"] for e in events)
    assert len(events) == 900
    assert len({e["id"] for e in events}) == 900
    assert counts.pop("none") == 180
    assert counts == dict.fromkeys([s[0] for s in SUBJECTS], 24)
    assert events[0]["date"] == "2025-01-01"
    assert events[-1]["date"] == "2026-06-30"
    assert events == schedule()
    for subject in counts:
        rows = [e for e in events if e["subject"] == subject]
        assert rows[0]["date"] < "2025-02-01"
        assert rows[-1]["date"] >= "2026-06-01"
    assert Counter(e["batch"] for e in events) == dict.fromkeys(range(30), 30)
    assert Counter(e["language"] for e in events) == {"nl": 876, "en": 24}


def test_stop_projection_does_not_tune_creation_rate():
    """A flat memory stops at the frozen checkpoint; hard caps take priority."""
    receipts = [{"count": 30, "seconds": 20} for _ in range(300)]
    assert fixture.stop_reason(receipts[:299], 30, 6000) is None
    assert fixture.stop_reason(receipts, 30, 6000) == "creation_rate"
    assert fixture.stop_reason([], 300, 0) == "count"
    assert fixture.stop_reason([], 1, 14400) == "time"
    assert fixture.stop_reason(receipts * 3, 1, 500) == "sessions"
    growing = [{"count": i // 2, "seconds": 10} for i in range(1, 301)]
    assert fixture.stop_reason(growing, 150, 3000) is None


def test_truth_preserves_moves_mixed_writes_and_zero_subjects():
    """Count actual stable-id writes, not titles, paths, reads or semantic guesses."""

    def call(session, subject, identifier, before, after):
        return {
            "session": session,
            "subject": subject,
            "changes": [{"id": identifier, "before": before, "after": after}],
        }

    old = {"ref": "personal/first.md", "version": 1}
    moved = {"ref": "gezin/moved.md", "version": 2}
    mutations = [
        call("a", "S01", "one", None, old),
        call("b", "S02", "one", old, moved),
        call("c", "none", "one", moved, {**moved, "version": 3}),
        call("d", "none", "two", None, {"ref": "personal/errand.md", "version": 1}),
        call("e", "S01", "gone", None, old),
        call("f", "S02", "gone", old, None),
        {"session": "g", "subject": "S03", "changes": []},
    ]
    live = {
        "one": {"ref": "gezin/moved.md", "tags": ["gedeeld"]},
        "two": {"ref": "personal/errand.md", "tags": ["gedeeld", "bon"]},
        "persona": {"ref": "personal/meta/persona.md", "tags": ["ignored"]},
    }
    result = summarize(["S01", "S02", "S03"], live, mutations)
    assert result["engrams_per_subject"] == {"S01": 1, "S02": 1, "S03": 0}
    assert result["multiple_recurring_subjects"] == {"count": 1, "share": 0.5}
    assert result["any_oneoff"] == {"count": 2, "share": 1}
    assert result["only_oneoff"] == {"count": 1, "share": 0.5}
    assert result["truth"]["one"]["subjects"] == ["S01", "S02", "none"]
    assert result["truth"]["gone"]["live_ref"] is None
    assert result["truth"]["gone"]["subjects"] == ["S01", "S02"]
    assert result["truth"]["persona"]["subjects"] == []
    assert result["session_changes"]["g"] == []
    assert result["folders"] == {"gezin": 1, "personal": 1}
    assert result["distinct_tags"] == 2
    assert result["automatic_personas"] == 1


def test_index_follows_continuations_and_child_folders():
    """Folder-only traversal could silently omit direct entries beyond a page."""
    payload = {
        "spaces": [
            {"alias": "personal", "folders": ["work/ | 12 engrams"], "engrams": []}
        ],
        "next": {"cursor": "opaque"},
    }
    assert index_followups(payload) == [
        {"space": "personal", "folder": "work/"},
        {"cursor": "opaque"},
    ]


def test_frozen_review_binds_exact_script_and_protocol(tmp_path, monkeypatch):
    """A review of earlier text cannot approve a later replacement."""
    protocol = tmp_path / "protocol.md"
    protocol.write_text("Frozen limits")
    monkeypatch.setattr(fixture, "PROTOCOL", protocol)
    script = {"sessions": [{"message": "original"}]}
    scale.write(tmp_path / "script.json", script)
    scale.write(
        tmp_path / "script-review.json",
        {"script_hash": scale.digest(script), "observations": "Read samples."},
    )
    original_manifest = fixture.manifest(tmp_path)
    assert original_manifest["script"] == scale.digest(script)
    scale.write(tmp_path / "corrections/01.json", {"reason": "Shared date conflict"})
    assert fixture.manifest(tmp_path)["corrections"] != original_manifest["corrections"]
    scale.write(tmp_path / "script.json", {"sessions": []})
    with pytest.raises(scale.PilotError, match="review"):
        fixture.manifest(tmp_path)


def test_draft_rejects_relabelled_session():
    """Model-authored prose cannot change the independent truth schedule."""
    slot = next(e for e in schedule() if e["batch"] == 0)
    row = {**slot, "message": slot["date"] + " " + "ordinary " * 30}
    batch = {"dossier": {"id": "S01"}, "sessions": [row]}
    validate_batch(batch, 0, [slot])
    changed = copy.deepcopy(batch)
    changed["sessions"][0]["subject"] = "none" if slot["subject"] != "none" else "S01"
    with pytest.raises(scale.PilotError, match="metadata"):
        validate_batch(changed, 0, [slot])


def test_artifacts_cannot_move_into_repository(tmp_path: Path):
    """The output location is fixed, even though its content is wholly fictional."""
    with pytest.raises(scale.PilotError):
        fixture.output_path(tmp_path)


def test_ordinary_dutch_cups_are_not_a_heading_instruction():
    """Kopjes can mean ceramic cups; do not reject authored life events for that."""
    slot = next(e for e in schedule() if e["subject"] == "S23")
    message = (
        slot["date"]
        + " De kopjes zijn uit de oven en de oren zitten stevig vast. Yfke bewaart de proefkaart tot de volgende les, want ik wil weten welke temperatuur we toen hebben gebruikt. Onthoud dat de bakbeurt al betaald is."
    )
    validate_batch(
        {"dossier": {"id": "S23"}, "sessions": [{**slot, "message": message}]},
        22,
        [slot],
    )
