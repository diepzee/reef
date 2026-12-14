"""Check scattered gate bounds, real tools and resumability without model calls."""

import json
from types import SimpleNamespace

import dream_scattered as gate
import pytest
from conftest import caller_for, save_as
from fastmcp import Client


def reply(data):
    """Make the text and structured representations of one fake MCP reply."""
    return {
        "data": data,
        "content": [{"type": "text", "text": json.dumps(data)}],
        "is_error": False,
    }


async def test_loop_uses_own_queries_and_journals_without_labels(tmp_path, monkeypatch):
    """Only tool results reach the model; a repeated run reuses saved actions."""
    requests, tools = [], []
    decisions = [
        {
            "action": "recall",
            "arguments": '{"question":"my wording","space":"gezin"}',
            "answer": "",
        },
        {"action": "open", "arguments": '{"refs":["gezin/a.md"]}', "answer": ""},
        {"action": "answer", "arguments": "{}", "answer": "Complete answer"},
    ]

    async def model(instruction, request, schema):
        requests.append(request)
        return decisions[len(requests) - 1]

    async def tool(client, name, arguments, directory, **kwargs):
        tools.append((name, arguments))
        if name == "load_index":
            return reply({"operating_protocol": "REAL PROTOCOL"})
        return reply(
            [
                {
                    "ref": "gezin/a.md",
                    **(
                        {"body": "Whole"}
                        if name == "open"
                        else {
                            "kind": "engram",
                            "passage": "Part",
                            "passage_is_partial": True,
                        }
                    ),
                }
            ]
        )

    monkeypatch.setattr(gate, "tool_call", tool)
    scenario = {
        "question": "Q?",
        "today": "2026-12-14",
        "must_include": ["SECRET LABEL"],
        "right_engrams": ["SECRET REF"],
    }
    calls = gate.Calls(call=model)
    got = await gate.loop(
        scenario,
        None,
        [{"name": "recall", "description": "REAL DESCRIPTION"}],
        tmp_path,
        calls,
    )
    assert got["recalls"] == got["opens"] == 1
    assert got["seen_refs"] == got["full_refs"] == ["gezin/a.md"]
    assert "SECRET" not in json.dumps(requests)
    assert tools[1][1] == {"question": "my wording", "space": "gezin"}
    assert "REAL PROTOCOL" in json.dumps(requests)
    assert (
        await gate.loop(
            scenario,
            None,
            [{"name": "recall", "description": "REAL DESCRIPTION"}],
            tmp_path,
            calls,
        )
        == got
    )
    assert len(requests) == 3


async def test_budget_withholds_whole_result_and_forces_answer(tmp_path, monkeypatch):
    """Oversized text and its refs never reach the next model round."""
    requests = []

    async def model(instruction, request, schema):
        requests.append(request)
        if len(requests) == 1:
            return {
                "action": "open",
                "arguments": '{"refs":["personal/huge.md"]}',
                "answer": "",
            }
        assert schema["properties"]["action"]["enum"] == ["answer"]
        return {"action": "answer", "arguments": "{}", "answer": "Not established"}

    async def tool(client, name, arguments, directory, **kwargs):
        return (
            reply({})
            if name == "load_index"
            else reply(
                [{"ref": "personal/huge.md", "body": "HIDDEN" * gate.TOOL_CHARS}]
            )
        )

    monkeypatch.setattr(gate, "tool_call", tool)
    got = await gate.loop(
        {"question": "Q", "today": "2026-12-14"},
        None,
        [],
        tmp_path,
        gate.Calls(call=model),
    )
    assert got["budget_exhausted"] and got["seen_refs"] == []
    assert got["tool_chars"] <= gate.TOOL_CHARS
    assert "HIDDEN" not in json.dumps(requests)


async def test_loop_enforces_call_count_even_when_model_keeps_requesting(
    tmp_path, monkeypatch
):
    """Spent-tool requests cannot bypass the eight-turn final-answer bound."""
    called = []

    async def model(instruction, request, schema):
        if request["answer_now"]:
            return {"action": "answer", "arguments": "{}", "answer": "Unknown"}
        return {"action": "recall", "arguments": '{"question":"Q"}', "answer": ""}

    async def tool(client, name, arguments, directory, **kwargs):
        called.append(name)
        return reply([])

    monkeypatch.setattr(gate, "tool_call", tool)
    result = await gate.loop(
        {"question": "Q", "today": "2026-12-14"},
        None,
        [],
        tmp_path,
        gate.Calls(call=model),
    )
    assert called.count("recall") == 4
    assert result["model_calls"] == 9


