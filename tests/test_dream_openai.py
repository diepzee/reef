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
    assert set(captured["kwargs"]["env"]) <= {"PATH", "HOME", "CODEX_HOME", "TMPDIR"}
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
                captured["input"] = captured.get("input", "") + payload.decode()
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    '{"repairs": [], "changes": [], "facts": []}'
                )
                self.returncode = 0

        return Process()

    monkeypatch.setattr(dream_openai.asyncio, "create_subprocess_exec", spawn)
    request = judge_request()
    request["changes"][0]["after"]["today"] = date(2027, 3, 15)
    result = await dream_openai.judge(request)
    assert result["binding"] == "bound"
    assert '"today": "2027-03-15"' in captured["input"]


def judge_request() -> dict:
    """Build a small scorer request with two changed notes and one pending fact.

    :returns: a judge request shaped like the scorer's
    """

    def note(path: str, body: str) -> dict:
        """Make one exported engram.

        :param path: path in the space
        :param body: its text
        :returns: the export entry
        """
        return {"path": path, "body": body}

    after = {
        "spaces": [
            {
                "alias": "personal",
                "engrams": [
                    note("a.md", "A (planned). See [[log.md]]."),
                    note("b.md", "B (planned)."),
                    note("log.md", "Log."),
                    note("big.md", "x" * 900_000),
                ],
            }
        ]
    }
    return {
        "binding": "bound",
        "job": "time",
        "dream_provider": "google",
        "instructions": "Judge.",
        "changes": [
            {
                "id": "c-a",
                "ref": "personal/a.md",
                "before": {},
                "after": {"body": "A (planned). See [[log.md]]."},
            },
            {
                "id": "c-b",
                "ref": "personal/b.md",
                "before": {},
                "after": {"body": "B (planned)."},
            },
        ],
        "defects": [
            {"id": "d-a", "ref": "personal/a.md"},
            {"id": "d-x", "ref": "personal/x.md"},
        ],
        "protected": [{"id": "p-b", "ref": "personal/b.md"}],
        "facts": {"f1": {"statement": "B is planned."}, "f2": {"statement": "Big."}},
        "fact_inputs": [
            {"id": "f1", "preserved": None, "witness_refs": ["personal/b.md"]},
            {"id": "f2", "preserved": True, "witness_refs": ["personal/big.md"]},
        ],
        "questions": [],
        "before": after,
        "after": after,
    }


async def test_judge_splits_per_changed_note(monkeypatch):
    """Each changed note is judged alone, under the limit, with only what it needs."""
    calls = []

    async def call(instruction, request, schema):
        """Return verdicts, including one about an item of another part."""
        calls.append(request)
        return {
            "repairs": [{"id": "d-a", "fixed": True, "reason": "r"}],
            "changes": [
                {"id": c, "correct": True, "answer_agrees": True, "reason": "r"}
                for c in ("c-a", "c-b")
            ],
            "facts": [
                {"id": "f1", "preserved": True, "reason": "r", "ref": "", "quote": ""}
            ],
        }

    monkeypatch.setattr(dream_openai, "_call", call)
    request = judge_request()
    assert len(dream_openai._prompt("", request)) > dream_openai.PROMPT_LIMIT
    result = await dream_openai.judge(request)
    assert [[c["id"] for c in p["changes"]] for p in calls] == [["c-a"], ["c-b"]]
    assert [d["id"] for d in calls[0]["defects"]] == ["d-a"]
    assert list(calls[0]["context_after"]) == ["personal/log.md"]
    assert list(calls[1]["facts_to_judge"]) == ["f1"]
    assert [p["id"] for p in calls[1]["protected"]] == ["p-b"]
    assert all("big.md" not in str(c) for c in calls)
    assert [r["id"] for r in result["repairs"]] == ["d-a"]
    assert [r["id"] for r in result["changes"]] == ["c-a", "c-b"]
    assert [r["id"] for r in result["facts"]] == ["f1"]
    assert result["provider"] == "openai" and result["binding"] == "bound"


async def test_answer_judging_is_split_when_large(monkeypatch):
    """Answers are judged in chunks that each fit the limit, keeping every row."""
    chunks = []

    async def call(instruction, request, schema):
        """Mark every answer in this chunk correct."""
        chunks.append(request)
        return {
            "answers": [
                {"id": a["id"], "before": False, "after": True}
                for a in request["answers"]
            ]
        }

    monkeypatch.setattr(dream_openai, "_call", call)
    monkeypatch.setattr(dream_openai, "PROMPT_LIMIT", 2_000)
    phase = {"answer": "x" * 300, "recall": []}
    request = {
        "binding": "bound",
        "answers": [
            {"id": f"q{i}", "before": dict(phase), "after": dict(phase)}
            for i in range(6)
        ],
        "questions": [{"id": f"q{i}", "text": "Q"} for i in range(6)],
        "facts": {},
    }
    result = await dream_openai.judge_answers(request)
    assert len(chunks) > 1
    assert [len(c["answers"]) for c in chunks] == [len(c["questions"]) for c in chunks]
    assert all(row["after"]["correct"] for row in result["answers"])


async def test_tied_notes_are_judged_together(monkeypatch):
    """A defect whose note and partner both changed is judged once, with both."""
    calls = []

    async def call(instruction, request, schema):
        """Record each part and judge everything in it."""
        calls.append(request)
        return {
            "repairs": [
                {"id": d["id"], "fixed": True, "reason": "r"}
                for d in request["defects"]
            ],
            "changes": [
                {"id": c["id"], "correct": True, "answer_agrees": True, "reason": "r"}
                for c in request["changes"]
            ],
            "facts": [],
        }

    monkeypatch.setattr(dream_openai, "_call", call)
    request = judge_request()
    request["defects"] = [
        {"id": "dup", "ref": "personal/a.md", "partner": "personal/b.md"}
    ]
    request["fact_inputs"] = [
        {"id": "f9", "preserved": None, "witness_refs": ["personal/log.md"]}
    ]
    request["facts"] = {"f9": {"statement": "Log."}}
    result = await dream_openai.judge(request)
    assert [[c["id"] for c in p["changes"]] for p in calls] == [["c-a", "c-b"], []]
    assert [r["id"] for r in result["repairs"]] == ["dup"]
    # A pending fact no changed note witnesses is judged with its witness.
    assert list(calls[1]["context_after"]) == ["personal/log.md"]
