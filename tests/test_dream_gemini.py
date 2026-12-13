"""Exercise the Gemini client without credentials or network access."""

import asyncio
import json
import logging
import math

import httpx
import pytest
from opentelemetry.context import _SUPPRESS_INSTRUMENTATION_KEY, get_value
from pydantic import ValidationError

from reef.config import DreamSettings
from reef.dream_model import OUTPUT_SCHEMA, GeminiDreamModel
from reef.dreams import DreamRefused


def reply():
    """Return a fake Gemini response with thoughts, non-text parts and usage.

    :returns: a provider response independent of the planner
    """
    return {
        "usageMetadata": {
            "promptTokenCount": 100,
            "candidatesTokenCount": 20,
            "thoughtsTokenCount": 30,
        },
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "parts": [
                        {"thought": True, "text": "PRIVATE THOUGHT"},
                        {"inlineData": {"mimeType": "image/png", "data": "unused"}},
                        {"text": '{"describes_present": false, "changes": []}'},
                    ]
                },
            }
        ],
    }


@pytest.mark.parametrize("thinking", ["LOW", "HIGH"])
async def test_gemini_request_usage_and_privacy(monkeypatch, caplog, thinking):
    """Use the configured thinking level and count paid thought tokens."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake-developer")
    stored = []

    async def persist(usage, settle=False):
        """Save numeric values, including the initial conservative reservation."""
        stored.append((usage.input_tokens, usage.output_tokens, usage.cost_microusd))
        requests.append(usage.requests)

    requests = []

    async def respond(request):
        """Verify the provider wire format and authentication."""
        assert get_value(_SUPPRESS_INSTRUMENTATION_KEY) is True
        payload = json.loads(request.content)
        config = payload["generationConfig"]
        assert config["thinkingConfig"] == {
            "thinkingLevel": thinking,
            "includeThoughts": False,
        }
        assert config["responseMimeType"] == "application/json"
        assert config["responseJsonSchema"] == OUTPUT_SCHEMA
        assert config["candidateCount"] == 1
        assert config["maxOutputTokens"] == 4096
        assert (
            json.loads(payload["contents"][0]["parts"][0]["text"])["note"]
            == "PRIVATE NOTE"
        )
        assert not request.url.query
        assert (
            str(request.url)
            == "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-hydrogen:generateContent"
        )
        assert request.headers["x-goog-api-key"] == "fake-developer"
        assert "authorization" not in request.headers
        return httpx.Response(200, json=reply())

    model = GeminiDreamModel(
        DreamSettings(thinking=thinking),
        persist=persist,
        transport=httpx.MockTransport(respond),
    )
    assert await model.rewrite({"note": "PRIVATE NOTE"}) == {
        "describes_present": False,
        "changes": [],
    }
    assert stored[-1] == (100, 50, 525)
    assert stored[0][2] > 4096 * 7.5
    # Thinking is recorded on its own as well as inside the billed output.
    assert (model.usage.thought_tokens, model.usage.requests) == (30, 1)
    # The reservation already records the request it is about to send.
    assert requests == [1, 1]
    assert all(
        value not in caplog.text
        for value in (
            "PRIVATE NOTE",
            "PRIVATE THOUGHT",
            "fake-developer",
        )
    )


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"usageMetadata": {"promptTokenCount": True}},
        {"usageMetadata": {"promptTokenCount": 1, "thoughtsTokenCount": -1}},
    ],
)
async def test_malformed_envelopes_keep_reservation(bad, monkeypatch):
    """Unusable usage never releases money reserved before sending."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")

    async def persist(usage, settle=False):
        """Accept numeric accounting for this transport test."""

    model = GeminiDreamModel(
        DreamSettings(),
        persist=persist,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=bad)),
    )
    with pytest.raises(DreamRefused, match="model_invalid"):
        await model.rewrite({"note": "private"})
    assert model.usage.cost_microusd > 0


