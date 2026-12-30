"""Synthetic note-sharing consent and recipient access across real DB boundaries."""

import asyncio
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
import pytest_asyncio
from conftest import _login, caller_for, save_as
from test_invite_link import site  # noqa: F401

from reef.config import get_settings
from reef.methods import Caller, MethodError, staged
from reef.methods.find import open as open_notes
from reef.methods.find import recall

CSRF = {"X-Reef-Csrf": "1"}
TEXT = "The synthetic Atlas launch is on 8 May.\n\nPrivate control: vault 723."
PASSAGE = "The synthetic Atlas launch is on 8 May."
VALUES = {
    "space": "personal",
    "path": "atlas.md",
    "destination": "team",
    "email": "nora@example.test",
}


@pytest_asyncio.fixture
async def notes(api, world, monkeypatch):
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example")
    # The API fixture seals short test-secret session cookies; staged actions have
    # their own derived-key helper, which we stub only for this fixture.
    monkeypatch.setattr(staged, "_secret", lambda: "s" * 64)
    alice, bob, team = world
    await save_as(caller_for(alice), "personal", "atlas.md", TEXT, title="Atlas launch")
    _login(api, alice)
    return alice, bob, team


async def preview(api, values=VALUES):
    response = await api.post("/api/note-invitations", json=values, headers=CSRF)
    assert response.status_code == 200, response.text
    return response.json()


async def confirm(api, consent, values=VALUES):
    return await api.post(
        "/api/note-invitations",
        json={**values, "confirm": consent["token"]},
        headers=CSRF,
    )


def endpoint(receipt):
    return urlparse(receipt["link"]).path.replace("/app/", "/api/", 1)


async def test_preview_cancel_has_no_content_or_membership_effect(api, notes, seed):
    result = await preview(api)
    assert result["text"] == TEXT
    assert result["original_moves"]
    assert "future additions" in result["access"]
    assert {m["email"] for m in result["members"]} == {"alice@x.com", "bob@x.com"}
    assert (await api.get("/api/engrams/personal/atlas.md")).json()["body"] == TEXT
    assert (await api.get("/api/engrams/team/atlas.md")).status_code == 404
    assert not await seed.fetchval(
        "SELECT count(*) FROM persons WHERE email = $1", VALUES["email"]
    )
    assert not await seed.fetchval("SELECT count(*) FROM used_write_tokens")


async def test_whole_note_confirmation_retry_and_revoked_retry(api, notes, seed):
    consent = await preview(api)
    response = await confirm(api, consent)
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt["link"].endswith("?entry=invitation")
    assert "Atlas" not in receipt["message"] and "vault" not in receipt["message"]
    assert "@" not in receipt["link"]
    assert (await api.get("/api/engrams/team/atlas.md")).json()["body"] == TEXT
    assert TEXT not in (await api.get("/api/engrams/personal/atlas.md")).json()["body"]
    assert (await confirm(api, consent)).json() == receipt
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM persons WHERE email = $1", VALUES["email"]
        )
        == 1
    )
    removed = await api.delete(
        f"/api/spaces/team/members/{VALUES['email']}", headers=CSRF
    )
    assert removed.status_code == 200
    assert (await confirm(api, consent)).status_code == 400
    assert not await seed.fetchval(
        "SELECT count(*) FROM persons WHERE email = $1", VALUES["email"]
    )


async def test_section_is_exact_and_private_control_stays_personal(api, notes):
    values = {**VALUES, "section": PASSAGE, "to_path": "launch.md"}
    consent = await preview(api, values)
    assert consent["text"] == PASSAGE
    response = await confirm(api, consent, values)
    assert response.status_code == 200, response.text
    assert (await api.get("/api/engrams/team/launch.md")).json()["body"] == PASSAGE
    assert (
        "vault 723" in (await api.get("/api/engrams/personal/atlas.md")).json()["body"]
    )


