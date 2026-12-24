"""Request-level auth: cookie -> principal, CSRF guard, dev fallback."""

from uuid import uuid4

import pytest
from starlette.requests import Request
from starlette.responses import Response

from reef.access import Principal
from reef.config import get_settings
from reef.web.requests import (
    CsrfRejected,
    Unauthenticated,
    cookie_secure,
    principal_from_request,
    require_csrf,
    set_session_cookie,
)
from reef.web.session import seal


def _request(headers: dict[str, str] | None = None, method: str = "GET") -> Request:
    """Construct a bare Starlette request from headers and method."""
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    scope = {"type": "http", "method": method, "headers": raw, "path": "/api/x"}
    return Request(scope)


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    """Inject test session secret and disable dev mode."""
    monkeypatch.setattr(get_settings().web, "session_secret", "test-secret")
    monkeypatch.setattr(get_settings().dev, "insecure", False)


def test_valid_cookie_yields_principal():
    """Unsealing a valid cookie yields the principal."""
    pid = uuid4()
    token = seal(pid, "a@b.com", secret="test-secret")
    principal = principal_from_request(_request({"cookie": f"reef_session={token}"}))
    assert principal == Principal(person_id=pid, email="a@b.com")


def test_former_cookie_name_is_still_accepted():
    """A session issued before the cookie was renamed keeps working."""
    pid = uuid4()
    token = seal(pid, "a@b.com", secret="test-secret")
    principal = principal_from_request(_request({"cookie": f"rif_session={token}"}))
    assert principal == Principal(person_id=pid, email="a@b.com")


def test_renewal_moves_the_session_to_the_new_cookie_name():
    """Reissuing a session sets the new name and clears the former one."""
    response = Response()
    set_session_cookie(
        response, Principal(person_id=uuid4(), email="a@b.com"), secure=True
    )
    headers = response.headers.getlist("set-cookie")
    assert any(
        h.startswith("__Host-reef_session=") and "Max-Age=0" not in h for h in headers
    )
    assert any(h.startswith("reef_session=") and "Max-Age=0" in h for h in headers)
    assert any(h.startswith("rif_session=") and "Max-Age=0" in h for h in headers)


def test_missing_cookie_raises():
    """Missing cookie raises Unauthenticated."""
    with pytest.raises(Unauthenticated):
        principal_from_request(_request())


def test_bad_cookie_raises():
    """Malformed token raises Unauthenticated."""
    with pytest.raises(Unauthenticated):
        principal_from_request(_request({"cookie": "reef_session=junk"}))


def test_csrf_required_on_mutation():
    """CSRF header required for mutations; not for reads."""
    with pytest.raises(CsrfRejected):
        require_csrf(_request(method="PUT"))
    require_csrf(_request({"x-reef-csrf": "1"}, method="PUT"))  # no raise
    require_csrf(_request(method="GET"))  # reads never need it


def test_cookie_secure_default_true():
    """Secure is on by default -- it must not depend on request scheme.

    Regression test: callers used to derive ``secure`` from
    ``request.url.scheme``, which is always ``"http"`` behind Railway's
    TLS-terminating proxy.
    """
    assert cookie_secure() is True


def test_cookie_secure_false_with_dev_insecure(monkeypatch):
    """REEF_DEV_INSECURE=1 is the only thing that turns Secure off."""
    monkeypatch.setattr(get_settings().dev, "insecure", True)
    assert cookie_secure() is False


def test_set_session_cookie():
    """Setting a session cookie seals the token and sets flags."""
    response = Response()
    set_session_cookie(
        response, Principal(person_id=uuid4(), email="a@b.com"), secure=True
    )
    header = response.headers["set-cookie"]
    assert "reef_session=" in header
    assert "HttpOnly" in header
    assert "SameSite=lax" in header.lower() or "samesite=lax" in header.lower()
    assert "Secure" in header


def test_host_cookie_wins_over_plain_and_former_names():
    """The host-only session wins even when an older cookie appears first."""
    pid = uuid4()
    token = seal(pid, "new@b.com", secret="test-secret")
    old = seal(uuid4(), "old@b.com", secret="test-secret")
    request = _request(
        {
            "cookie": f"reef_session={old}; rif_session={old}; __Host-reef_session={token}"
        }
    )
    assert principal_from_request(request).person_id == pid


def test_invalid_host_cookie_does_not_fall_back():
    """An invalid preferred name never selects a lower-trust cookie."""
    token = seal(uuid4(), "old@b.com", secret="test-secret")
    for bad in ("", "broken"):
        with pytest.raises(Unauthenticated):
            principal_from_request(
                _request({"cookie": f"__Host-reef_session={bad}; reef_session={token}"})
            )


@pytest.mark.parametrize("secure", [True, False])
def test_session_names_and_clearing(secure):
    """New secure sessions use host-only names; clearing removes all names."""
    from http.cookies import SimpleCookie

    from reef.web.requests import clear_session_cookie

    response = Response()
    set_session_cookie(
        response, Principal(person_id=uuid4(), email="a@b.com"), secure=secure
    )
    active = SimpleCookie(response.headers.getlist("set-cookie")[0])
    [name] = active
    assert name == ("__Host-reef_session" if secure else "reef_session")
    assert bool(active[name]["secure"]) is secure
    assert active[name]["path"] == "/"
    assert not active[name]["domain"]
    cleared = Response()
    clear_session_cookie(cleared)
    names = {
        header.split("=", 1)[0] for header in cleared.headers.getlist("set-cookie")
    }
    assert names == {"__Host-reef_session", "reef_session", "rif_session"}
    assert all(
        "Max-Age=0" in header for header in cleared.headers.getlist("set-cookie")
    )