@pytest.mark.parametrize("text", ["not json", "[]", '{"broken":', "null"])
async def test_malformed_json_is_refused_and_billed(text, monkeypatch, caplog):
    """Invalid output is refused without logging private response text."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    data = reply()
    data["candidates"][0]["content"]["parts"] = [{"text": text}]

    async def persist(usage, settle=False):
        """Accept numeric usage."""

    model = GeminiDreamModel(
        DreamSettings(),
        persist=persist,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=data)),
    )
    with pytest.raises(DreamRefused, match="model_invalid"):
        await model.rewrite({"note": "PRIVATE NOTE"})
    assert model.usage.cost_microusd == 525
    assert "PRIVATE NOTE" not in caplog.text


async def test_missing_key_refuses_before_sending(monkeypatch):
    """A missing API key refuses before any request or reservation."""
    monkeypatch.delenv("REEF_DREAM_GEMINI_API_KEY", raising=False)
    client = GeminiDreamModel(DreamSettings(), persist=None)
    with pytest.raises(DreamRefused, match="model_key_missing"):
        await client.rewrite({})
    assert client.usage.cost_microusd == 0


@pytest.mark.parametrize(
    "settings",
    [{"model": "../other"}, {"model": "x:streamGenerateContent?alt=sse"}],
)
def test_model_cannot_escape_fixed_endpoint(settings):
    """The model setting rejects resource path or method injection."""
    with pytest.raises(ValidationError):
        DreamSettings(**settings)


@pytest.mark.parametrize("reason", ["MAX_TOKENS", "SAFETY"])
async def test_incomplete_response_keeps_thought_cost(reason, monkeypatch):
    """A blocked or truncated answer cannot apply but still accounts for usage."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    data = reply()
    data["candidates"][0]["finishReason"] = reason

    async def persist(usage, settle=False):
        """Accept numeric accounting."""

    model = GeminiDreamModel(
        DreamSettings(),
        persist=persist,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=data)),
    )
    with pytest.raises(DreamRefused, match="model_incomplete"):
        await model.rewrite({})
    assert model.usage.output_tokens == 50
    assert model.usage.cost_microusd == 525


async def test_timeout_retry_keeps_first_reservation(monkeypatch, caplog):
    """A timeout has bounded retries and cannot erase the first request's spend."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    stored, calls = [], []

    async def persist(usage, settle=False):
        """Record each reserved or settled amount."""
        stored.append(usage.cost_microusd)

    async def respond(request):
        """Time out once, then return valid Gemini output."""
        calls.append(str(request.url))
        assert request.extensions["timeout"]["read"] == 2
        if len(calls) == 1:
            raise httpx.ReadTimeout("PRIVATE ERROR")
        return httpx.Response(200, json=reply())

    model = GeminiDreamModel(
        DreamSettings(timeout_seconds=2, retries=1),
        persist=persist,
        transport=httpx.MockTransport(respond),
    )
    assert await model.rewrite({}) == {"describes_present": False, "changes": []}
    assert len(calls) == 2 and calls[0] == calls[1]
    assert stored[-1] == stored[0] + 525
    assert "PRIVATE ERROR" not in caplog.text


def answering(data, calls=None):
    """Build a fake transport that always returns one response.

    :param data: JSON body to return with status 200
    :param calls: optional list that records each request
    :returns: a mock transport
    """

    def respond(request):
        """Record the call and return the fixed body."""
        if calls is not None:
            calls.append(request)
        return httpx.Response(200, json=data)

    return httpx.MockTransport(respond)


async def ignore(usage, settle=False):
    """Accept numeric accounting without storing it."""


async def test_blocked_prompt_is_incomplete_and_bills_input_only(monkeypatch):
    """A blocked prompt has no candidates and no output to pay for."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    data = {
        "promptFeedback": {"blockReason": "SAFETY"},
        "usageMetadata": {"promptTokenCount": 100},
    }
    model = GeminiDreamModel(DreamSettings(), persist=ignore, transport=answering(data))
    with pytest.raises(DreamRefused, match="model_incomplete"):
        await model.rewrite({})
    assert model.usage.output_tokens == 0
    assert model.usage.cost_microusd == 150


