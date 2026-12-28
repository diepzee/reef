"""How settings are read from the environment."""

import pytest
from pydantic import ValidationError

from reef import config


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Give each case a fresh read."""
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def test_the_new_prefix_is_read(monkeypatch):
    monkeypatch.setenv("REEF_OPEN_SEATS", "7")
    assert config.get_settings().door.seats == 7


def test_the_former_prefix_is_not_read(monkeypatch):
    """``RIF_`` was the prefix until every deployment had moved."""
    monkeypatch.delenv("REEF_OPEN_SEATS", raising=False)
    monkeypatch.setenv("RIF_OPEN_SEATS", "5")
    assert config.get_settings().door.seats != 5


def test_an_unset_base_url_is_empty(monkeypatch):
    monkeypatch.delenv("REEF_BASE_URL", raising=False)
    assert config.get_settings().web.base_url == ""


def test_view_origin_is_off_by_default(monkeypatch):
    """The viewer can ship before its host exists."""
    monkeypatch.delenv("REEF_VIEW_ORIGIN", raising=False)
    assert config.get_settings().web.view_origin == ""


def test_view_origin_reads_the_documented_setting(monkeypatch):
    """The operator setting reaches the web configuration."""
    monkeypatch.setenv("REEF_VIEW_ORIGIN", "https://view.reef.test")
    assert config.get_settings().web.view_origin == "https://view.reef.test"


def test_view_origin_loses_its_trailing_slash(monkeypatch):
    """The app compares it with an origin, which never ends in a slash."""
    monkeypatch.setenv("REEF_VIEW_ORIGIN", "https://view.reef.test/")
    assert config.get_settings().web.view_origin == "https://view.reef.test"


@pytest.mark.parametrize("value", ["view.reef.test", "https://view.reef.test/frame"])
def test_view_origin_refuses_what_is_not_an_origin(monkeypatch, value):
    """A half-right value would switch previews on without the host gate."""
    monkeypatch.setenv("REEF_VIEW_ORIGIN", value)
    with pytest.raises(ValidationError, match="view_origin"):
        _ = config.get_settings().web


def test_view_origin_refuses_the_main_site(monkeypatch):
    """The view host answers 404 to the whole app, so it must be another host."""
    monkeypatch.setenv("REEF_BASE_URL", "https://reef.test")
    monkeypatch.setenv("REEF_VIEW_ORIGIN", "https://REEF.test")
    with pytest.raises(ValidationError, match="view_origin"):
        _ = config.get_settings().web
