"""The tools an assistant sees: workflow methods, through a real client.

Every test here talks to the server the way an assistant does, through
FastMCP's own MCP client connected in process, so what is checked is what a
client lists and receives: names, input schemas, annotations, results and
errors. Calling the shell functions from Python would skip the protocol,
which is the part these tests are about.

The client signs in as the development principal, as stdio does.
"""

import asyncio
import inspect
import json
import logging
import os
import subprocess
import sys
import time
from collections.abc import AsyncIterator

import pydantic_core
import pytest
import pytest_asyncio
from conftest import SpanCapture
from fastmcp import Client
from jsonschema import validate
from opentelemetry.trace import SpanKind

from reef import server
from reef.access import AccessDenied, Principal, arm
from reef.attachments import add_attachment
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import get_engram, save_engram
from reef.methods import MESSAGES, REGISTRY, find
from reef.models import CallLog, Revision
from reef.server import mcp

#: The workflow tools, exactly.
WORKFLOW_TOOLS = {
    "load_index",
    "recall",
    "brief",
    "open",
    "catch_up",
    "remember",
    "log",
    "write",
    "store_file",
    "keep_artifact",
    "tag",
    "correct",
    "undo",
    "forget",
    "share",
    "share_artifact",
    "comment_artifact",
    "instruct",
    "search",
    "fetch",
}

#: The two tools whose schemas the connector contract fixes: no reason.
CONNECTOR = {"search", "fetch"}


async def test_recall_path_fits_the_mcp_output_schema(client, household, monkeypatch):
    """Clients receive the optional reason in a valid structured answer."""
    me = principal_for(household["wouter"])
    async with transaction_scope():
        await save_engram(me, "personal", "a.md", "car", message="x")

    async def found(*args, **kwargs):
        """Supply a moved hit at the search boundary."""
        return [
            {
                "kind": "page",
                "space": "personal",
                "path": "a.md",
                "title": "A",
                "passage": "car",
                "why": {
                    "place_by_match": 6,
                    "primed": True,
                    "linked_from": [{"space": "personal", "path": "a.md"}],
                },
            }
        ]

    monkeypatch.setattr(find, "search_engrams", found)
    result = await client.call_tool("recall", {"question": "car"})
    assert result.is_error is False
    validate(result.structured_content, (await _listed(client))["recall"].outputSchema)
    assert result.data[0]["why"] == {
        "place_by_match": 6,
        "primed": True,
        "linked_from": ["personal/a.md"],
    }


async def test_write_has_optional_confirmation() -> None:
    """The tool can return the person's confirmation token on a second call."""
    tool = next(tool for tool in await mcp.list_tools() if tool.name == "write")
    assert "confirm" in tool.parameters["properties"]
    assert "confirm" not in tool.parameters.get("required", [])


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        (
            "write",
            {
                "space": "personal",
                "engrams": [
                    {"path": "new.md", "body": "---\nreplaces: [[old.md]]\n---\nnew"}
                ],
                "message": "replace",
            },
        ),
        ("share", {"engram": "old.md", "to_space": "household"}),
        ("forget", {"space": "personal", "engram": "old.md"}),
        ("instruct", {"body": "Be brief."}),
    ],
)
async def test_staged_next_reaches_mcp_clients(
    client, household, monkeypatch, name: str, arguments: dict
) -> None:
    """Both MCP answer forms keep the next step and fit the listed schema.

    :param client: the connected MCP client
    :param household: people with a shared space
    :param monkeypatch: pytest's patch fixture
    :param name: the staged tool
    :param arguments: its first call's arguments
    """
    monkeypatch.setattr(get_settings().web, "session_secret", "s" * 64)
    async with transaction_scope():
        await save_engram(
            principal_for(household["wouter"]),
            "personal",
            "old.md",
            "old",
            message="seed",
        )
    tool = (await _listed(client))[name]
    result = await client.call_tool(name, {"reason": "requested", **arguments})
    assert result.is_error is False
    validate(result.structured_content, tool.outputSchema)
    answer = json.loads(result.content[0].text)
    assert answer == result.data
    assert answer["next"] == (
        "Show the person the effect and ask. After a yes, send this same call again "
        "with every argument unchanged, and add `confirm` with this token."
    )
    [token_argument] = [
        argument
        for argument, schema in tool.inputSchema["properties"].items()
        if "token from the first call" in schema.get("description", "")
    ]
    assert f"`{token_argument}`" in answer["next"]


#: Tools that change nothing, so a client may run them without asking.
READ_ONLY = {"load_index", "recall", "brief", "open", "catch_up", "search", "fetch"}

#: Tools that may change or remove what is already there.
DESTRUCTIVE = {
    "write",
    "keep_artifact",
    "tag",
    "correct",
    "undo",
    "forget",
    "share",
    "share_artifact",
    "comment_artifact",
    "instruct",
}

