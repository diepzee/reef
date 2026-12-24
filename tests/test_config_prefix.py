"""Settings answer to REEF_, and still to RIF_ until an operator has moved on.

Twelve RIF_-prefixed variables are set on Railway production, including the
JWT signing key and the pair holding the open door. Renaming the prefix in
code while the deployment still spells them the old way would make every one
of them read as absent — and absent config is, correctly, a reason this
codebase refuses to boot.

So both prefixes work, REEF_ wins when both are set, and the process can say
which legacy names it is still relying on. That last part is what makes
removing the fallback an evidenced decision rather than a guess.
"""

import pytest
from pydantic import ValidationError

from reef import config


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Give each case a fresh read.

    The environment itself is restored by ``_restore_environment`` in
    ``conftest.py``: reading the settings copies legacy names into it.
    """
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()


def test_the_new_prefix_is_read(monkeypatch):
    monkeypatch.setenv("REEF_OPEN_SEATS", "7")
    assert config.get_settings().door.seats == 7


def test_the_old_prefix_still_works(monkeypatch):
    """A Railway variable nobody has renamed yet must keep working."""
    monkeypatch.delenv("REEF_OPEN_SEATS", raising=False)
    monkeypatch.setenv("RIF_OPEN_SEATS", "5")
    assert config.get_settings().door.seats == 5


def test_the_new_prefix_wins_when_both_are_set(monkeypatch):
    """During a cutover both exist; the one being moved to decides."""
    monkeypatch.setenv("RIF_OPEN_SEATS", "5")
    monkeypatch.setenv("REEF_OPEN_SEATS", "7")
    assert config.get_settings().door.seats == 7


def test_legacy_names_in_use_are_reported(monkeypatch):
    """The signal that says when the fallback is safe to delete."""
    for name in list(config.os.environ):
        if name.startswith(("RIF_", "REEF_")):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RIF_OPEN_SEATS", "5")
    monkeypatch.setenv("REEF_SESSION_SECRET", "x")
    assert config.legacy_environment_names() == ["RIF_OPEN_SEATS"]


def test_a_legacy_name_with_a_new_equivalent_is_not_reported(monkeypatch):
    """Both spellings set means the operator has already moved that one."""
    for name in list(config.os.environ):
        if name.startswith(("RIF_", "REEF_")):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RIF_OPEN_SEATS", "5")
    monkeypatch.setenv("REEF_OPEN_SEATS", "7")
    assert config.legacy_environment_names() == []


def test_nothing_reported_when_the_environment_is_already_moved(monkeypatch):
    for name in list(config.os.environ):
        if name.startswith("RIF_"):
            monkeypatch.delenv(name, raising=False)
    assert config.legacy_environment_names() == []


def test_the_old_prefix_works_for_a_former_direct_read(monkeypatch):
    """BASE_URL and the dev switches were read straight from the environment."""
    monkeypatch.delenv("REEF_DEV_INSECURE", raising=False)
    monkeypatch.setenv("RIF_DEV_INSECURE", "1")
    assert config.get_settings().dev.insecure is True
    config.get_settings.cache_clear()
    monkeypatch.setenv("REEF_DEV_INSECURE", "0")
    assert config.get_settings().dev.insecure is False


def test_an_unset_base_url_is_empty(monkeypatch):
    monkeypatch.delenv("REEF_BASE_URL", raising=False)
    monkeypatch.delenv("RIF_BASE_URL", raising=False)
    assert config.get_settings().web.base_url == ""


def test_view_origin_is_off_by_default(monkeypatch):
    """The viewer can ship before its host exists."""
    monkeypatch.delenv("REEF_VIEW_ORIGIN", raising=False)
    monkeypatch.delenv("RIF_VIEW_ORIGIN", raising=False)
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
