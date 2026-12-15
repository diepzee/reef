"""Guard the private trial's scope and shared spend without model calls."""

import json
from pathlib import Path

import dream_time_small as trial
import pytest

from reef.config import get_settings
from reef.dream_time import select_clauses


def test_shared_budget_includes_other_models_retries_and_rounds(tmp_path: Path) -> None:
    """A new client cannot spend money already reserved by another arm."""
    budget = trial.Budget(tmp_path)
    budget.update("hydrogen/1/0", {"cost_microusd": 1_000_000})
    budget.update("neon/1/0", {"cost_microusd": 2_500_000})
    with pytest.raises(trial.CapReached):
        budget.update("carbon/1/0", {"cost_microusd": 500_001})
    assert "carbon/1/0" not in json.loads(budget.path.read_text())
    budget.update("carbon/1/0", {"cost_microusd": 500_000})
    with pytest.raises(trial.CapReached):
        budget.update("hydrogen/2/0", {"cost_microusd": 1})
    with pytest.raises(trial.CapReached):
        budget.update("neon/1/0", {"cost_microusd": 2_500_001})


def test_budget_settlement_releases_only_this_clients_reservation(
    tmp_path: Path,
) -> None:
    """Known actual charges replace reservations; unknown charges stay reserved."""
    budget = trial.Budget(tmp_path)
    budget.update("first", {"cost_microusd": 3_900_000})
    budget.update("second", {"cost_microusd": 100_000})
    budget.update("first", {"cost_microusd": 500_000}, settle=True)
    budget.update("third", {"cost_microusd": 3_400_000})
    assert (
        sum(v["cost_microusd"] for v in json.loads(budget.path.read_text()).values())
        == trial.LIMIT
    )


def test_selector_gate_preserves_selection_and_excludes_other_targets() -> None:
    """Only target eligibility changes; the production selector still decides."""
    from datetime import date

    gated = trial.selected_gate(select_clauses, {"plan.md"})
    args = ("Visit", "The plumber will come on 12 January 2025.", date(2026, 12, 15))
    assert gated("plan.md", *args) == select_clauses("plan.md", *args)
    assert gated("plan.md", *args)
    assert gated("other.md", *args) == []


@pytest.mark.parametrize(
    "database", ["reef", "reef_test", "reef_scale_mix_156", "reef_dream162_small_n"]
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
        assert settings.dream.max_requests == settings.dream.small_cap == 76
        assert settings.dream.input_usd_per_million == 4
        assert settings.dream.output_usd_per_million == 20
    finally:
        os.environ.clear()
        os.environ.update(original)
        get_settings.cache_clear()


@pytest.mark.parametrize("code", ["model_unavailable", "model_failed"])
async def test_exhausted_service_failure_cancels_before_another_target(
    code: str,
) -> None:
    """The eval must stop even when the product treats a service error as local."""
    import asyncio

    from reef.dreams import DreamRefused

    class Broken:
        calls = 0

        async def rewrite(self, request: dict) -> dict:
            self.calls += 1
            raise DreamRefused(code)

    model = Broken()
    guard = trial.StopOnServiceFailure(model)
    with pytest.raises(asyncio.CancelledError):
        for _ in range(2):
            await guard.rewrite({})
    assert model.calls == 1
    assert guard.reason == code


async def test_incomplete_response_keeps_its_original_refusal() -> None:
    """An incomplete decision remains an item refusal, without an extra retry."""
    from reef.dreams import DreamRefused

    class Incomplete:
        async def rewrite(self, request: dict) -> dict:
            raise DreamRefused("model_incomplete")

    guard = trial.StopOnServiceFailure(Incomplete())
    with pytest.raises(DreamRefused) as refused:
        await guard.rewrite({})
    assert refused.value.code == "model_incomplete"
    assert guard.reason is None
