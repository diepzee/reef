"""Read what Codex did from the events it prints with ``codex exec --json``.

Tool use is read from this record, never from the assistant's own account
of it. Codex 0.180 prints one JSON object per line: ``thread.started`` with
the session's ``thread_id``; ``item.started``, ``item.updated`` and
``item.completed`` with an ``item``; and ``turn.completed`` or
``turn.failed`` at the end. An item's ``type`` says what it is:
``agent_message`` (text to the person), ``reasoning``, ``mcp_tool_call``
(``server``, ``tool``, ``arguments``, ``result``, ``error``, ``status``),
``command_execution``, ``file_change``, ``web_search``, ``todo_list`` or
``error``. Its code-mode wrapper is ``tool_call`` with ``tool="exec"``;
the nested MCP calls are separate items. Only that exact wrapper is ignored.
The recorded fixtures cover the 0.167 and 0.180 event shapes.

A call to a Reef server is a :class:`ToolCall`. Anything else the assistant
used to act or to learn, a shell command, a file edit, a web search or
another server's tool, is listed in ``other_tools``: a conversation that
used one did not rely on Reef alone.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace

#: The names Reef's server goes by in the runner's Codex settings.
REEF_SERVERS = frozenset({"reef_local", "reef_bench"})

#: Missing or expired sign-in text from MCP's RequireAuthMiddleware in
#: mcp/server/auth/middleware/bearer_auth.py, and the longer version from
#: FastMCP's server/auth/middleware.py used by Reef's HTTP endpoint.
AUTH_REQUIRED_MESSAGES = (
    "Authentication required",
    (
        "Authentication failed. The provided bearer token is invalid, expired, "
        "or no longer recognized by the server."
    ),
)

#: Items that are neither a tool nor a source of information: the
#: assistant's words, its reasoning, its own to-do list, and warnings.
_NOT_TOOLS = frozenset({"agent_message", "reasoning", "todo_list", "error"})

#: Short names for the tools Codex has besides MCP servers.
_OTHER_NAMES = {"command_execution": "shell"}


@dataclass(frozen=True)
class ToolCall:
    """One call to a Reef tool.

    :param server: the MCP server's name in the Codex settings
    :param tool: the tool's name
    :param arguments: the arguments the assistant sent
    :param ok: whether the call finished without an error
    :param turn: which message of the conversation the call answered, from 0
    :param protocol: the operating protocol a ``load_index`` call returned,
        which ends with the persona; empty for every other tool, and when
        the result could not be read
    :param output_text: returned MCP text blocks once, or structured JSON when no text exists
    :param auth_required: whether a failed call asked for a valid sign-in
    """

    server: str
    tool: str
    arguments: dict
    ok: bool
    turn: int = 0
    protocol: str = ""
    auth_required: bool = False
    output_text: str = ""


@dataclass(frozen=True)
class Session:
    """What happened in one Codex conversation.

    :param session_id: Codex's id for the conversation, to resume it
    :param tool_calls: the calls to Reef, in order
    :param other_tools: every other tool used, in order
    :param answer: the assistant's last message; for several turns, the
        last message of each turn
    :param error: why Codex stopped, when a turn failed or did not finish
    :param message_seconds: elapsed time of each message, or None when unmeasured
    """

    session_id: str
    tool_calls: list[ToolCall]
    other_tools: list[str]
    answer: str
    error: str | None = None
    message_seconds: tuple[float | None, ...] = ()


def parse_events(lines: Iterable[str]) -> Session:
    """Read one ``codex exec --json`` run.

    Lines that are not JSON are skipped. An item is read in its last state,
    so a call that started but never completed counts as failed.

    :param lines: the run's standard output, line by line
    :returns: the session
    """
    session_id = ""
    items: dict[str, dict] = {}
    finished = False
    failure: str | None = None
    last_error: str | None = None
    for line in lines:
        event = _decode(line)
        if event is None:
            continue
        kind = event.get("type")
        if kind == "thread.started":
            session_id = session_id or str(event.get("thread_id") or "")
        elif kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item") or {}
            key = str(item.get("id", len(items)))
            items[key] = {**items.get(key, {}), **item}
        elif kind == "turn.completed":
            finished = True
        elif kind == "turn.failed":
            failure = _message(event.get("error")) or "the turn failed"
        elif kind == "error":
            last_error = _message(event)
    tool_calls: list[ToolCall] = []
    other_tools: list[str] = []
    answer = ""
    for item in items.values():
        kind = item.get("type", "")
        if kind == "agent_message":
            answer = str(item.get("text") or "")
        elif kind == "mcp_tool_call":
            call = _tool_call(item)
            if call.server in REEF_SERVERS:
                tool_calls.append(call)
            else:
                other_tools.append(f"{call.server}.{call.tool}")
        elif kind == "tool_call" and item.get("tool") == "exec":
            # Code-mode transport, not an additional source of information.
            # Nested MCP, shell, web and file items are still checked above/below.
            continue
        elif kind not in _NOT_TOOLS:
            other_tools.append(_OTHER_NAMES.get(kind, kind))
    if failure is None and not finished:
        failure = last_error or "the turn did not finish"
    return Session(session_id, tool_calls, other_tools, answer, failure)


def combine(sessions: list[Session]) -> Session:
    """Join the turns of one conversation into one session.

    :param sessions: each turn's session, in order; at least one
    :returns: the calls and tools of every turn in order, each turn's answer
        separated by a blank line, and the first error
    """
    errors = [session.error for session in sessions if session.error]
    return Session(
        session_id=sessions[0].session_id,
        tool_calls=[
            replace(call, turn=turn)
            for turn, session in enumerate(sessions)
            for call in session.tool_calls
        ],
        other_tools=[tool for session in sessions for tool in session.other_tools],
        answer="\n\n".join(session.answer for session in sessions if session.answer),
        error=errors[0] if errors else None,
        message_seconds=tuple(
            session.message_seconds[0] if session.message_seconds else None
            for session in sessions
        ),
    )


def _decode(line: str) -> dict | None:
    """Decode one line, or None when it is not a JSON object.

    :param line: the line
    :returns: the event
    """
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return None
    return event if isinstance(event, dict) else None


def _message(source: object) -> str | None:
    """Take the message out of an error event or an error object.

    :param source: the event or the object
    :returns: its ``message``, if it has one
    """
    if isinstance(source, dict) and source.get("message"):
        return str(source["message"])
    return None


def _tool_call(item: dict) -> ToolCall:
    """Read an MCP call from its item.

    A call is ok when it completed with no error and the server did not mark
    its result as an error.

    :param item: the ``mcp_tool_call`` item, in its last state
    :returns: the call
    """
    result = item.get("result")
    if not isinstance(result, dict):
        result = {}
    refused = bool(result.get("isError") or result.get("is_error"))
    ok = item.get("status") == "completed" and not item.get("error") and not refused
    arguments = item.get("arguments")
    tool = str(item.get("tool", ""))
    return ToolCall(
        server=str(item.get("server", "")),
        tool=tool,
        arguments=arguments if isinstance(arguments, dict) else {},
        ok=ok,
        protocol=_protocol(result) if tool == "load_index" else "",
        auth_required=not ok and _auth_required(item, result),
        output_text=_output_text(result),
    )


def _output_text(result: dict) -> str:
    """Keep the tool text once, without duplicating structured MCP content.

    :param result: MCP result envelope
    :returns: text received, excluding non-text blocks and transport overhead
    """
    texts = [
        part["text"]
        for part in result.get("content") or []
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    if texts:
        return "".join(texts)
    structured = result.get("structured_content") or result.get("structuredContent")
    return json.dumps(structured, ensure_ascii=False) if structured is not None else ""


def _auth_required(item: dict, result: dict) -> bool:
    """Recognize Reef's sign-in refusal without keeping the error text.

    Codex may put the refusal in its transport error or in the tool result.
    Only failed calls are checked, so a successful read can quote the error.

    :param item: the failed MCP call
    :param result: its result, or an empty object for a transport error
    :returns: whether the call was refused for its sign-in
    """
    error = item.get("error")
    texts = [error if isinstance(error, str) else _message(error) or ""]
    texts += [
        part["text"]
        for part in result.get("content") or []
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    return any(message in text for text in texts for message in AUTH_REQUIRED_MESSAGES)


def _protocol(result: dict) -> str:
    """Take the operating protocol out of a ``load_index`` result.

    The result's structured content is read first. Without it, the first
    text part is read as the JSON object the tool returned. Text anywhere
    else in the result is never read, so a name in an engram line cannot
    pass for the persona.

    :param result: the call's ``result``
    :returns: the ``operating_protocol`` field, or empty text when there is
        none
    """
    structured = result.get("structured_content") or result.get("structuredContent")
    if not isinstance(structured, dict):
        texts = [
            part.get("text")
            for part in result.get("content") or []
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        structured = _decode(texts[0]) if texts else None
    protocol = (structured or {}).get("operating_protocol")
    return protocol if isinstance(protocol, str) else ""