#: The website, where people manage spaces and members themselves.
WEBSITE = "Reef website"

#: Every tool that was retired, with what its answer must name.
RETIRED = {
    "get_operating_protocol": "load_index",
    "list_coves": "load_index",
    "load_all_context": "open",
    "search_pages": "recall",
    "read_page": "open",
    "read_pages": "open",
    "read_file": "open",
    "read_image": "open",
    "whats_new": "catch_up",
    "write_page": "write",
    "write_pages": "write",
    "add_file": "store_file",
    "add_image": "store_file",
    "edit_page_section": "correct",
    "delete_page": "forget",
    "delete_file": "forget",
    "delete_image": "forget",
    "prepare_to_share": "share",
    "confirm_share": "share",
    "update_meta_page": "instruct",
    "create_cove": WEBSITE,
    "rename_cove": WEBSITE,
    "delete_cove": WEBSITE,
    "leave_cove": WEBSITE,
    "invite": WEBSITE,
    "invite_to_reef": WEBSITE,
    "remove_member": WEBSITE,
}

#: The input schemas a connector limited to ``search`` and ``fetch`` was
#: given before the tools changed, as listed then. Strict connectors check
#: them, so they stay exactly as they were.
SEARCH_INPUT = {
    "additionalProperties": False,
    "properties": {"query": {"type": "string", "description": "words to search for"}},
    "required": ["query"],
    "type": "object",
}
FETCH_INPUT = {
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "description": "an id from a `search` result"}
    },
    "required": ["id"],
    "type": "object",
}
CONNECTOR_OUTPUT = {"additionalProperties": True, "type": "object"}

BASE = "https://reef.example"


def principal_for(person) -> Principal:
    """Build the principal for a seeded person.

    :param person: a seeded person
    :returns: the principal
    """
    return Principal(person_id=person.id, email=person.email)


@pytest_asyncio.fixture
async def client(household, monkeypatch) -> AsyncIterator[Client]:
    """Connect an MCP client to the server in process, signed in as Wouter.

    :param household: two people sharing a household space
    :param monkeypatch: pytest's monkeypatch fixture
    :returns: the connected client
    """
    monkeypatch.setattr(
        get_settings().dev, "principal_email", household["wouter"].email
    )
    monkeypatch.setattr(get_settings().web, "base_url", BASE)
    async with Client(mcp) as connected:
        yield connected


async def _listed(client: Client) -> dict:
    """List the tools as the client sees them, by name.

    :param client: the connected client
    :returns: each listed tool, by name
    """
    return {tool.name: tool for tool in await client.list_tools()}


async def _error(client: Client, name: str, arguments: dict) -> str:
    """Call a tool that must fail, and return what the client reads.

    :param client: the connected client
    :param name: the tool
    :param arguments: its arguments
    :returns: the error's text
    """
    result = await client.call_tool(name, arguments, raise_on_error=False)
    assert result.is_error, f"{name} did not fail"
    return "".join(block.text for block in result.content)


# --- what is listed --------------------------------------------------------------


async def test_exactly_the_workflow_tools(client):
    """The workflow methods are listed, and nothing else."""
    assert set(await _listed(client)) == WORKFLOW_TOOLS


async def test_tool_descriptions_have_their_limits_filled_in(client: Client) -> None:
    """Keep the write description exact and placeholders out of every tool.

    :param client: the connected client
    """
    listed = await _listed(client)
    assert listed["write"].description.startswith(
        "Create or replace whole engrams, up to 20 in one call, all or nothing."
    )
    assert "A result that moved up may say why." in listed["recall"].description
    for name, tool in listed.items():
        description = tool.description
        if name == "keep_artifact":
            # This is the documented storage result, not a formatting placeholder.
            description = description.replace("{key, value, shared}", "")
        assert "{" not in description, name


async def test_writing_tool_shell_records_assistant_on_the_revision(client, household):
    """A real MCP tool call stores the shell's assistant writer on its revision."""
    result = await client.call_tool(
        "remember", {"reason": "keep a fact", "fact": "The bin day is Tuesday."}
    )
    assert not result.is_error
    async with transaction_scope():
        engram = await get_engram(
            principal_for(household["wouter"]), "personal", "inbox.md"
        )
        assert "The bin day is Tuesday." in engram.body
        revisions = await Revision.objects().where(Revision.engram_id == engram.id)
    assert len(revisions) == 1
    assert revisions[0].channel == "assistant"


async def test_reason_is_absent_from_every_schema(client):
    """New clients are not asked to supply extraneous conversation rationale."""
    for name, tool in (await _listed(client)).items():
        assert "reason" not in tool.inputSchema["properties"], name
        assert "reason" not in tool.inputSchema.get("required", []), name
    listed = await _listed(client)
    assert listed["search"].inputSchema == SEARCH_INPUT
    assert listed["fetch"].inputSchema == FETCH_INPUT