@pytest.mark.parametrize("change", ["recipient", "source", "members", "expiry"])
async def test_changed_or_expired_consent_cannot_share(api, notes, monkeypatch, change):
    consent = await preview(api)
    values = VALUES
    if change == "recipient":
        values = {**VALUES, "email": "another@example.test"}
    elif change == "source":
        await save_as(
            caller_for(notes[0]), "personal", "atlas.md", "Changed after preview"
        )
    elif change == "members":
        assert (
            await api.delete("/api/spaces/team/members/bob@x.com", headers=CSRF)
        ).status_code == 200
    else:
        now = staged.time.time()
        monkeypatch.setattr(staged.time, "time", lambda: now + 601)
    response = await confirm(api, consent, values)
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "stale_token"
    assert (await api.get("/api/engrams/team/atlas.md")).status_code == 404


async def test_budget_failure_rolls_back_promotion_and_token(api, notes, seed):
    for number in range(5):
        response = await api.post(
            "/api/spaces/team/invites",
            json={"email": f"new{number}@example.test"},
            headers=CSRF,
        )
        assert response.status_code == 200
    consent = await preview(api)
    response = await confirm(api, consent)
    assert response.status_code == 429
    assert (await api.get("/api/engrams/personal/atlas.md")).json()["body"] == TEXT
    assert (await api.get("/api/engrams/team/atlas.md")).status_code == 404
    assert not await seed.fetchval("SELECT count(*) FROM used_write_tokens")


async def test_existing_membership_and_shared_original_are_preserved(api, notes, seed):
    await save_as(caller_for(notes[0]), "team", "shared.md", PASSAGE)
    values = {**VALUES, "space": "team", "path": "shared.md", "email": "bob@x.com"}
    consent = await preview(api, values)
    assert not consent["original_moves"]
    before = await seed.fetchval("SELECT count(*) FROM memberships")
    result = await confirm(api, consent, values)
    assert result.status_code == 200
    assert (await api.get("/api/engrams/team/shared.md")).json()["version"] == 1
    assert await seed.fetchval("SELECT count(*) FROM memberships") == before
    _login(api, notes[1])
    assert (await api.get("/api/note-invitations/options")).json() == {"spaces": []}
    assert (
        await api.post("/api/note-invitations", json=values, headers=CSRF)
    ).status_code == 400


async def test_concurrent_confirmation_creates_one_shared_note_and_invitation(
    api, notes, seed
):
    consent = await preview(api)
    responses = await asyncio.gather(confirm(api, consent), confirm(api, consent))
    assert [r.status_code for r in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM engrams WHERE space_id=$1 AND path='atlas.md'",
            notes[2].id,
        )
        == 1
    )
    assert (
        await seed.fetchval(
            "SELECT count(*) FROM persons WHERE email=$1", VALUES["email"]
        )
        == 1
    )


async def test_source_has_no_authority_wrong_account_removed_source_and_revocation(
    api, notes, graph
):
    values = {
        **VALUES,
        "email": "bob@x.com",
        "section": PASSAGE,
        "to_path": "launch.md",
    }
    response = await confirm(api, await preview(api, values), values)
    target = endpoint(response.json())
    api.cookies.clear()
    assert (await api.get(target)).status_code == 401
    wrong = await graph.person("wrong@x.com", "Wrong account")
    await graph.personal_space(wrong)
    _login(api, wrong)
    refused = await api.get(target)
    assert refused.status_code == 404 and "Atlas" not in refused.text
    _login(api, notes[1])
    metadata = await api.get(target)
    assert metadata.json()["contributor"] == "Alice"
    assert "body" not in metadata.json()
    opened = await api.post(target, headers=CSRF)
    assert opened.json()["body"] == PASSAGE
    assert opened.headers["cache-control"] == "no-store"
    assert (await api.get(target + "/source")).json()["body"] == PASSAGE
    assert (
        await api.get(f"/api/invited/{notes[2].id}/note/{uuid4()}")
    ).status_code == 404
    _login(api, notes[0])
    assert (
        await api.delete("/api/spaces/team/members/bob@x.com", headers=CSRF)
    ).status_code == 200
    _login(api, notes[1])
    for suffix in ("", "/source"):
        assert (await api.get(target + suffix)).status_code == 404
    assert (await api.post(target, headers=CSRF)).status_code == 404