def test_author_mapping_preserves_source_and_never_grants_private_access():
    """Arbitrary source author labels are metadata, not private-space membership."""
    source = [
        {"space": "personal", "engrams": [{"author": "Mila"}]},
        {"space": "gezin", "engrams": [{"author": "Tomas"}, {"author": "owner"}]},
    ]
    result = gate.author_copy(source)
    assert result[0]["engrams"][0]["author"] == "owner"
    assert [r["author"] for r in result[1]["engrams"]] == ["member", "owner"]
    assert source[0]["engrams"][0]["author"] == "Mila"


async def test_live_tools_preserve_payload_and_space_security(household, tmp_path):
    """The real MCP surface is used; an unknown-space ref stays not found."""
    caller = caller_for(household["wouter"])
    await save_as(caller, "personal", "a.md", "Fictional marker")
    token = gate.SESSION.set("fake-test-session")
    try:
        async with (
            gate.product(caller.principal) as (mcp, failures),
            Client(mcp) as client,
        ):
            definitions = {t.name: t for t in await client.list_tools()}
            assert "passage_is_partial" in definitions["recall"].description
            result = await gate.tool_call(
                client,
                "open",
                {"refs": ["personal/a.md", "unknown/a.md"]},
                tmp_path,
            )
        assert not failures
    finally:
        gate.SESSION.reset(token)
    assert gate.seen_refs(result, full=True) == {"personal/a.md"}
    assert result["data"][1]["error"] == "not_found"
    assert (tmp_path / "input.json").exists()
    assert (tmp_path / "result.json").exists()


async def test_tool_journal_reuses_reply_and_refuses_ambiguous_retry(tmp_path):
    """A completed tool read is never executed again during resume."""

    class Fake:
        count = 0

        async def call_tool(self, *args, **kwargs):
            self.count += 1
            return SimpleNamespace(
                structured_content={"result": []}, content=[], is_error=False
            )

    client = Fake()
    await gate.tool_call(client, "recall", {"question": "q"}, tmp_path)
    await gate.tool_call(client, "recall", {"question": "q"}, tmp_path)
    assert client.count == 1
    (tmp_path / "result.json").unlink()
    gate.write(tmp_path / "pending.json", {"attempt": 1})
    with pytest.raises(gate.headroom.MeasurementStopped, match="Interrupted"):
        await gate.tool_call(client, "recall", {"question": "q"}, tmp_path)


async def test_failed_embedding_reply_is_never_reused(tmp_path, monkeypatch):
    """A service failure is preserved but requires a fresh read on explicit retry."""
    failures = []
    monkeypatch.setattr(gate, "EMBED_FAILURES", failures)

    class Fake:
        count = 0

        async def call_tool(self, *args, **kwargs):
            self.count += 1
            if self.count == 1:
                failures.append(True)
            return SimpleNamespace(
                structured_content={"result": []}, content=[], is_error=bool(failures)
            )

    client = Fake()
    with pytest.raises(gate.headroom.MeasurementStopped, match="embedding failed"):
        await gate.tool_call(client, "recall", {"question": "q"}, tmp_path)
    assert not (tmp_path / "result.json").exists()
    assert gate.read(tmp_path / "failed-attempt-1.json")["is_error"]
    failures.clear()
    with pytest.raises(gate.headroom.MeasurementStopped, match="Interrupted"):
        await gate.tool_call(client, "recall", {"question": "q"}, tmp_path)
    result = await gate.tool_call(
        client, "recall", {"question": "q"}, tmp_path, retry=True
    )
    assert not result["is_error"] and client.count == 2
    assert not (tmp_path / "pending.json").exists()
    assert await gate.tool_call(client, "recall", {"question": "q"}, tmp_path) == result
    assert client.count == 2


def test_protocol_and_calibration_are_fixed_and_bilingual():
    """The literal loop prompt is documented before calls, with six list checks."""
    assert (
        gate.LOOP_INSTRUCTION
        in (gate.ROOT / "eval/dream/headroom/PROTOCOL.md").read_text()
    )
    challenges = gate.challenges()
    assert len(challenges) == 6
    assert sum(s["question"].startswith("Wie") for s, _ in challenges) == 3
    for s, answers in challenges:
        assert len(s["must_include"]) == 4
        assert set(answers) == {"complete", "missing", "distractor", "outdated"}
    assert [gate.bucket(n) for n in (3, 7, 10, 11)] == [
        "3–4",
        "5–7",
        "8–10",
        "outside 3–10",
    ]
