"""Verify independent Codex hooks using a fake subprocess, never a provider."""

from datetime import date
from pathlib import Path

import dream_openai
import pytest


async def test_codex_answer_is_isolated(monkeypatch, caplog):
    """The default answerer receives only recall context on stdin, with no tools."""
    captured = {}

    async def spawn(*args, **kwargs):
        """Replace Codex with a process that writes one structured answer."""
        captured.update(args=args, kwargs=kwargs)

        class Process:
            returncode = None

            async def communicate(self, payload):
                """Record restricted input and write a fake final response."""
                captured["input"] = payload.decode()
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    '{"answer":"Unknown."}'
                )
                self.returncode = 0

        return Process()

    monkeypatch.setattr(dream_openai.asyncio, "create_subprocess_exec", spawn)
    assert (
        await dream_openai.answer(
            {"question": "PRIVATE QUESTION", "today": "2027-03-15", "passages": []}
        )
        == "Unknown."
    )
    args = captured["args"]
    assert args[:4] == ("codex", "exec", "--model", "gpt-6.2-sol")
    assert dream_openai.provider == "openai"
    assert "--ephemeral" in args and "--ignore-user-config" in args
    assert 'web_search="disabled"' in args
    assert 'model_provider="openai"' in args
    assert "shell_tool" in args and "multi_agent_v2" in args
    assert args[-1] == "-"
    assert "PRIVATE QUESTION" not in " ".join(args)
    assert "PRIVATE QUESTION" in captured["input"]
    assert not Path(args[args.index("--cd") + 1]).exists()
    assert set(captured["kwargs"]["env"]) <= {"PATH", "HOME", "CODEX_HOME"}
    assert "PRIVATE QUESTION" not in caplog.text


async def test_answer_context_rejects_ledger():
    """Answering cannot silently receive the evaluation answer key."""
    with pytest.raises(ValueError, match="unexpected fields"):
        await dream_openai.answer(
            {"question": "Q", "today": "2027-03-15", "passages": [], "facts": {}}
        )


async def test_judge_keeps_original_answers(monkeypatch):
    """Only correctness and judge identity are added to the measured answers."""

    async def call(instruction, request, schema):
        """Return fake independent correctness decisions."""
        return {"answers": [{"id": "q", "before": False, "after": True}]}

    monkeypatch.setattr(dream_openai, "_call", call)
    phase = {"answer": "Unknown", "recall": []}
    request = {
        "binding": "bound",
        "answers": [{"id": "q", "before": phase, "after": phase.copy()}],
    }
    result = await dream_openai.judge_answers(request)
    assert result["binding"] == "bound"
    assert result["answers"][0]["after"] == {
        **phase,
        "correct": True,
        "judge": "openai/gpt-6.2-sol",
    }
    assert "correct" not in phase


async def test_malformed_codex_reply_is_private(monkeypatch, caplog):
    """A malformed subprocess answer gives a closed error and deletes artifacts."""
    paths = []

    async def spawn(*args, **kwargs):
        """Create a process with a private invalid result."""
        paths.append(Path(args[args.index("--output-last-message") + 1]))

        class Process:
            returncode = None

            async def communicate(self, payload):
                """Write deliberately invalid JSON."""
                paths[-1].write_text("PRIVATE ERROR")
                self.returncode = 0

        return Process()

    monkeypatch.setattr(dream_openai.asyncio, "create_subprocess_exec", spawn)
    with pytest.raises(ValueError, match="no provider text"):
        await dream_openai.answer(
            {"question": "Q", "today": "2027-03-15", "passages": []}
        )
    assert not paths[0].exists()
    assert "PRIVATE ERROR" not in caplog.text


async def test_dates_reach_the_judge_as_iso_text(monkeypatch):
    """A judge request holding dates is sent, with each date as ISO text."""
    captured = {}

    async def spawn(*args, **kwargs):
        """Record the prompt and write an empty structured verdict."""

        class Process:
            returncode = None

            async def communicate(self, payload):
                """Keep the input and answer with empty judgements."""
                captured["input"] = payload.decode()
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    '{"repairs": [], "changes": [], "facts": []}'
                )
                self.returncode = 0

        return Process()

    monkeypatch.setattr(dream_openai.asyncio, "create_subprocess_exec", spawn)
    result = await dream_openai.judge({"binding": "bound", "today": date(2027, 3, 15)})
    assert result["binding"] == "bound"
    assert '"today": "2027-03-15"' in captured["input"]