async def test_two_accounts_distinct_assistant_clients_cite_only_authorized_source(
    api, notes
):
    alice, bob, _ = notes
    values = {**VALUES, "email": bob.email, "section": PASSAGE, "to_path": "launch.md"}
    assert (await confirm(api, await preview(api, values), values)).status_code == 200
    owner = Caller(caller_for(alice).principal, "assistant", "synthetic-claude-owner")
    recipient = Caller(
        caller_for(bob).principal, "assistant", "synthetic-chatgpt-recipient"
    )
    assert owner.session_id != recipient.session_id
    owner_private = await open_notes(
        owner, "Synthetic permission control", refs=["personal/atlas.md"]
    )
    assert "vault 723" in str(owner_private)
    hits = await recall(
        recipient, "Synthetic shared retrieval", question="Atlas launch", space="team"
    )
    selected = next(hit for hit in hits if hit.get("ref") == "team/launch.md")
    assert PASSAGE in selected["passage"]
    assert selected["author"] == "Alice"
    opened = await open_notes(
        recipient, "Synthetic source attribution", refs=[selected["ref"]]
    )
    assert PASSAGE in str(opened) and "vault 723" not in str(opened)
    controls = await recall(
        recipient, "Synthetic private exclusion", question="vault 723"
    )
    assert "vault 723" not in str(controls)
    denied = await open_notes(
        recipient, "Synthetic denied private control", refs=["personal/atlas.md"]
    )
    assert "vault 723" not in str(denied)
    assert (
        await api.delete("/api/spaces/team/members/bob@x.com", headers=CSRF)
    ).status_code == 200
    with pytest.raises(MethodError):
        await recall(
            recipient,
            "Synthetic removed membership",
            question="Atlas launch",
            space="team",
        )
    assert PASSAGE not in str(
        await open_notes(
            recipient, "Synthetic revoked reference", refs=[selected["ref"]]
        )
    )


async def test_verified_invitee_keeps_source_destination_through_signin(
    site,  # noqa: F811
    world,
    monkeypatch,
):
    client, fake = site
    monkeypatch.setattr(staged, "_secret", lambda: "s" * 64)
    alice, _, _ = world
    await save_as(caller_for(alice), "personal", "atlas.md", PASSAGE)
    _login(client, alice)
    response = await confirm(client, await preview(client))
    receipt = response.json()
    parsed = urlparse(receipt["link"])
    back = parsed.path + "?" + parsed.query
    client.cookies.clear()
    login = await client.get("/api/auth/login", params={"return_to": back})
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    fake.sign_in_as(VALUES["email"])
    callback = await client.get(
        "/api/auth/callback", params={"code": "c", "state": state}
    )
    assert callback.headers["location"] == back
    assert (await client.post(endpoint(receipt), headers=CSRF)).json()[
        "body"
    ] == PASSAGE


async def test_removing_the_selected_note_invalidates_its_link(api, notes):
    values = {**VALUES, "email": "bob@x.com"}
    response = await confirm(api, await preview(api, values), values)
    target = endpoint(response.json())
    assert (
        await api.delete("/api/engrams/team/atlas.md", headers=CSRF)
    ).status_code == 200
    _login(api, notes[1])
    assert (await api.get(target)).status_code == 404
    assert (await api.post(target, headers=CSRF)).status_code == 404
    assert (await api.get(target + "/source")).status_code == 404


async def test_existing_viewer_is_not_upgraded_by_note_invitation(api, notes, seed):
    await seed.execute(
        "UPDATE memberships SET role='viewer' WHERE person_id=$1 AND space_id=$2",
        notes[1].id,
        notes[2].id,
    )
    values = {**VALUES, "email": "bob@x.com"}
    consent = await preview(api, values)
    assert "Existing members keep their current role" in consent["access"]
    assert (await confirm(api, consent, values)).status_code == 200
    assert (
        await seed.fetchval(
            "SELECT role FROM memberships WHERE person_id=$1 AND space_id=$2",
            notes[1].id,
            notes[2].id,
        )
        == "viewer"
    )
    _login(api, notes[1])
    assert (await api.get("/api/engrams/team/atlas.md")).status_code == 200
    refused = await api.put(
        "/api/engrams/team/atlas.md",
        json={"body": "Unauthorized change", "message": "test"},
        headers=CSRF,
    )
    assert refused.status_code == 403
