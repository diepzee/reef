"""Consent preserves destinations, and pre-verification cookies cannot be reused."""

import json

import pytest
from test_invite_link import SAFE_PATHS, UNSAFE_PATHS

from reef.web.oidc import _b64, _sign, seal_join, unseal_join


@pytest.mark.parametrize("path", SAFE_PATHS + UNSAFE_PATHS)
def test_consent_rechecks_return_path(path):
    token = seal_join("x@example.test", "sub-x", "X", secret="k", now=1000)
    from reef.web.oidc import _unb64, safe_return_path

    doc = json.loads(_unb64(token.split(".")[0]))
    doc["rt"] = path
    payload = json.dumps(doc).encode()
    token = f"{_b64(payload)}.{_sign(payload, 'k')}"
    assert unseal_join(token, secret="k", now=1001) == (
        "x@example.test",
        "sub-x",
        "X",
        safe_return_path(path),
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"verified": False},
        {"verified": "true"},
        {"verified": None},
        {"exp": "bad"},
        {"exp": None},
        {"exp": float("nan")},
        {"exp": float("inf")},
        {"exp": 1000},
        {"sb": ""},
        {"em": []},
    ],
)
def test_invalid_or_expired_consent_is_refused(changes):
    doc = {"em": "x@example.test", "sb": "s", "dn": "X", "verified": True, "exp": 1600}
    doc.update(changes)
    payload = json.dumps(doc).encode()
    token = f"{_b64(payload)}.{_sign(payload, 'k')}"
    assert unseal_join(token, secret="k", now=1000) is None


def test_pre_fix_consent_must_verify_again():
    payload = json.dumps(
        {"em": "x@example.test", "sb": "s", "dn": "X", "exp": 1600}
    ).encode()
    token = f"{_b64(payload)}.{_sign(payload, 'k')}"
    assert unseal_join(token, secret="k", now=1000) is None
