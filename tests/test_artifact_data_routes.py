"""Storage wire contracts never disclose submitted values to telemetry."""

# ruff: noqa: F811
from unittest.mock import patch

import pytest
from conftest import _login, caller_for
from starlette.requests import Request
from test_artifact_data import tracker  # noqa: F401
from test_artifact_shares import app_role, make, shared_world  # noqa: F401

CSRF = {"X-Reef-Csrf": "1"}


async def test_member_wire_consent_controls_and_csrf(api, shared_world, tracker):
    """All data calls need CSRF; the main page gets consent status and controls."""
    _, bob, _, _, _ = shared_world
    path = f"/api/artifacts/team/{tracker}"
    _login(api, bob)
    async with app_role():
        page = await api.get(path)
        assert page.json()["keeps_data"] is True
        assert page.json()["data"]["consent"] == "ask"
        payload = {"version": 1, "op": "get", "key": "entry"}
        assert (await api.post(path + "/data", json=payload)).status_code == 403
        refused = await api.post(path + "/data", json=payload, headers=CSRF)
        assert refused.status_code == 403 and refused.json()["error"] == "data_consent"
        assert (
            await api.put(path + "/data/consent", json={"version": 1}, headers=CSRF)
        ).status_code == 204
        saved = await api.post(
            path + "/data", json=payload | {"op": "set", "value": "kept"}, headers=CSRF
        )
        assert saved.json() == {
            "result": {"key": "entry", "value": "kept", "shared": False}
        }
        assert (
            await api.delete(path + "/data/consent", headers=CSRF)
        ).status_code == 204
        revoked = await api.post(path + "/data", json=payload, headers=CSRF)
        assert revoked.status_code == 403 and revoked.json()["error"] == "data_consent"
        assert (
            await api.delete(path + "/data?shared=false", headers=CSRF)
        ).status_code == 204


async def test_public_snapshot_has_own_budget_and_no_session(
    api, shared_world, tracker, monkeypatch
):
    """Public data has a separate limiter and never consults a cookie."""
    from reef.web import public_shares

    alice, _, _, _, _ = shared_world
    grant = await make(alice, tracker, shows_data=True)
    monkeypatch.setattr(public_shares, "data_limit", public_shares.Limit(1))
    with patch.object(
        Request, "cookies", property(lambda _: pytest.fail("read session"))
    ):
        async with app_role():
            snapshot = await api.post(
                "/api/shared/link/data", json={"token": grant["token"], "version": 1}
            )
            assert snapshot.json() == {"items": {}}
            limited = await api.post(
                "/api/shared/link/data", json={"token": "bad", "version": 1}
            )
            assert limited.status_code == 429 and "retry-after" in limited.headers
            assert (
                await api.post("/api/shared/link", json={"token": grant["token"]})
            ).status_code == 200


async def test_data_errors_never_record_values(
    api, shared_world, tracker, caplog, captured, monkeypatch
):
    """Bad JSON, refused values and driver exceptions emit no key or value."""
    import logging

    from reef import artifact_data

    caplog.set_level(logging.DEBUG)
    _login(api, shared_world[0])
    secret = "sentinel-private-storage-value"
    key = "sentinel-private-key"
    path = f"/api/artifacts/team/{tracker}/data"
    async with app_role():
        await api.post(path, content='{"value":"' + secret, headers=CSRF)
        await api.post(
            path,
            json={"version": 1, "op": "set", "key": key, "value": secret * 10000},
            headers=CSRF,
        )

        async def broken(*args, **kwargs):
            """Simulate a driver failure that embeds a secret."""
            raise RuntimeError(secret + key)

        monkeypatch.setattr(artifact_data, "_query", broken)
        response = await api.post(
            path,
            json={"version": 1, "op": "set", "key": key, "value": secret},
            headers=CSRF,
        )
        assert response.status_code == 500
    recorded = (
        caplog.text + str([span.attributes for span in captured.spans]) + response.text
    )
    assert secret not in recorded and key not in recorded


async def test_share_confirmation_names_saved_data_and_contribution(
    shared_world, tracker, monkeypatch
):
    """The staged effect names public saved data, and contribute grants comments plus data."""
    from reef.config import get_settings
    from reef.methods.artifact_sharing import share_artifact

    monkeypatch.setattr(get_settings().web, "session_secret", "s" * 64)
    alice, _, guest, _, _ = shared_world
    caller = caller_for(alice)
    async with app_role():
        staged = await share_artifact(
            caller, "Share tracker", "team", str(tracker), shows_data=True
        )
        assert "saved shared data" in staged["effect"]
        made = await share_artifact(
            caller,
            "Share tracker",
            "team",
            str(tracker),
            shows_data=True,
            confirm=staged["token"],
        )
        assert made["shows_data"] is True
        staged = await share_artifact(
            caller,
            "Contribute",
            "team",
            str(tracker),
            email=guest.email,
            level="contribute",
        )
        assert "shared data" in staged["effect"] and "names" in staged["effect"]


