"""Account choices persist, stay private and control real search paths."""

import asyncio

import pytest
from conftest import _login, caller_for
from test_search_files import reranker as shared_reranker
from test_search_lift import matches as shared_matches
from test_search_lift import service as shared_service

from reef import embedding, memory_settings, search
from reef.access import arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.models import Attachment, AttachmentStatus, FilePage, Link

matches = shared_matches
service = shared_service
reranker = shared_reranker
CSRF = {"X-Reef-Csrf": "1"}


async def test_defaults_partial_updates_reset_and_account_isolation(api, world):
    """Saving one switch leaves other switches and other accounts alone."""
    alice, bob, _ = world
    _login(api, alice)
    original = (await api.get("/api/me/memory")).json()
    assert original["values"] == memory_settings.defaults()
    for name in ("priming", "semantic"):
        response = await api.patch(
            "/api/me/memory", json={name: not original["values"][name]}, headers=CSRF
        )
        assert response.status_code == 200
    saved = (await api.get("/api/me/memory")).json()["values"]
    assert saved == original["values"] | {"priming": True, "semantic": False}
    _login(api, bob)
    assert (await api.get("/api/me/memory")).json()["values"] == original["values"]
    _login(api, alice)
    reset = await api.patch("/api/me/memory", json={"priming": None}, headers=CSRF)
    assert reset.json()["values"] == original["values"] | {"semantic": False}


@pytest.mark.parametrize(
    "body",
    [
        {"priming": 1},
        {"priming": "false"},
        {"person_id": "someone"},
        {"unknown": True},
        {"priming": True, "bad": False},
        [],
        {},
    ],
)
async def test_bad_changes_are_rejected_atomically(api, world, body):
    """Only known boolean or null choices are accepted, with no partial writes."""
    alice, _, _ = world
    _login(api, alice)
    before = (await api.get("/api/me/memory")).json()
    response = await api.patch("/api/me/memory", json=body, headers=CSRF)
    assert response.status_code == 400
    assert (await api.get("/api/me/memory")).json() == before


async def test_authentication_and_csrf(api, world, monkeypatch):
    """Reading needs a session; changing choices also needs the CSRF header."""
    monkeypatch.setattr(get_settings().dev, "insecure", False)
    assert (await api.get("/api/me/memory")).status_code == 401
    assert (
        await api.patch("/api/me/memory", json={"priming": True}, headers=CSRF)
    ).status_code == 401
    _login(api, world[0])
    assert (
        await api.patch("/api/me/memory", json={"priming": True})
    ).status_code == 403


async def test_rls_and_column_grants(world, probe):
    """The ordinary app role can change its own choices but no other person's."""
    alice, bob, _ = world
    async with probe.transaction():
        await probe.execute(
            "SELECT set_config('app.person_id', $1, true)", str(alice.id)
        )
        assert (
            await probe.execute(
                "UPDATE persons SET search_priming = true WHERE id = $1", alice.id
            )
            == "UPDATE 1"
        )
        assert (
            await probe.execute(
                "UPDATE persons SET search_priming = true WHERE id = $1", bob.id
            )
            == "UPDATE 0"
        )
        assert (
            await probe.fetchval(
                "SELECT search_priming FROM persons WHERE id = $1", bob.id
            )
            is None
        )


async def test_unavailable_services_keep_choices_without_enabling_services(
    api, world, monkeypatch
):
    """A saved preference does not enable globally unavailable infrastructure."""
    settings = get_settings()
    monkeypatch.setattr(settings.reading, "enabled", False)
    monkeypatch.setattr(settings.rerank, "enabled", False)
    monkeypatch.setattr(settings.embedding, "url", "")
    monkeypatch.setattr(settings.search, "log", False)
    _login(api, world[0])
    response = await api.patch(
        "/api/me/memory",
        json={name: True for name in memory_settings.NAMES},
        headers=CSRF,
    )
    body = response.json()
    assert all(body["values"].values())
    assert body["available"] == dict.fromkeys(memory_settings.NAMES, False) | {
        "spreading": True
    }
    resolved = await memory_settings.for_search(caller_for(world[0]).principal)
    assert not resolved.file_text and not resolved.rerank
    assert resolved.priming and resolved.spreading
    assert not settings.search.priming and not settings.search.spreading


