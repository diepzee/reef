"""Validate actual provider output and the oldest supported consumer contract."""

import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from test_native_sign_in import ROOT, authorization, grants, sign_in  # noqa: F401

ROOT_DIR = Path(__file__).resolve().parents[1]
CONTRACT = yaml.safe_load((ROOT_DIR / "contracts/http/reef.openapi.yaml").read_text())
FIXTURES = json.loads((ROOT_DIR / "contracts/http/fixtures/native-v1.json").read_text())
OLD = json.loads((ROOT_DIR / "contracts/http/compat/v1-auth.schema.json").read_text())


def validate(schema, payload):
    Draft202012Validator(
        {"$ref": "#/components/schemas/" + schema, "components": CONTRACT["components"]}
    ).validate(payload)


@pytest.mark.parametrize(
    "key,schema",
    [
        ("token", "Token"),
        ("person", "Person"),
        ("unauthenticated", "Error"),
        ("version_conflict", "Error"),
        ("storage_limit", "Error"),
        ("not_found", "Error"),
    ],
)
def test_shared_consumer_fixtures(key, schema):
    validate(schema, FIXTURES[key])
    Draft202012Validator(OLD["$defs"][schema]).validate(FIXTURES[key])


async def test_real_provider_and_old_consumer_contract(api, world):
    creds, _ = await sign_in(api, world[0])
    validate("Token", creds)
    Draft202012Validator(OLD["$defs"]["Token"]).validate(creds)
    headers = authorization(creds["access_token"])
    for path, schema in [
        ("/me", "Person"),
        ("/me/storage", "Storage"),
        ("/me/devices", "Devices"),
        ("/index", "Index"),
        ("/folders", "Folders"),
        ("/items", "Items"),
    ]:
        response = await api.get(ROOT + path, headers=headers)
        assert response.status_code == 200, response.text
        validate(schema, response.json())
        if schema == "Person":
            Draft202012Validator(OLD["$defs"]["Person"]).validate(response.json())
    response = await api.get(ROOT + "/me")
    assert response.status_code == 401
    validate("Error", response.json())


def test_openapi_paths_are_registered_by_real_server():
    from reef.server import mcp

    routes = {
        r.path.replace("{path:path}", "{path}").replace("{key:path}", "{key}"): r
        for r in mcp.http_app().routes
        if hasattr(r, "path")
    }
    for path, operations in CONTRACT["paths"].items():
        assert path in routes, path
        # Starlette can have multiple routes at one path, so compare all methods.
        methods = {
            m.lower()
            for r in mcp.http_app().routes
            if getattr(r, "path", "")
            .replace("{path:path}", "{path}")
            .replace("{key:path}", "{key}")
            == path
            for m in getattr(r, "methods", [])
        }
        assert set(operations) <= methods
