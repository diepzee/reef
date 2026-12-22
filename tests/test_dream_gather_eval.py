"""Offline checks for gather evaluation: judge scope, audits and saved coverage."""

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_dream_gather import FakeModel, run, setup

from reef.config import get_settings

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/eval"))
checks = importlib.import_module("dream_gather_checks")
runner = importlib.import_module("dream_gather_run")


class FakeJudge:
    """Return deterministic booleans while retaining the actual instruction."""

    from dream_openai import _object

    _object = staticmethod(_object)

    def __init__(self):
        """Start an empty trace."""
        self.instruction = None

    async def _call(self, instruction, request, schema):
        """Mark the first expected fact absent, all other criteria satisfied."""
        self.instruction = instruction
        return {
            "answers": [
                {
                    "id": a["id"],
                    "criteria": [
                        {
                            "id": c["id"],
                            "satisfied": c["id"] != "must_include-0",
                            "reason": "fictional check",
                        }
                        for c in request["criteria"]
                    ],
                }
                for a in request["answers"]
            ]
        }


async def test_fact_share_and_scoped_history(tmp_path):
    """Coverage is reported beside a strict failure, without changing criteria."""
    hook = FakeJudge()
    scenario = {
        "question": "Deposit?",
        "today": "2026-12-14",
        "must_include": ["340 euro", "starts now"],
        "must_not_include": ["210 euro as current"],
    }
    result = await checks.judge(
        scenario, [{"id": "one", "answer": "fictional"}], tmp_path, hook=hook
    )
    assert result["one"]["expected_fact_share"] == 0.5
    assert result["one"]["expected_facts_present"] == 1
    assert result["one"]["pass"] is False
    assert "AS CURRENT" in hook.instruction
    assert "historical contrast still includes it" not in hook.instruction


async def test_two_audits_must_agree_and_standin_is_not_certified(tmp_path):
    """One unsupported finding defeats H2; Codex on Codex cannot certify W2."""

    class Calls:
        count = 0

        async def invoke(self, directory, instruction, request, schema):
            self.count += 1
            return {
                "H2": self.count == 1,
                "H3": True,
                "H4": True,
                "H5": True,
                "W2": True,
                "unsupported": [] if self.count == 1 else ["claim"],
                "reasons": [],
            }

    calls = Calls()
    result = await checks.audit(
        [
            {
                "ref": "personal/overview.md",
                "title": "Overview",
                "body": "Fictional",
                "sources": [],
            }
        ],
        tmp_path,
        calls,
        "codex",
    )
    assert calls.count == 2
    assert result["H2"] is False
    assert result["W2_certified"] is False
    assert result["different_provider"] is False
    assert (tmp_path / "0" / "overview.md").exists()


def test_history_challenges_bilingual_and_distinct():
    """Six independently authored challenges carry explicit current-value scope."""
    challenges = checks.history_challenges()
    assert len(challenges) == 6
    assert len({s["question"] for s, _ in challenges}) == 6
    assert all(
        set(a) == {"historical", "old_current", "ambiguous"} for _, a in challenges
    )


@pytest.mark.parametrize(
    "database",
    [
        "postgresql://reef@localhost/reef",
        "postgresql://reef@localhost:5433/reef_test",
        "postgresql://reef@remote:5433/reef_dream_b",
    ],
)
def test_only_dedicated_local_databases(database):
    """Unsafe destinations fail before connecting or invoking a model."""
    with pytest.raises(ValueError):
        runner.headroom.isolated_database(database)


def test_gather_uses_scenario_clock():
    """The fictional future clock must not silently become the real-world date."""
    scenarios = [{"today": "2027-03-15"}] * 2
    assert runner.evaluation_date(scenarios) == "2027-03-15"
    mixed = scenarios + [{"today": "2028-04-10"}]
    with pytest.raises(runner.headroom.MeasurementStopped):
        runner.evaluation_date(mixed)
    assert runner.evaluation_date(mixed, "2028-04-10") == "2028-04-10"


def test_interrupted_recovery_preserves_completed_topic_claims():
    """Recovery cannot resend a completed decline, drop or successful topic."""
    journal = SimpleNamespace(
        attempted_versions=["written", "declined", "dropped", "inflight"],
        refusals=["completed:written", "completed:declined", "completed:dropped"],
    )
    assert runner.completed_claims(journal) == ["written", "declined", "dropped"]


async def test_separate_provenance_keeps_human_snapshot_exact(world, monkeypatch):
    """Generated rows are exported for audit, never mistaken for changed humans."""
    for key in ("enabled", "gather", "outside_model"):
        monkeypatch.setattr(get_settings().dream, key, True)
    FakeModel.calls, FakeModel.failure = 0, False
    caller, _ = await setup(world)
    before = await runner.source_snapshot(caller.principal)
    result = await run(caller)
    assert result["candidate_skips"]["written"] == 1
    assert await runner.source_snapshot(caller.principal) == before
    generated = await runner.overviews(caller.principal)
    assert len(generated) == 1
    assert len(generated[0]["provenance"]["statements"]) == 3
    assert len(generated[0]["candidate_context"]) == 3
    assert all(s["cited"] for s in generated[0]["candidate_context"])


async def test_overview_rejudgement_preserves_old_verdicts_without_answers(tmp_path):
    """Overview-only review consumes saved evidence, not the database or answers."""
    runner.write(tmp_path / "protocol.json", {"writer": "codex"})
    runner.write(
        tmp_path / "overviews/0/input.json",
        {
            "ref": "personal/example.md",
            "title": "Example",
            "body": "A short summary.",
            "sources": [],
            "provenance": {"date": "2027-03-15"},
        },
    )
    original = tmp_path / "overviews/checks.json"
    original.write_text('{"old_criteria": true}\n')
    before = original.read_bytes()

    class Calls:
        count = 0

        async def invoke(self, directory, instruction, request, schema):
            self.count += 1
            return {
                "H2": True,
                "H3": True,
                "H4": True,
                "H5": True,
                "W2": True,
                "unsupported": [],
                "reasons": [],
            }

    calls = Calls()
    await runner.rejudge(
        SimpleNamespace(
            output=tmp_path, rejudge="new_criteria", rejudge_target="overviews"
        ),
        calls,
    )
    assert calls.count == 2
    assert original.read_bytes() == before
    result = runner.read(tmp_path / "rejudgements/new_criteria/comparison.json")
    assert result["overviews"]["criteria_version"] == checks.CRITERIA_VERSION
    assert result["overviews"]["W2_fraction"] == 1
    assert not (tmp_path / "questions.json").exists()


async def test_standin_checks_with_product_prompt_without_gemini(tmp_path):
    """The stand-in journals and budgets both requests, never calls Gemini."""
    from reef.dream_gather_faithfulness import SCHEMA, SYSTEM

    class Calls:
        def __init__(self):
            self.requests = []

        async def invoke(self, directory, instruction, request, schema):
            self.requests.append((directory, instruction, schema))
            return {"verdicts": []} if schema == SCHEMA else {"gather": False}

    usage = []

    async def persist(value, *, settle=False):
        usage.append(value.requests)

    calls = Calls()
    model = runner.writer_factory(
        SimpleNamespace(output=tmp_path, writer="codex"), calls
    )(get_settings().dream, persist=persist)
    await model.gather({"sources": []})
    await model.check_gather({"items": []})
    assert model.usage.requests == 2
    assert calls.requests[0][0].parent.name == "writer"
    assert calls.requests[1][0].parent.name == "faithfulness"
    assert calls.requests[1][1] == SYSTEM
    assert usage[-1] == 2