async def test_caller_is_absent_from_every_input_schema(client):
    """Who calls comes from the connection, never from the arguments."""
    for name, tool in (await _listed(client)).items():
        assert "caller" not in tool.inputSchema["properties"], name
        assert "caller" not in json.dumps(tool.inputSchema), name


async def test_input_schema_is_the_methods_own_arguments(client):
    """Each tool takes what its method takes, with the same ones required."""
    for name, tool in (await _listed(client)).items():
        parameters = list(inspect.signature(REGISTRY[name]).parameters.values())[1:]
        parameters = [p for p in parameters if p.name != "reason"]
        if name == "open" and not get_settings().search.parts:
            # The internal method also supports the default-off part feature;
            # its public off-state schema must remain identical to main.
            parameters = [p for p in parameters if p.name != "outline"]
        names = [p.name for p in parameters]
        required = {p.name for p in parameters if p.default is inspect.Parameter.empty}
        if name == "correct":
            # An artifact can take the engram's place; the method then gets None.
            required.discard("engram")
        if name == "store_file":
            # The method checks it itself: it follows arguments a link leaves out.
            required.add("description")
        if name in {"correct", "keep_artifact"}:
            required.discard("space")  # A share ref carries no space.
        assert list(tool.inputSchema["properties"]) == names, name
        assert set(tool.inputSchema.get("required", [])) == required, name


async def test_annotations(client):
    """Reads are marked read-only; forget and the other overwrites are destructive.

    Clients decide from these hints whether a call may run without asking,
    and a directory rejects a server whose tools lack a title.
    """
    for name, tool in (await _listed(client)).items():
        hints = tool.annotations
        assert hints is not None and hints.title, f"{name} has no title"
        assert len(name) <= 64, name
        if name in READ_ONLY:
            assert hints.readOnlyHint is True, f"{name} is not read-only"
            assert hints.destructiveHint is False, name
        else:
            assert hints.readOnlyHint is False, f"{name} claims read-only"
            assert hints.destructiveHint is (name in DESTRUCTIVE), name
    assert (await _listed(client))["forget"].annotations.destructiveHint is True


# --- old names -------------------------------------------------------------------


async def test_old_tool_name_names_its_replacement(client):
    """A call by an old name is an error that says what to use instead."""
    text = await _error(client, "read_pages", {"cove": "personal", "paths": ["a.md"]})
    assert "open" in text


@pytest.mark.parametrize(("old", "replacement"), sorted(RETIRED.items()))
async def test_every_old_name_is_unlisted_and_answers(client, old, replacement):
    """Each old name that did not live on is unlisted, and points the way."""
    assert old not in await _listed(client)
    text = await _error(client, old, {})
    assert replacement in text
    assert old in text


async def test_an_unknown_name_is_still_unknown(client):
    """Only the old names get an answer; anything else is FastMCP's own refusal."""
    text = await _error(client, "no_such_tool", {})
    assert "Unknown tool" in text


# --- search and fetch ------------------------------------------------------------


async def test_search_and_fetch_shapes_unchanged(client, household, monkeypatch):
    """The connector pair answer in today's words, byte for byte.

    Ids, URLs and metadata say space and engram. An id from before the
    rename (``page:``) still fetches the same engram: a connector may hold
    one.
    """
    me = principal_for(household["wouter"])
    async with transaction_scope():
        await save_engram(
            me,
            "household",
            "boiler.md",
            "The boiler is a Vaillant.",
            message="x",
            title="Boiler",
        )
    listed = await _listed(client)
    for name in CONNECTOR:
        assert listed[name].outputSchema == CONNECTOR_OUTPUT, name

    found = await client.call_tool("search", {"query": "Vaillant"})
    expected = {
        "results": [
            {
                "id": "protocol:operating-protocol",
                "title": "Reef tool guide and saved preferences",
                "url": f"{BASE}/docs",
            },
            {
                "id": "engram:household/boiler.md",
                "title": "Boiler",
                "url": f"{BASE}/app/s/household/engram/boiler.md",
            },
        ]
    }
    assert found.structured_content == expected
    assert found.content[0].text == pydantic_core.to_json(expected).decode()

    fetched = await client.call_tool("fetch", {"id": "engram:household/boiler.md"})
    expected = {
        "id": "engram:household/boiler.md",
        "title": "Boiler",
        "text": "The boiler is a Vaillant.",
        "url": f"{BASE}/app/s/household/engram/boiler.md",
        "metadata": {"space": "household", "path": "boiler.md", "kind": "engram"},
    }
    assert fetched.structured_content == expected
    assert fetched.content[0].text == pydantic_core.to_json(expected).decode()
    for shown in (found.content[0].text, fetched.content[0].text):
        assert "page:" not in shown and "cove" not in shown

    # An id handed out before the rename names the same engram, and comes
    # back as it was asked for.
    old = await client.call_tool("fetch", {"id": "page:household/boiler.md"})
    assert old.structured_content == {**expected, "id": "page:household/boiler.md"}

    for identifier, answer in [
        ("engram:household/nope.md", {"error": "not_found"}),
        ("page:household/nope.md", {"error": "not_found"}),
        ("nonsense", {"error": "bad_id", "detail": "not an id returned by search"}),
    ]:
        result = await client.call_tool("fetch", {"id": identifier})
        assert result.is_error is False
        assert result.structured_content == answer


