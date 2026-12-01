"""The fusion probe counts places and leaves the process's settings as they were."""

import pytest
import world_fusion

from reef.config import get_settings


def test_tally_counts_each_cut():
    """An answer counts at every cut from its place on; a missing one never."""
    counts = world_fusion.tally([1, 5, 6, 10, 11, 50, None], 50)
    assert counts == {"asked": 7, "at_1": 1, "at_5": 2, "at_10": 4, "at_50": 6}


def test_tally_stops_at_the_depth_searched():
    """Five results cannot say anything about place ten."""
    assert world_fusion.tally([1, 4, None], 5) == {"asked": 3, "at_1": 1, "at_5": 2}


def test_tally_of_nothing():
    """No questions give zeroes, not an error."""
    assert world_fusion.tally([], 5) == {"asked": 0, "at_1": 0, "at_5": 0}


def test_changed_restores_settings_after_an_error():
    """A variant's settings last for its block only, also when it fails."""
    settings = get_settings()
    before = (settings.search.rrf_k, settings.rerank.min_engrams)
    with (
        pytest.raises(RuntimeError),
        world_fusion.changed(settings, {"search.rrf_k": 7, "rerank.min_engrams": 0}),
    ):
        assert (settings.search.rrf_k, settings.rerank.min_engrams) == (7, 0)
        raise RuntimeError
    assert (settings.search.rrf_k, settings.rerank.min_engrams) == before


def test_every_variant_names_real_settings():
    """A misspelt setting would silently measure the baseline twice."""
    settings = get_settings()
    names = [name for name, _, _ in world_fusion.VARIANTS]
    assert len(names) == len(set(names))
    for _, changes, _ in world_fusion.VARIANTS:
        for name in changes:
            group, field = name.split(".")
            assert hasattr(getattr(settings, group), field)