async def test_more_than_one_candidate_is_invalid(monkeypatch):
    """Only one candidate is requested, so two cannot be trusted."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    data = reply()
    data["candidates"] *= 2
    model = GeminiDreamModel(DreamSettings(), persist=ignore, transport=answering(data))
    with pytest.raises(DreamRefused, match="model_invalid"):
        await model.rewrite({})
    assert model.usage.cost_microusd == 525


@pytest.mark.parametrize(
    ("missing", "output"),
    [("candidatesTokenCount", 4096), ("thoughtsTokenCount", 20)],
)
async def test_missing_output_count_charges_full_output_bound(
    missing, output, monkeypatch
):
    """A missing answer count pays the whole output bound; missing thoughts are 0."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    data = reply()
    del data["usageMetadata"][missing]
    model = GeminiDreamModel(DreamSettings(), persist=ignore, transport=answering(data))
    assert await model.rewrite({}) == {"describes_present": False, "changes": []}
    assert model.usage.output_tokens == output
    assert model.usage.cost_microusd == 150 + math.ceil(output * 7.5)


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (400, "model_failed"),
        (401, "model_config"),
        (403, "model_config"),
        (404, "model_config"),
        (409, "model_failed"),
    ],
)
async def test_http_error_releases_reservation(status, code, monkeypatch):
    """A definite error status is not billed and is never retried."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    stored, calls = [], []

    async def persist(usage, settle=False):
        """Record each reserved or settled amount."""
        stored.append((usage.cost_microusd, settle))

    def respond(request):
        """Refuse the request."""
        calls.append(request)
        return httpx.Response(status, text="PRIVATE ERROR")

    model = GeminiDreamModel(
        DreamSettings(), persist=persist, transport=httpx.MockTransport(respond)
    )
    with pytest.raises(DreamRefused, match=code):
        await model.rewrite({})
    assert len(calls) == 1
    assert stored[0][0] > 0 and not stored[0][1]
    assert stored[-1] == (0, True)


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_temporary_errors_retry_at_no_cost(status, monkeypatch):
    """Rate limits and server errors retry, and each failed attempt costs nothing."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    monkeypatch.setattr(asyncio, "sleep", ignore_sleep)
    calls = []

    def respond(request):
        """Fail twice, then answer."""
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(status)
        return httpx.Response(200, json=reply())

    model = GeminiDreamModel(
        DreamSettings(retries=2), persist=ignore, transport=httpx.MockTransport(respond)
    )
    assert await model.rewrite({}) == {"describes_present": False, "changes": []}
    assert len(calls) == 3
    assert model.usage.cost_microusd == 525


@pytest.mark.parametrize(
    ("status", "code"), [(429, "model_quota"), (503, "model_unavailable")]
)
async def test_exhausted_temporary_errors_cost_nothing(status, code, monkeypatch):
    """When every attempt fails with a status, nothing stays reserved.

    A rate limit that outlasts every retry is about the account, not the note.
    """
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    monkeypatch.setattr(asyncio, "sleep", ignore_sleep)
    calls = []
    model = GeminiDreamModel(
        DreamSettings(retries=2),
        persist=ignore,
        transport=httpx.MockTransport(
            lambda r: calls.append(r) or httpx.Response(status)
        ),
    )
    with pytest.raises(DreamRefused, match=code):
        await model.rewrite({})
    assert len(calls) == 3
    assert model.usage.cost_microusd == 0