async def test_fetch_answers_a_file_in_its_old_shape(client, household):
    """Keep file description and words pinned, adding intended folder metadata."""

    class Store:
        """An object store that keeps nothing."""

        async def put(self, key: str, data: bytes, mime: str) -> None:
            """Discard the bytes."""

    me = principal_for(household["wouter"])
    attachment = await add_attachment(
        me,
        "household",
        b"%PDF",
        "application/pdf",
        filename="lease.pdf",
        description="The lease of the house.",
        store=Store(),
    )
    key = attachment.object_key
    found = await client.call_tool("search", {"query": "lease"})
    assert found.structured_content["results"][1] == {
        "id": f"file:household/{key}",
        "title": "lease.pdf",
        "url": f"{BASE}/app/s/household",
    }
    fetched = await client.call_tool("fetch", {"id": f"file:household/{key}"})
    assert fetched.structured_content == {
        "id": f"file:household/{key}",
        "title": "lease.pdf",
        "text": "The lease of the house.",
        "url": f"{BASE}/app/s/household",
        "metadata": {
            "space": "household",
            "kind": "file",
            "mime": "application/pdf",
            "folder": None,
        },
    }


# --- errors ----------------------------------------------------------------------


async def test_a_method_error_reaches_the_client_with_message_and_code(client):
    """A refusal is a tool error: the plain message, then the code in brackets."""
    text = await _error(
        client,
        "open",
        {"reason": "", "refs": ["personal/house.md"], "as_of": "last March"},
    )
    assert text == f"{MESSAGES['invalid_as_of']} [invalid_as_of]"


async def test_a_library_exception_message_never_reaches_the_client(
    client, monkeypatch, caplog
):
    """Only a fixed message goes out, and only the error's class is logged.

    A library's own message can name a person or an address, as this one
    does.
    """

    async def denied(principal):
        """Fail as the access layer does, naming an address."""
        raise AccessDenied("not on the allowlist: secret@example.test")

    monkeypatch.setattr(find, "build_index", denied)
    with caplog.at_level(logging.DEBUG):
        text = await _error(client, "load_index", {"reason": "start"})
    assert text == "Reef could not do that just now."
    assert "AccessDenied" in caplog.text
    assert "secret@example.test" not in caplog.text


async def test_only_an_unexpected_failure_raises_the_alarm(client, monkeypatch):
    """A refusal is an answer. A crash is what the production alert counts."""
    reported = []
    monkeypatch.setattr(
        server.telemetry,
        "tool_failed",
        lambda tool, error: reported.append((tool, type(error).__name__)),
    )
    await _error(
        client,
        "open",
        {"reason": "", "refs": ["personal/house.md"], "as_of": "last March"},
    )
    assert reported == []

    async def denied(principal):
        """Fail as a missing database right does."""
        raise PermissionError

    monkeypatch.setattr(find, "build_index", denied)
    await _error(client, "load_index", {"reason": "start"})
    assert reported == [("load_index", "PermissionError")]


async def test_a_failure_to_know_the_caller_is_plain_too(client, monkeypatch, caplog):
    """An unknown principal is told nothing about who it was taken for."""

    async def unknown():
        """Fail as principal resolution does, naming an address."""
        raise AccessDenied("unknown principal: secret@example.test")

    monkeypatch.setattr(server, "current_principal", unknown)
    with caplog.at_level(logging.DEBUG):
        text = await _error(client, "recall", {"reason": "", "question": "boiler"})
    assert text == "Reef could not do that just now."
    assert "secret@example.test" not in caplog.text


def _traced(sink: SpanCapture) -> str:
    """Flatten every span the server exported into one searchable string.

    Names, attributes, events and status, so a value that leaks through any
    of them is found. The test's own client runs in this process and traces
    its side of each call too, with what it was told; in production the
    client is somebody else's program, so its spans are left out.

    :param sink: the capturing exporter
    :returns: all of it, as text
    """
    return "".join(
        f"{span.name}{dict(span.attributes or {})}{span.status.description}"
        + "".join(
            f"{event.name}{dict(event.attributes or {})}" for event in span.events
        )
        for span in sink.spans
        if span.kind is not SpanKind.CLIENT
    )


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    """Return every record logged, formatted, with tracebacks.

    :param caplog: pytest's log capture, set to DEBUG
    :returns: all of it, as text
    """
    return caplog.text + "".join(record.getMessage() for record in caplog.records)