@pytest.mark.parametrize("mechanism", ["priming", "spreading"])
async def test_account_opt_in_lifts_and_opt_out_restores_order(matches, mechanism):
    """Per-account opt-in works with global defaults off and is reversible."""
    me, rows = matches
    async with transaction_scope():
        await arm(me)
        await Link(
            from_engram_id=rows[0].id,
            to_engram_id=rows[5].id,
            kind="references",
            source="author",
            author_id=me.person_id,
        ).save()
    arguments = {
        "limit": 5,
        "semantic": False,
        "rerank": False,
        "earlier": [[rows[5].id]],
    }
    before = await search.search_engrams(me, "car", **arguments)
    await memory_settings.update(me, {mechanism: True})
    after = await search.search_engrams(me, "car", **arguments)
    assert after[4]["path"] == rows[5].path
    assert before[4]["path"] == rows[4].path
    # Exact searches still bypass both experimental stages.
    exact = await search.search_engrams(me, '"car"', **arguments)
    assert all("why" not in hit for hit in exact)
    await memory_settings.update(me, {mechanism: False})
    assert await search.search_engrams(me, "car", **arguments) == before


async def test_concurrent_accounts_keep_independent_semantic_choices(
    household, monkeypatch
):
    """Concurrent searches use separate snapshots, without changing global flags."""
    first = caller_for(household["wouter"]).principal
    second = caller_for(household["partner"]).principal
    await memory_settings.update(first, {"semantic": False})
    calls = []

    async def embed(query):
        """Yield while observing which searches call the embedding service."""
        calls.append(query)
        await asyncio.sleep(0)

    monkeypatch.setattr(embedding, "embed_question", embed)
    await asyncio.gather(
        search.search_engrams(first, "first"), search.search_engrams(second, "second")
    )
    assert calls == ["second"]
    # Explicit caller restrictions remain stronger than account opt-in.
    await search.search_engrams(second, "restricted", semantic=False)
    assert calls == ["second"]


async def test_file_text_choice_changes_content_matches_only(matches, monkeypatch):
    """Turning file text off leaves filename search and stored text intact."""
    me, rows = matches
    monkeypatch.setattr(get_settings().reading, "enabled", True)
    async with transaction_scope():
        await arm(me)
        file = Attachment(
            space_id=rows[0].space_id,
            object_key="memory-file",
            filename="timetable.pdf",
            mime="application/pdf",
            byte_size=1,
            status=AttachmentStatus.READY.value,
        )
        await file.save()
        await FilePage(
            attachment_id=file.id, number=1, text="xylophone", reader="tesseract"
        ).save()
    assert await search.search_engrams(me, "xylophone", semantic=False, rerank=False)

    await memory_settings.update(me, {"file_text": False})
    assert not await search.search_engrams(
        me, "xylophone", semantic=False, rerank=False
    )
    assert await search.search_engrams(
        me, "timetable.pdf", semantic=False, rerank=False
    )
    await memory_settings.update(me, {"file_text": True})
    assert await search.search_engrams(me, "xylophone", semantic=False, rerank=False)


async def test_rerank_choice_skips_service_and_respects_caller(matches, reranker):
    """Account opt-out and caller opt-out both avoid sending reranking requests."""
    me, _ = matches
    await memory_settings.update(me, {"rerank": False})
    await search.search_engrams(me, "car", semantic=False)
    assert not reranker.documents
    await memory_settings.update(me, {"rerank": True})
    await search.search_engrams(me, "car", semantic=False, rerank=False)
    assert not reranker.documents
    await search.search_engrams(me, "car", semantic=False)
    assert reranker.documents


async def test_explicit_opt_out_wins_over_global_defaults(matches, monkeypatch):
    """A person's off choices stay off when deployment defaults change."""
    me, rows = matches
    baseline = await search.search_engrams(me, "car", semantic=False, rerank=False)
    await memory_settings.update(me, {"priming": False, "spreading": False})
    monkeypatch.setattr(get_settings().search, "priming", True)
    monkeypatch.setattr(get_settings().search, "spreading", True)
    assert (
        await search.search_engrams(
            me, "car", semantic=False, rerank=False, earlier=[[rows[5].id]]
        )
        == baseline
    )


async def test_brief_never_reads_history_when_account_opts_in(matches, monkeypatch):
    """Brief's explicit empty history still prevents priming and log reads."""
    from reef import searchlog, usage
    from reef.methods import Caller
    from reef.methods.find import brief

    me, _ = matches
    await memory_settings.update(me, {"priming": True})

    calls = []

    async def history(*args):
        """Record any session-history read, even if the lift catches an error."""
        calls.append(args)
        return []

    monkeypatch.setattr(searchlog, "earlier_results", history)
    monkeypatch.setattr(usage, "current_session_id", lambda: "made-session")
    result = await brief(
        Caller(principal=me, writer="assistant", session_id="made-session"), "", "car"
    )
    assert result["engrams"]
    assert not calls