def quota_body(quota_id, delay=None):
    """Build a Gemini 429 body naming one quota, with private message text.

    :param quota_id: the violated quota's id
    :param delay: the requested wait, such as ``"30s"``, if any
    :returns: an error body shaped like Google's
    """
    details = [
        {
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaMetric": "PRIVATE ERROR", "quotaId": quota_id}],
        }
    ]
    if delay:
        details.append(
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}
        )
    return {
        "error": {
            "code": 429,
            "message": "PRIVATE ERROR",
            "status": "RESOURCE_EXHAUSTED",
            "details": details,
        }
    }


@pytest.mark.parametrize("status", [429, 400, 403])
async def test_free_tier_key_is_refused(status, monkeypatch, caplog):
    """A free-tier quota stops at once: Google may use free-tier data."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    calls = []
    body = quota_body("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "20s")
    model = GeminiDreamModel(
        DreamSettings(retries=2),
        persist=ignore,
        transport=httpx.MockTransport(
            lambda r: calls.append(r) or httpx.Response(status, json=body)
        ),
    )
    with pytest.raises(DreamRefused, match="model_free_tier"):
        await model.rewrite({})
    assert len(calls) == 1
    assert model.usage.cost_microusd == 0
    assert "PRIVATE ERROR" not in caplog.text


async def test_long_quota_wait_stops_without_retrying(monkeypatch, caplog):
    """A quota that recovers only after more than a minute stops the dream."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    calls = []
    body = quota_body("GenerateRequestsPerDayPerProjectPerModel", "3600s")
    model = GeminiDreamModel(
        DreamSettings(retries=2),
        persist=ignore,
        transport=httpx.MockTransport(
            lambda r: calls.append(r) or httpx.Response(429, json=body)
        ),
    )
    with pytest.raises(DreamRefused, match="model_quota"):
        await model.rewrite({})
    assert len(calls) == 1
    assert model.usage.cost_microusd == 0
    assert "PRIVATE ERROR" not in caplog.text


async def test_short_quota_wait_is_honoured(monkeypatch):
    """A short requested wait is respected before the next attempt."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    waits, calls = [], []

    async def sleep(seconds):
        """Record the wait instead of waiting."""
        waits.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    body = quota_body("GenerateRequestsPerMinutePerProjectPerModel", "30s")

    def respond(request):
        """Rate limit once, then answer."""
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, json=body)
        return httpx.Response(200, json=reply())

    model = GeminiDreamModel(
        DreamSettings(retries=2), persist=ignore, transport=httpx.MockTransport(respond)
    )
    assert await model.rewrite({}) == {"describes_present": False, "changes": []}
    assert waits == [30.0]
    assert model.usage.cost_microusd == 525


@pytest.mark.parametrize(
    "error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout]
)
async def test_unsent_request_releases_reservation(error, monkeypatch):
    """A request that never left the worker cannot be billed."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    monkeypatch.setattr(asyncio, "sleep", ignore_sleep)
    calls = []

    def respond(request):
        """Fail to connect once, then answer."""
        calls.append(request)
        if len(calls) == 1:
            raise error("PRIVATE ERROR")
        return httpx.Response(200, json=reply())

    model = GeminiDreamModel(
        DreamSettings(retries=1), persist=ignore, transport=httpx.MockTransport(respond)
    )
    assert await model.rewrite({}) == {"describes_present": False, "changes": []}
    assert model.usage.cost_microusd == 525


