"""Exercise the Gemini client without credentials or network access."""

import json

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
                        {"text": '{"describes_present": false, "clauses": []}'},
                    ]
                },
            }
        ],
    }


async def test_gemini_request_usage_and_privacy(monkeypatch, caplog):
    """Use schema output and low thinking, and count paid thought tokens."""
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake-developer")
    stored = []

    async def persist(usage):
        """Save numeric values, including the initial conservative reservation."""
        stored.append((usage.input_tokens, usage.output_tokens, usage.cost_microusd))

    async def respond(request):
        """Verify the provider wire format and authentication."""
        assert get_value(_SUPPRESS_INSTRUMENTATION_KEY) is True
        payload = json.loads(request.content)
        config = payload["generationConfig"]
        assert config["thinkingConfig"] == {
            "thinkingLevel": "LOW",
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
        DreamSettings(),
        persist=persist,
        transport=httpx.MockTransport(respond),
    )
    assert await model.rewrite({"note": "PRIVATE NOTE"}) == {
        "describes_present": False,
        "clauses": [],
    }
    assert stored[-1] == (100, 50, 525)
    assert stored[0][2] > 4096 * 7.5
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

    async def persist(usage):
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
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    data = reply()
    data["candidates"][0]["content"]["parts"] = [{"text": text}]

    async def persist(usage):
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

    async def persist(usage):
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
    monkeypatch.setenv("REEF_DREAM_GEMINI_API_KEY", "fake")
    stored, calls = [], []

    async def persist(usage):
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
    assert await model.rewrite({}) == {"describes_present": False, "clauses": []}
    assert len(calls) == 2 and calls[0] == calls[1]
    assert stored[-1] == stored[0] + 525
    assert "PRIVATE ERROR" not in caplog.text