def test_python_client_storage_flags(tmp_path):
    """The Python client sends actual booleans and recognizes contribute."""
    from reef_cli.cli import build_parser, tool_call

    file = tmp_path / "tracker.html"
    file.write_text("<p>Tracker</p>")
    _, args = tool_call(
        build_parser().parse_args(
            [
                "keep-artifact",
                "team",
                str(file),
                "--title",
                "Tracker",
                "--kind",
                "html",
                "--description",
                "Tracker",
                "--keeps-data",
                "false",
            ]
        )
    )
    assert args["keeps_data"] is False
    _, args = tool_call(
        build_parser().parse_args(
            ["share-artifact", "team", "id", "--shows-data", "true"]
        )
    )
    assert args["shows_data"] is True
    _, args = tool_call(
        build_parser().parse_args(
            [
                "share-artifact",
                "team",
                "id",
                "--email",
                "reader@example.test",
                "--level",
                "contribute",
            ]
        )
    )
    assert args["level"] == "contribute"


async def test_share_form_passes_explicit_saved_data_choice(api, shared_world, tracker):
    """The member form's explicit public-data choice reaches the stored link."""
    _login(api, shared_world[0])
    async with app_role():
        made = await api.post(
            f"/api/artifacts/team/{tracker}/shares",
            json={
                "email": None,
                "level": "view",
                "version": None,
                "expires_at": None,
                "shows_data": True,
            },
            headers=CSRF,
        )
        assert made.status_code == 200
        assert made.json()["shows_data"] is True
        token = made.json()["url"].split("#")[1]
        assert (await api.post("/api/shared/link", json={"token": token})).json()[
            "data"
        ] == {"shows": True}


async def test_member_put_and_named_put_preserve_data_flag(api, shared_world, tracker):
    """Both hand-edit paths copy the current version flag."""
    from reef.artifacts import get_version

    alice, _, guest, _, _ = shared_world
    grant = await make(alice, tracker, email=guest.email, level="edit")
    for person, path, number in (
        (alice, f"/api/artifacts/team/{tracker}", 1),
        (guest, f"/api/shared/{grant['id']}", 2),
    ):
        _login(api, person)
        async with app_role():
            edited = await api.put(
                path,
                json={
                    "expected_version": number,
                    "title": "Updated",
                    "description": "Updated",
                    "source": "<p>Updated</p>",
                },
                headers=CSRF,
            )
            assert edited.status_code == 200
    async with app_role():
        from reef.access import arm

        await arm(caller_for(alice).principal)
        for number in (1, 2, 3):
            assert (await get_version(tracker, number)).keeps_data


async def test_invalid_unicode_has_fixed_data_refusals(api, shared_world, tracker):
    """Malformed Unicode cannot turn invalid input into an unexpected server fault."""
    import json

    _login(api, shared_world[0])
    async with app_role():
        value = await api.post(
            f"/api/artifacts/team/{tracker}/data",
            content=json.dumps(
                {"version": 1, "op": "set", "key": "entry", "value": "\ud800"}
            ),
            headers=CSRF,
        )
        assert value.status_code == 400 and value.json()["error"] == "data_value"
        token = await api.post(
            "/api/shared/link/data",
            content=json.dumps({"token": "\ud800" * 43, "version": 1}),
        )
        assert token.status_code == 404


async def test_body_cannot_choose_another_artifact_or_person(
    api, shared_world, tracker
):
    """Storage ids come from the route and session, never fields sent by a frame."""
    from reef.artifact_data import consent, operate

    alice, bob, _, _, ids = shared_world
    a, b = caller_for(alice).principal, caller_for(bob).principal
    async with app_role():
        await operate(
            a, artifact=tracker, version=1, op="set", key="entry", value="Alice only"
        )
        await consent(b, artifact=tracker, version=1)
    _login(api, bob)
    async with app_role():
        private = await api.post(
            f"/api/artifacts/team/{tracker}/data",
            json={
                "version": 1,
                "op": "get",
                "key": "entry",
                "person_id": str(alice.id),
            },
            headers=CSRF,
        )
        assert private.json() == {"result": None}
        wrong = await api.post(
            f"/api/artifacts/team/{ids['artifact']}/data",
            json={"version": 1, "op": "get", "key": "entry", "artifact": str(tracker)},
            headers=CSRF,
        )
        assert wrong.status_code == 404