async def test_settled_cost_above_cap_is_recorded_then_stops(monkeypatch):
    """A finished request's cost is recorded even above the per-dream cap."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    stored, calls = [], []

    async def persist(usage, settle=False):
        """Record each amount and whether it was a settlement."""
        stored.append((usage.cost_microusd, settle))

    data = reply()
    data["usageMetadata"]["promptTokenCount"] = 200_000
    model = GeminiDreamModel(
        DreamSettings(cost_cap_usd=0.1),
        persist=persist,
        transport=answering(data, calls),
    )
    assert await model.rewrite({}) == {"describes_present": False, "changes": []}
    assert stored[-1] == (300_000 + 375, True)
    with pytest.raises(DreamRefused, match="cost_cap"):
        await model.rewrite({})
    assert len(calls) == 1


async def ignore_sleep(seconds):
    """Skip retry back-off in tests."""


INVALID_KEY = {
    "error": {
        "code": 400,
        "message": "API key not valid. PRIVATE ERROR",
        "status": "INVALID_ARGUMENT",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "API_KEY_INVALID",
                "domain": "googleapis.com",
            }
        ],
    }
}
TOO_LONG = {
    "error": {
        "code": 400,
        "message": "The input token count exceeds the maximum. PRIVATE ERROR",
        "status": "INVALID_ARGUMENT",
    }
}


@pytest.mark.parametrize(
    ("body", "code"), [(INVALID_KEY, "model_config"), (TOO_LONG, "model_failed")]
)
async def test_bad_request_is_config_only_for_an_invalid_key(
    body, code, monkeypatch, caplog
):
    """Only an invalid key makes a 400 a configuration error; both cost nothing."""
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    model = GeminiDreamModel(
        DreamSettings(),
        persist=ignore,
        transport=httpx.MockTransport(lambda r: httpx.Response(400, json=body)),
    )
    with pytest.raises(DreamRefused, match=code):
        await model.rewrite({})
    assert model.usage.cost_microusd == 0
    assert "PRIVATE ERROR" not in caplog.text


@pytest.mark.parametrize(
    "error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout]
)
async def test_never_connected_is_unreachable_and_free(error, monkeypatch):
    """A model that cannot be reached at all stops the dream and costs nothing."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    monkeypatch.setattr(asyncio, "sleep", ignore_sleep)
    calls = []

    def respond(request):
        """Never connect."""
        calls.append(request)
        raise error("PRIVATE ERROR")

    model = GeminiDreamModel(
        DreamSettings(retries=2), persist=ignore, transport=httpx.MockTransport(respond)
    )
    with pytest.raises(DreamRefused, match="model_unreachable"):
        await model.rewrite({})
    assert len(calls) == 3
    assert model.usage.cost_microusd == 0


@pytest.mark.parametrize(
    "error", [httpx.ReadTimeout, httpx.WriteTimeout, httpx.RemoteProtocolError]
)
async def test_sent_request_keeps_reservation(error, monkeypatch):
    """A request that may have reached Google keeps its reservation."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    monkeypatch.setattr(asyncio, "sleep", ignore_sleep)
    stored = []

    async def persist(usage, settle=False):
        """Record each reserved or settled amount."""
        stored.append(usage.cost_microusd)

    def respond(request):
        """Fail after the request was sent."""
        raise error("PRIVATE ERROR")

    model = GeminiDreamModel(
        DreamSettings(retries=1),
        persist=persist,
        transport=httpx.MockTransport(respond),
    )
    with pytest.raises(DreamRefused, match="model_unavailable"):
        await model.rewrite({})
    assert model.usage.cost_microusd == 2 * stored[0] > 0


@pytest.mark.parametrize("delay", ["1e9s", "infs", "nans", "-5s", "soons"])
async def test_unusable_retry_delay_is_ignored(delay, monkeypatch):
    """A wait that is not a finite, non-negative number is treated as absent."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    waits = []

    async def sleep(seconds):
        """Record the wait instead of waiting."""
        waits.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    body = quota_body("GenerateRequestsPerMinutePerProjectPerModel", delay)
    model = GeminiDreamModel(
        DreamSettings(retries=1),
        persist=ignore,
        transport=httpx.MockTransport(lambda r: httpx.Response(429, json=body)),
    )
    with pytest.raises(DreamRefused, match="model_quota") as refused:
        await model.rewrite({})
    if delay == "1e9s":
        # Finite and huge: kept, so the dream stops at once.
        assert refused.value.retry_after == 1e9 and waits == []
    else:
        assert refused.value.retry_after is None and waits == [1]