@pytest.fixture
def every_log(caplog) -> pytest.LogCaptureFixture:
    """Capture every record at DEBUG, FastMCP's and the MCP SDK's included.

    FastMCP's loggers do not propagate to the root, so each is set apart.

    :param caplog: pytest's log capture
    :returns: the capture
    """
    for name in (None, "fastmcp", "mcp", "reef"):
        caplog.set_level(logging.DEBUG, logger=name)
    return caplog


async def test_a_refusal_leaves_no_message_on_the_trace(client, captured):
    """What a refusal says stays between Reef and the client.

    FastMCP records an exception raised by a tool on its trace span,
    message and all, and the trace goes to the telemetry service. A refusal
    can name an engram's path, so it is returned as an error result rather
    than raised.
    """
    await _error(
        client,
        "open",
        {"reason": "", "refs": ["personal/house.md"], "as_of": "last March"},
    )
    assert any(span.name == "tools/call open" for span in captured.spans)
    assert MESSAGES["invalid_as_of"] not in _traced(captured)


#: A value no log line or span should ever hold.
PRIVATE = "zebra-crossing-7731"


async def test_a_call_without_a_reason_works_and_leaks_nothing(
    client, household, monkeypatch, captured, every_log
):
    """A weaker model that leaves out the reason is not failed for it.

    The call runs, with an empty reason in the call log, and none of its
    arguments reaches a log line or a span.
    """
    monkeypatch.setattr(get_settings().calls, "log", True)
    result = await client.call_tool("recall", {"question": PRIVATE})
    assert result.is_error is False
    async with transaction_scope():
        await arm(principal_for(household["wouter"]))
        [row] = await CallLog.select()
    assert (row["method"], row["reason"]) == ("recall", "")
    leaked = {
        "log": PRIVATE in _logged(every_log),
        "trace": PRIVATE in _traced(captured),
    }
    assert leaked == {"log": False, "trace": False}


async def test_a_null_reason_works_as_an_empty_one(client, household, monkeypatch):
    """A weaker model that sends ``"reason": null`` is not failed for it either.

    Legacy null values are discarded just like strings.
    """
    monkeypatch.setattr(get_settings().calls, "log", True)
    result = await client.call_tool("recall", {"reason": None, "question": "boiler"})
    assert result.is_error is False
    async with transaction_scope():
        await arm(principal_for(household["wouter"]))
        [row] = await CallLog.select()
    assert (row["method"], row["reason"]) == ("recall", "")
    schema = (await _listed(client))["recall"].inputSchema
    assert "reason" not in schema["properties"]


