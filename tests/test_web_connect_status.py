"""The Connect page's status: has this person's assistant used reef."""

from conftest import _login

from reef import calllog
from reef.access import Principal
from reef.config import get_settings

CSRF = {"X-Reef-Csrf": "1"}


async def _assistant_call(person, writer: str = "assistant") -> None:
    """Record one call for a person.

    :param person: whose call it is
    :param writer: who made it
    """
    await calllog.record(
        Principal(person_id=person.id, email=person.email),
        session_id="s1",
        writer=writer,
        method="load_index",
        reason="to start",
        duration_ms=1,
        returned=1,
        outcome="ok",
    )


async def test_nothing_is_known_with_the_call_log_off(api, world):
    """Without the call log the page is told it cannot know."""
    alice, _bob, _ = world
    _login(api, alice)
    assert (await api.get("/api/connect")).json() == {
        "tracked": False,
        "connected": False,
        "started": False,
    }


async def test_an_assistant_call_connects_and_starts(api, world, monkeypatch):
    """Only an assistant's own call counts, and only for its own person."""
    alice, bob, _ = world
    monkeypatch.setattr(get_settings().calls, "log", True)
    _login(api, alice)
    await _assistant_call(alice, writer="person")
    await _assistant_call(bob)
    waiting = {"tracked": True, "connected": False, "started": False}
    assert (await api.get("/api/connect")).json() == waiting
    await _assistant_call(alice)
    assert (await api.get("/api/connect")).json() == {
        "tracked": True,
        "connected": True,
        "started": True,
    }


async def test_a_new_drop_waits_for_the_next_call(api, world, monkeypatch):
    """After files are added, the start step waits for a call made later."""
    alice, _bob, _ = world
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().jumpstart, "enabled", True)
    _login(api, alice)
    await _assistant_call(alice)
    made = await api.post(
        "/api/jumpstart",
        json={"files": [{"name": "notes.txt", "size": 5, "mime": "text/plain"}]},
        headers=CSRF,
    )
    assert made.status_code == 200
    assert (await api.get("/api/connect")).json() == {
        "tracked": True,
        "connected": True,
        "started": False,
    }
    await _assistant_call(alice)
    assert (await api.get("/api/connect")).json()["started"] is True


async def test_signed_out_is_refused(api):
    """The status needs a session."""
    assert (await api.get("/api/connect")).status_code == 401
