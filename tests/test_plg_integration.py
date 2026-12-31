"""Synthetic signup → stored source → retrieval → attribution through real routes.

Only the external OIDC provider and object storage are replaced. PostgreSQL,
identity admission, sessions, API writes, PDF extraction and retrieval are real.
"""

from urllib.parse import parse_qs, urlparse

import pytest
import test_open_door as signup_routes
from conftest import MemoryStore
from filefixtures import text_pdf
from test_open_door import _open, _walk_to_the_wall

from reef import filetext, thumbnails
from reef.access import Principal
from reef.config import get_settings
from reef.methods import Caller, capture, find
from reef.models import Onboarding
from reef.web.oidc import _seal_oauth
from reef.worker import drain

CSRF = {"X-Reef-Csrf": "1"}
door = signup_routes.door


@pytest.fixture(autouse=True)
def measurement(monkeypatch):
    monkeypatch.setattr(get_settings().calls, "log", True)
    monkeypatch.setattr(get_settings().calls, "onboarding", True)
    monkeypatch.setattr(get_settings().embedding, "url", "")
    _open(monkeypatch)
    monkeypatch.setattr(get_settings().door, "cohort", "stranger@example.test")


async def joined(client, seed, path):
    """Use actual callback, consent and admission rather than seeding a person."""
    await seed.execute("TRUNCATE open_door_admissions")
    wall = await _walk_to_the_wall(client, path)
    assert wall.status_code == 200
    assert await seed.fetchval("SELECT count(*) FROM persons") == 0
    response = await client.post("/api/auth/join", headers=CSRF)
    assert response.status_code == 200, response.text
    assert (await client.get("/api/index")).status_code == 200
    row = await seed.fetchrow("SELECT id,email FROM persons")
    caller = Caller(
        Principal(person_id=row["id"], email=row["email"]), "assistant", None
    )
    return caller, response.json()["return_to"]


@pytest.mark.parametrize(
    ("path", "entry", "destination"),
    [
        ("/app/add?entry=guide-pdf", "guide-pdf", "/app/add?entry=guide-pdf"),
        (
            "/app/connect?entry=directory-chatgpt",
            "directory-chatgpt",
            "/app/connect?entry=directory-chatgpt",
        ),
        ("/app/connect?entry=unknown", "unknown", "/app/connect?entry=unknown"),
        (
            "/app?entry=home&entry=guide-pdf",
            "unknown",
            "/app?entry=home&entry=guide-pdf",
        ),
        ("/app", "direct", "/app"),
        ("https://outside.example/app?entry=home", "unknown", "/app"),
        (
            "/app/invited/private-space?entry=invitation",
            "invitation",
            "/app/invited/private-space?entry=invitation",
        ),
    ],
)
async def test_real_admission_preserves_safe_destination_and_entry(
    door, seed, path, entry, destination
):
    client, _ = door
    caller, target = await joined(client, seed, path)
    assert target == destination
    rows = await seed.fetch("SELECT person_id,entry,verified FROM onboarding")
    assert len(rows) == 1
    assert rows[0]["person_id"] == caller.principal.person_id
    assert rows[0]["entry"] == entry and rows[0]["verified"]
    # An invitation hint never invents or joins a shared space.
    assert await seed.fetchval("SELECT count(*) FROM spaces WHERE kind='shared'") == 0
    assert await seed.fetchval("SELECT count(*) FROM spaces WHERE kind='personal'") == 1


async def test_login_retry_and_returning_account_keep_first_touch(door, seed):
    client, _ = door
    await client.get(
        "/api/auth/login", params={"return_to": "/app/connect?entry=directory-claude"}
    )
    caller, _ = await joined(client, seed, "/app/add?entry=guide-pdf")
    first = await seed.fetchrow("SELECT id,entry,started FROM onboarding")
    assert first["entry"] == "directory-claude"
    login = await client.get(
        "/api/auth/login",
        params={"return_to": "/app/connect?entry=home", "reauth": "1"},
    )
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    response = await client.get(
        "/api/auth/callback", params={"code": "return", "state": state}
    )
    assert response.status_code == 303
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 1
    assert await seed.fetchrow("SELECT id,entry,started FROM onboarding") == first
    assert (
        await seed.fetchval("SELECT person_id FROM onboarding")
        == caller.principal.person_id
    )