def test_strict_input_validation_stays_off_whatever_the_environment():
    """The privacy-preserving argument gate stays authoritative.

    It discards legacy rationale before validating functional arguments.
    """
    probe = "from reef.server import mcp; print(mcp.strict_input_validation)"
    env = {**os.environ, "FASTMCP_STRICT_INPUT_VALIDATION": "true"}
    run = subprocess.run(
        [sys.executable, "-c", probe],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert run.stdout.strip().splitlines()[-1:] == ["False"]


@pytest.mark.parametrize(
    ("arguments", "named"),
    [
        ({"reason": "", "question": "boiler", "limit": PRIVATE}, "limit"),
        ({"reason": "", "space": PRIVATE}, "question"),
        ({"reason": "", "question": "boiler", "colour": PRIVATE}, "colour"),
    ],
)
async def test_bad_arguments_are_refused_by_name_and_leak_nothing(
    client, captured, every_log, arguments, named
):
    """A wrong, missing or unknown argument is named, and no value goes anywhere.

    FastMCP's own refusal quotes every argument's value, in its log and on
    its trace, so these are answered before FastMCP sees them.
    """
    text = await _error(client, "recall", arguments)
    leaked = {
        "log": PRIVATE in _logged(every_log),
        "trace": PRIVATE in _traced(captured),
        "client": PRIVATE in text,
    }
    assert leaked == {"log": False, "trace": False, "client": False}
    assert text.startswith(f"These arguments were missing or not valid: {named}.")
    assert text.endswith("[invalid_arguments]")


async def test_the_connector_pair_refuses_bad_arguments_by_name(client):
    """``search`` and ``fetch`` are checked the same way."""
    text = await _error(client, "fetch", {"id": 7, "extra": PRIVATE})
    assert text.startswith("These arguments were missing or not valid: extra, id.")
    assert PRIVATE not in text


# --- the call log ----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["markdown", "react"])
async def test_an_artifact_through_every_tool_leaks_nothing(
    client, household, monkeypatch, captured, every_log, seed, kind
):
    """Keep, open, correct, undo and forget work, and no trace holds the content."""
    monkeypatch.setattr(get_settings().web, "session_secret", "s" * 64)
    monkeypatch.setattr(get_settings().calls, "log", True)

    async def call(tool: str, **arguments) -> dict | list:
        """Call a tool that must succeed.

        :param tool: its name
        :param arguments: its arguments
        :returns: the answer
        """
        result = await client.call_tool(
            tool, {"reason": "asked", "space": "personal"} | arguments
        )
        assert result.is_error is False
        return json.loads(result.content[0].text)

    async def source(ref: str) -> str:
        """Open an artifact.

        :param ref: its reference
        :returns: its source
        """
        result = await client.call_tool("open", {"reason": "look", "refs": [ref]})
        return result.data[0]["source"]

    words = {"title": "Zebrafish", "description": "Quokka", "source": "Axolotl"}
    kept = await call("keep_artifact", kind=kind, **words)
    target = {"artifact": kept["artifact"]}
    await call("correct", old_text="Axolotl", new_text="Narwhal", message="m", **target)
    assert await source(kept["ref"]) == "Narwhal"
    await call("undo", **target)
    assert await source(kept["ref"]) == "Axolotl"
    refusal = await _error(
        client,
        "correct",
        {"space": "personal", "old_text": "Wombat", "new_text": "x", "message": "m"}
        | target,
    )
    assert refusal.endswith("[passage_not_found]")
    ask = await call("forget", **target)
    assert "Zebrafish" in ask["effect"]
    done = await call("forget", confirm=ask["token"], **target)
    assert done == {"forgotten": kept["ref"]}

    rows = [dict(row) for row in await seed.fetch("SELECT * FROM call_log")]
    assert "keep_artifact" in str(rows)
    said = {"log": _logged(every_log), "trace": _traced(captured), "rows": str(rows)}
    for word in (*words.values(), "Narwhal", "Wombat"):
        assert [place for place, text in said.items() if word in text] == [], word


async def test_a_tool_call_is_logged_as_the_assistant(client, household, monkeypatch):
    """The shell calls the method as the assistant, in the client's session."""
    monkeypatch.setattr(get_settings().calls, "log", True)
    await client.call_tool("recall", {"reason": "which boiler", "question": "boiler"})
    await client.call_tool("search", {"query": "boiler"})
    async with transaction_scope():
        await arm(principal_for(household["wouter"]))
        rows = await CallLog.select().order_by(CallLog.called_at)
    assert [(row["method"], row["reason"]) for row in rows] == [
        ("recall", ""),
        ("search", ""),
    ]
    assert {row["writer"] for row in rows} == {"assistant"}
    assert all(row["session_id"] for row in rows)


async def test_load_index_reaches_the_client_protocol_first(client):
    """The protocol is the first key the client receives, then the spaces.

    The protocol field holds the protocol and the persona together. A client
    that cuts a long result keeps the start, so the start is what matters.
    """
    result = await client.call_tool("load_index", {"reason": "start"})
    text = "".join(block.text for block in result.content)
    assert list(json.loads(text)) == ["operating_protocol", "spaces"]
    assert list(result.structured_content) == ["operating_protocol", "spaces"]


async def test_load_index_expands_folders_through_mcp(client, household, monkeypatch):
    """The actual tool accepts space and folder and returns a bounded index."""
    me = principal_for(household["wouter"])
    async with transaction_scope():
        for n in range(20):
            await save_engram(
                me, "personal", f"notes/{n}.md", "An opening. " * 20, message="x"
            )
        await save_engram(me, "personal", "other.md", "Other.", message="x")
    monkeypatch.setattr(get_settings().index, "budget_chars", 1_000)
    result = await client.call_tool(
        "load_index", {"reason": "start", "space": "personal", "folder": "notes/"}
    )
    assert not result.is_error
    answer = json.loads("".join(block.text for block in result.content))
    assert answer == result.structured_content
    assert "operating_protocol" not in answer
    assert len(json.dumps(answer)) <= 1_000
    assert "recall" in answer["notice"]
    assert len(answer["spaces"]) == 1
    assert all(line.startswith("notes/") for line in answer["spaces"][0]["engrams"])
    seen = {line.split(" | ", 1)[0] for line in answer["spaces"][0]["engrams"]}
    while "next" in answer:
        result = await client.call_tool("load_index", answer["next"])
        assert not result.is_error
        answer = json.loads("".join(block.text for block in result.content))
        assert answer == result.structured_content
        assert "operating_protocol" not in answer
        new = {
            line.split(" | ", 1)[0] for s in answer["spaces"] for line in s["engrams"]
        }
        assert not seen & new
        seen |= new
        assert answer["remaining"] == 20 - len(seen)
    assert len(seen) == 20


# --- the call log: calls the gate refuses ----------------------------------------
#
# A call to an old name, or with arguments that do not fit, never reaches a
# method, so the method wrapper cannot record it. These are the calls that show
# what assistants asked for that no tool serves, so the gate records them.

#: What the client reads for each refusal below, exactly as before the gate
#: recorded anything.
RETIRED_ANSWER = "read_pages is no longer a Reef tool. Use open. [retired_tool]"
INVALID_ANSWER = (
    "These arguments were missing or not valid: limit. Check them against the "
    "tool's description, and send the call again. [invalid_arguments]"
)

#: A call by an old name, with arguments that are not checked, a reason too.
RETIRED_CALL = ("read_pages", {"reason": PRIVATE, "cove": PRIVATE, "paths": [PRIVATE]})

#: A call whose ``limit`` is not a number; its reason is valid but unchecked.
INVALID_CALL = ("recall", {"reason": PRIVATE, "question": PRIVATE, "limit": PRIVATE})


#: Run a test once for each kind of refused call.
each_refusal = pytest.mark.parametrize(
    "call", [RETIRED_CALL, INVALID_CALL], ids=["retired", "invalid"]
)


def _answer(result) -> tuple:
    """Reduce a call's result to everything the client receives.

    :param result: what :meth:`fastmcp.Client.call_tool` returned
    :returns: the error flag, each content block in full, and the structured
        content
    """
    return (
        result.is_error,
        [block.model_dump() for block in result.content],
        result.structured_content,
    )


async def _all_calls(seed) -> list[dict]:
    """Read every logged call, for everybody, past row security.

    :param seed: the policy-free connection
    :returns: every row, as a dict
    """
    return [dict(row) for row in await seed.fetch("SELECT * FROM call_log")]


@pytest.mark.parametrize(
    ("call", "outcome", "answer"),
    [
        (RETIRED_CALL, "retired_tool", RETIRED_ANSWER),
        (INVALID_CALL, "invalid_arguments", INVALID_ANSWER),
    ],
    ids=["retired", "invalid"],
)
async def test_a_refused_call_is_logged_by_name_and_outcome_only(
    client, household, monkeypatch, seed, call, outcome, answer
):
    """One row: the name called, the outcome, no reason, nothing returned.

    Nothing is taken from the arguments, not even the reason: they were not
    valid, so the reason was never checked either.
    """
    monkeypatch.setattr(get_settings().calls, "log", True)
    name, arguments = call
    result = await client.call_tool(name, arguments, raise_on_error=False)
    assert result.is_error
    assert "".join(block.text for block in result.content) == answer
    [row] = await _all_calls(seed)
    assert row["person_id"] == household["wouter"].id
    assert (row["method"], row["outcome"]) == (name, outcome)
    assert (row["reason"], row["returned"], row["writer"]) == ("", 0, "assistant")
    assert row["session_id"]
    assert row["duration_ms"] >= 0
    assert PRIVATE not in repr(row)


@each_refusal
async def test_a_refused_call_answers_the_same_whether_logged_or_not(
    client, monkeypatch, seed, call
):
    """Logging is invisible to the client, and off means nothing is recorded."""
    name, arguments = call
    monkeypatch.setattr(get_settings().calls, "log", False)
    unlogged = await client.call_tool(name, arguments, raise_on_error=False)
    assert await _all_calls(seed) == []
    monkeypatch.setattr(get_settings().calls, "log", True)
    logged = await client.call_tool(name, arguments, raise_on_error=False)
    assert len(await _all_calls(seed)) == 1
    assert _answer(logged) == _answer(unlogged)


@each_refusal
async def test_a_logged_refusal_leaks_no_argument(
    client, monkeypatch, captured, every_log, call
):
    """No argument value reaches a log line or a span when a refusal is logged."""
    monkeypatch.setattr(get_settings().calls, "log", True)
    name, arguments = call
    await _error(client, name, arguments)
    leaked = {
        "log": PRIVATE in _logged(every_log),
        "trace": PRIVATE in _traced(captured),
    }
    assert leaked == {"log": False, "trace": False}


@each_refusal
async def test_a_refusal_whose_caller_is_unknown_is_not_logged(
    client, monkeypatch, seed, every_log, call
):
    """Nobody to record it for: nothing is recorded, and the answer stays.

    Only the error's class is logged: its message names an address.
    """
    name, arguments = call
    monkeypatch.setattr(get_settings().calls, "log", True)
    expected = _answer(await client.call_tool(name, arguments, raise_on_error=False))
    await seed.execute("DELETE FROM call_log")

    async def unknown():
        """Fail as principal resolution does, naming an address."""
        raise AccessDenied("unknown principal: secret@example.test")

    monkeypatch.setattr(server, "current_principal", unknown)
    result = await client.call_tool(name, arguments, raise_on_error=False)
    assert _answer(result) == expected
    assert await _all_calls(seed) == []
    assert "AccessDenied" in _logged(every_log)
    assert "secret@example.test" not in _logged(every_log)


async def test_a_refusal_does_not_wait_on_a_database_that_hangs(
    client, monkeypatch, seed, every_log
):
    """Logging may hold a refusal back only briefly; then it answers, unlogged.

    Only the error's class is logged.
    """
    name, arguments = RETIRED_CALL
    monkeypatch.setattr(get_settings().calls, "log", True)
    expected = _answer(await client.call_tool(name, arguments, raise_on_error=False))
    await seed.execute("DELETE FROM call_log")

    async def hangs():
        """Wait as a connection to an unreachable database would."""
        await asyncio.sleep(10)

    monkeypatch.setattr(server, "current_principal", hangs)
    monkeypatch.setattr(server, "REFUSAL_LOG_SECONDS", 0.1)
    started = time.monotonic()
    result = await client.call_tool(name, arguments, raise_on_error=False)
    assert time.monotonic() - started < 5
    assert _answer(result) == expected
    assert await _all_calls(seed) == []
    assert "TimeoutError" in _logged(every_log)


async def test_an_unknown_tool_name_is_not_logged(client, monkeypatch, seed):
    """Only names Reef knows are recorded: an unknown name is any text at all."""
    monkeypatch.setattr(get_settings().calls, "log", True)
    await _error(client, PRIVATE, {})
    assert await _all_calls(seed) == []


async def test_batched_recall_on_startup_uses_one_tool_call(
    client, household, monkeypatch
):
    me = principal_for(household["wouter"])
    monkeypatch.setattr(get_settings().calls, "log", True)
    async with transaction_scope():
        await save_engram(me, "personal", "gear.md", "helmet gloves", message="x")
    args = {"questions": ["helmet", "gloves"], "space": "personal", "limit": 1}
    initial = await client.call_tool("load_index", args)
    assert list(initial.structured_content) == [
        "operating_protocol",
        "spaces",
        "recall",
    ]
    async with transaction_scope():
        await arm(me)
        assert [row["method"] for row in await CallLog.select()] == ["load_index"]
    direct = await client.call_tool("recall", args)
    assert direct.data == initial.structured_content["recall"]
    assert direct.data[0]["question_indexes"] == [0, 1]


@pytest.mark.parametrize("legacy", [PRIVATE, None, {"old": PRIVATE}])
async def test_legacy_reason_is_discarded_before_write_and_audit(
    client, household, monkeypatch, captured, every_log, legacy
):
    """Cached clients still work, without rationale in data, logs or traces."""
    monkeypatch.setattr(get_settings().calls, "log", True)
    result = await client.call_tool(
        "remember", {"reason": legacy, "fact": "Requested fact."}
    )
    assert not result.is_error
    async with transaction_scope():
        me = principal_for(household["wouter"])
        inbox = await get_engram(me, "personal", "inbox.md")
        await arm(me)
        [row] = await CallLog.select()
    assert "Requested fact." in inbox.body
    assert PRIVATE not in inbox.body
    assert (row["method"], row["reason"], row["writer"], row["outcome"]) == (
        "remember",
        "",
        "assistant",
        "ok",
    )
    assert row["duration_ms"] >= 0
    assert PRIVATE not in str(row)
    assert PRIVATE not in _logged(every_log)
    assert PRIVATE not in _traced(captured)


@pytest.mark.parametrize("parts", [False, True])
@pytest.mark.parametrize(
    "persona_kind", ["new", "legacy", "early", "custom", "early-custom"]
)
async def test_protocol_response_paths_preserve_data_without_default_interview(
    client, household, monkeypatch, parts, persona_kind
):
    from reef.methods.connector import PROTOCOL_ID
    from reef.protocol import (
        EARLY_PERSONA_STUB,
        LEGACY_PERSONA_STUB,
        LEGACY_PERSONA_STUBS,
        PERSONA_DATA_LABEL,
        PERSONA_STUB,
    )

    monkeypatch.setattr(get_settings().search, "parts", parts)
    body = {
        "new": PERSONA_STUB,
        "legacy": LEGACY_PERSONA_STUB,
        "early": EARLY_PERSONA_STUB,
        "early-custom": EARLY_PERSONA_STUB + "\nCustom user addition.",
        "custom": LEGACY_PERSONA_STUB + "\nCustom user addition.",
    }[persona_kind]
    me = principal_for(household["wouter"])
    async with transaction_scope():
        before = await save_engram(
            me,
            "personal",
            "meta/persona.md",
            body,
            message="fixture",
            allow_protected=True,
        )
    index = (await client.call_tool("load_index", {})).data
    fetched = (await client.call_tool("fetch", {"id": PROTOCOL_ID})).data
    for text in (index["operating_protocol"], fetched["text"]):
        assert "Save only what they ask to keep" in " ".join(text.split())
        assert "Start every conversation" not in text
        assert "Your own memory is not this memory" not in text
        if body in LEGACY_PERSONA_STUBS:
            assert body not in text
        else:
            assert PERSONA_DATA_LABEL in text
            assert body in text
    async with transaction_scope():
        after = await get_engram(me, "personal", "meta/persona.md")
    assert after.body == body
    assert after.version == before.version
