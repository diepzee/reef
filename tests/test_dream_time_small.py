"""Guard the private trial's scope and shared spend without model calls."""

import json
from pathlib import Path

import dream_time_small as trial
import pytest

from reef.config import get_settings
from reef.dream_time import select_clauses


def test_shared_budget_cannot_borrow_between_models_or_rounds(tmp_path: Path) -> None:
    """Unused money in another arm cannot cover a model's next reservation."""
    budget = trial.Budget(tmp_path)
    for arm, cap in trial.ARM_LIMITS.items():
        budget.update(f"{arm}/1/0", {"cost_microusd": cap - 1})
        budget.update(f"{arm}/1/1", {"cost_microusd": 1})
        with pytest.raises(trial.CapReached):
            budget.update(f"{arm}/2/0", {"cost_microusd": 1})
    assert (
        sum(v["cost_microusd"] for v in json.loads(budget.path.read_text()).values())
        == trial.LIMIT
    )


def test_aggregate_budget_is_independently_enforced(
    tmp_path: Path, monkeypatch
) -> None:
    """The total ceiling still protects a future arm-allocation change."""
    monkeypatch.setattr(trial, "LIMIT", 3_000_000)
    budget = trial.Budget(tmp_path)
    budget.update("hydrogen/1/0", {"cost_microusd": 2_000_000})
    with pytest.raises(trial.CapReached):
        budget.update("neon/1/0", {"cost_microusd": 1_000_001})
    assert "neon/1/0" not in json.loads(budget.path.read_text())


def test_settlement_releases_only_this_clients_reservation(tmp_path: Path) -> None:
    """A returned charge releases only its own reserved allowance."""
    budget = trial.Budget(tmp_path)
    budget.update("hydrogen/1/0", {"cost_microusd": 2_400_000})
    budget.update("hydrogen/1/1", {"cost_microusd": 100_000})
    budget.update("hydrogen/1/0", {"cost_microusd": 500_000}, settle=True)
    budget.update("hydrogen/2/0", {"cost_microusd": 1_900_000})
    with pytest.raises(trial.CapReached):
        budget.update("hydrogen/2/1", {"cost_microusd": 1})


def test_selector_gate_preserves_selection_and_excludes_other_targets() -> None:
    """Only target eligibility changes; the production selector still decides."""
    from datetime import date

    gated = trial.selected_gate(select_clauses, {"plan.md"})
    args = ("Visit", "The plumber will come on 12 January 2025.", date(2026, 12, 15))
    assert gated("plan.md", *args) == select_clauses("plan.md", *args)
    assert gated("plan.md", *args)
    assert gated("other.md", *args) == []


@pytest.mark.parametrize(
    "database",
    [
        "reef",
        "reef_test",
        "reef_scale_mix_156",
        "reef_dream162_small_n",
        "reef_dream162_small_h",
    ],
)
def test_guard_rejects_every_unapproved_connection(monkeypatch, database: str) -> None:
    """An arm cannot inherit even another approved arm's database."""
    monkeypatch.setenv("DATABASE_URL", f"postgresql://localhost:5433/{database}")
    with pytest.raises(ValueError, match="approved local copy"):
        trial.configure("hydrogen")