@pytest.mark.parametrize("failure", ["cancelled", "expired"])
async def test_auth_failure_retry_keeps_attribution_without_admitting(
    door, seed, failure
):
    client, fake = door
    path = "/app/connect?entry=directory-mcp"
    login = await client.get("/api/auth/login", params={"return_to": path})
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    if failure == "expired":
        client.cookies.set(
            "__Host-reef_oauth",
            _seal_oauth(
                state, "test-verifier", secret="test-secret", now=0, return_to=path
            ),
            domain="reef.example",
            path="/",
        )
        response = await client.get(
            "/api/auth/callback", params={"code": "expired", "state": state}
        )
    else:
        response = await client.get(
            "/api/auth/callback", params={"error": "access_denied", "state": state}
        )
    assert response.status_code == 400
    assert not fake.exchanged
    assert await seed.fetchval("SELECT count(*) FROM persons") == 0
    first = await seed.fetchval("SELECT id FROM onboarding")
    await joined(client, seed, path)
    assert await seed.fetchval("SELECT count(*) FROM onboarding") == 1
    assert await seed.fetchval("SELECT id FROM onboarding") == first
    assert await seed.fetchval("SELECT entry FROM onboarding") == "directory-mcp"


@pytest.mark.parametrize("source", ["fact", "pdf"])
async def test_admission_saved_source_retrieval_confirmation_and_measurement(
    door, seed, monkeypatch, source
):
    client, _ = door
    entry = "guide-pdf" if source == "pdf" else "guide-chatgpt"
    caller, target = await joined(client, seed, f"/app/connect?entry={entry}")
    assert target.endswith(f"entry={entry}")
    source_text = "The synthetic xylophone recital begins on 8 May at eight."
    if source == "fact":
        response = await client.put(
            "/api/engrams/personal/first-fact-synthetic.md",
            json={
                "body": source_text,
                "title": "When does the recital begin?",
                "message": "Save a synthetic first fact",
                "expected_version": 0,
            },
            headers=CSRF,
        )
        assert response.status_code == 200, response.text
    else:
        monkeypatch.setattr(get_settings().reading, "enabled", True)
        MemoryStore.objects.clear()
        for module in (capture, filetext, find, thumbnails):
            monkeypatch.setattr(module, "S3ObjectStore", MemoryStore)
        response = await client.post(
            "/api/spaces/personal/files",
            files={
                "file": (
                    "synthetic-source.pdf",
                    text_pdf([source_text]),
                    "application/pdf",
                )
            },
            data={"description": "Synthetic source"},
            headers=CSRF,
        )
        assert response.status_code == 200, response.text
        assert await drain("plg-integration") >= 1
        status = await seed.fetchval("SELECT text_status FROM attachments")
        assert status == "read"
    # These are actual retrieval methods over saved content, not mocked hits or answers.
    hits = await find.recall(caller, "Check synthetic source", question="xylophone")
    assert len(hits) == 1
    assert "8 May" in hits[0]["passage"]
    if source == "pdf":
        assert hits[0]["kind"] == "file" and hits[0]["page"] == 1
        opened = await find.open(caller, "Compare original", [hits[0]["ref"]])
        assert source_text in opened[0]["text"]
    status = (await client.get("/api/connect")).json()
    assert status["feedback"] == "ask"
    assert (
        await client.post("/api/connect/feedback", json={"useful": True}, headers=CSRF)
    ).json()["recorded"]
    await seed.execute("UPDATE onboarding SET started=started-interval '8 days'")
    assert await find.recall(caller, "Later synthetic retrieval", question="xylophone")
    row = await seed.fetchrow(
        "SELECT entry,verified,saved,recalled,confirmed,returned,returned_recall FROM onboarding"
    )
    assert row["entry"] == entry
    assert all(
        row[field]
        for field in (
            "verified",
            "saved",
            "recalled",
            "confirmed",
            "returned",
            "returned_recall",
        )
    )
    report = await Onboarding.raw(
        "SELECT * FROM reef_onboarding_weeks(true) WHERE entry={} AND stage='confirmed_then_week_two_recall' AND starts>0",
        entry,
    )
    assert len(report) == 1 and report[0]["reached"] == report[0]["denominator"] == 1
    assert report[0]["evidence"] == "explicit_then_retrieval_proxy"
    analytics = str(dict(await seed.fetchrow("SELECT * FROM onboarding")))
    assert all(
        private not in analytics
        for private in (
            source_text,
            "synthetic-source.pdf",
            "stranger@example.test",
            "first-fact-synthetic",
        )
    )