def test_guard_binds_only_selected_copy_and_fixed_settings(monkeypatch) -> None:
    """Neither a shared database nor production defaults can enter the trial."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REEF_MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("REEF_EMBEDDING_URL", "http://localhost:11434")
    # configure changes process settings; let monkeypatch restore every one.
    import os

    for key in list(os.environ):
        if key.startswith("RAILWAY_"):
            monkeypatch.delenv(key)
    original = dict(os.environ)
    try:
        trial.configure("carbon")
        settings = get_settings()
        assert settings.dsn.endswith("/reef_dream162_small_c")
        assert settings.dream.thinking == "HIGH"
        assert settings.dream.max_output_tokens == 16384
        assert settings.dream.cost_cap_usd == 5
        assert settings.dream.daily_cost_cap_usd == 12
        assert settings.dream.max_requests == settings.dream.small_cap == 76
        assert settings.dream.input_usd_per_million == 4
        assert settings.dream.output_usd_per_million == 20
    finally:
        os.environ.clear()
        os.environ.update(original)
        get_settings.cache_clear()


@pytest.mark.parametrize("failures", [4, 5])
@pytest.mark.parametrize("service_code", ["model_unavailable", "model_quota"])
async def test_job_continues_four_service_failures_and_stops_at_five(
    world, monkeypatch, failures: int, service_code: str
) -> None:
    """The real job keeps accepted changes and stops before a seventh target."""
    from datetime import date
    from uuid import UUID

    from conftest import caller_for, save_as

    from reef import dream_time_job
    from reef.access import arm
    from reef.db import transaction_scope
    from reef.dreams import DreamRefused
    from reef.models import Dream, DreamAction
    from reef.spaces import outside_model_settings

    for flag in ("enabled", "time", "outside_model"):
        monkeypatch.setattr(get_settings().dream, flag, True)
    original_stop_codes = dream_time_job.STOP_KEEP_ELIGIBLE
    monkeypatch.setattr(
        dream_time_job,
        "STOP_KEEP_ELIGIBLE",
        frozenset({"service_streak", "eval_guard"}),
    )
    monkeypatch.setattr(dream_time_job, "PAUSES", {})
    caller = caller_for(world[0])
    for i in range(8):
        await save_as(
            caller,
            "personal",
            f"appointment-{i}",
            "The plumber will come on 12 January 2026.",
        )
    async with transaction_scope():
        await outside_model_settings(caller.principal, "personal", True)
    guard = trial.ServiceStreak()

    class Raw:
        calls = 0

        async def rewrite(self, request: dict) -> dict:
            self.calls += 1
            if 1 < self.calls <= failures + 1:
                raise DreamRefused(service_code)
            return {
                "describes_present": True,
                "changes": [
                    {
                        "index": c["index"],
                        "status": "planned",
                        "evidence_id": None,
                        "outcome": None,
                    }
                    for c in request["clauses"]
                ],
            }

    raw = Raw()

    class Wrapped:
        async def rewrite(self, request: dict) -> dict:
            return await guard.rewrite(raw, request)

    result = await dream_time_job.run_space(
        caller.principal,
        "personal",
        today=date(2027, 3, 15),
        model_factory=lambda *a, **k: Wrapped(),
    )
    await trial.release_account_claims(caller.principal, result, original_stop_codes)
    assert raw.calls == (6 if failures == 5 else 8)
    assert guard.stopped is (failures == 5)
    assert guard.maximum == failures
    assert result["status"] == "applied"
    async with transaction_scope():
        await arm(caller.principal)
        dream = await Dream.objects().get(Dream.id == UUID(result["dream"]))
        expected_claims = (2 if failures == 5 else 8) + (
            4 if service_code == "model_unavailable" else 0
        )
        assert len(dream.attempted_versions) == expected_claims
        assert await DreamAction.count().where(
            DreamAction.dream_id == UUID(result["dream"])
        ) == (1 if failures == 5 else 4)


async def test_incomplete_response_resets_service_streak() -> None:
    """A model response breaks the service-failure streak even if unusable."""
    from reef.dreams import DreamRefused

    class Incomplete:
        async def rewrite(self, request: dict) -> dict:
            raise DreamRefused("model_incomplete")

    guard = trial.ServiceStreak()
    guard.consecutive = 4
    with pytest.raises(DreamRefused) as refused:
        await guard.rewrite(Incomplete(), {})
    assert refused.value.code == "model_incomplete"
    assert guard.consecutive == 0
    assert not guard.stopped


def test_target_metrics_and_unapplied_reasons_exclude_unsent_budget_refusals() -> None:
    """Numbers describe actual requests; reasons come from recorded checks."""
    rows = [
        {
            "round": 1,
            "seconds": 10,
            "usage": {
                "requests": 1,
                "input_tokens": 30,
                "output_tokens": 40,
                "thought_tokens": 35,
            },
            "refusals": [{"code": "model_incomplete"}],
        },
        {"round": 1, "seconds": 30, "usage": {"requests": 2}, "refusals": []},
        {
            "round": 1,
            "seconds": 0.1,
            "usage": {"requests": 0},
            "refusals": [{"code": "cost_cap"}],
        },
    ]
    metrics = trial.target_metrics(rows, 1_000_000)
    assert metrics["seconds_per_target_median"] == 20
    assert metrics["seconds_per_target_maximum"] == 30
    assert metrics["dollars_per_target"] == 0.5
    assert metrics["incomplete_requests"][0]["thought_tokens"] == 35
    assert trial.proposal_reasons(
        [{"decision": {"changes": [1]}, "refusals": [{"code": "facts_lost"}]}]
    ) == ["facts_lost"]
    assert trial.proposal_reasons(
        [
            {
                "decision": {"changes": [1]},
                "refusals": [],
                "no_effect_reason": "record_classification",
            }
        ]
    ) == ["record_classification"]


def test_low_arm_has_separate_database_settings_and_budget(
    monkeypatch, tmp_path: Path
) -> None:
    """The LOW arm cannot inherit another copy or spend the HIGH allowance."""
    import os

    for name in (
        "ROOT",
        "ARMS",
        "LIMIT",
        "ARM_LIMITS",
        "METHOD",
        "THINKING",
        "BLIND_SEED",
    ):
        monkeypatch.setattr(trial, name, getattr(trial, name))
    trial.use_hydrogen_low()
    assert trial.ROOT.name == "rug162-small-v3"
    assert trial.ARMS == {"hydrogen": ("reef_dream162_small_hl", 1.5, 7.5)}
    assert trial.METHOD == "v3"
    assert trial.BLIND_SEED == 1622026121504
    budget = trial.Budget(tmp_path)
    budget.update("hydrogen/1/0", {"cost_microusd": 1_500_000})
    with pytest.raises(trial.CapReached):
        budget.update("hydrogen/2/0", {"cost_microusd": 1})
    for database in (
        "reef",
        "reef_test",
        "reef_dream162_small_h2",
        "reef_dream162_small_n",
        "reef_dream162_small_c",
    ):
        monkeypatch.setenv("DATABASE_URL", f"postgresql://localhost:5433/{database}")
        with pytest.raises(ValueError, match="approved local copy"):
            trial.configure("hydrogen")
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.delenv("REEF_MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("REEF_EMBEDDING_URL", "http://localhost:11434")
    for key in list(os.environ):
        if key.startswith("RAILWAY_"):
            monkeypatch.delenv(key)
    original = dict(os.environ)
    try:
        trial.configure("hydrogen")
        settings = get_settings()
        assert settings.dsn.endswith("/reef_dream162_small_hl")
        assert settings.dream.model == "gemini-4-hydrogen"
        assert settings.dream.thinking == "LOW"
        assert settings.dream.max_output_tokens == 16384
        assert settings.dream.cost_cap_usd == 1.5
        assert settings.dream.daily_cost_cap_usd == 12
        assert settings.dream.max_requests == settings.dream.small_cap == 76
        assert settings.dream.input_usd_per_million == 1.5
        assert settings.dream.output_usd_per_million == 7.5
    finally:
        os.environ.clear()
        os.environ.update(original)
        get_settings.cache_clear()
