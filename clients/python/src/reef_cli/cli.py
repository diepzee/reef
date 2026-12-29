"""Command-line client for Reef's remote MCP server.

The named commands are deliberately thin adapters over MCP tool calls.  The
``call`` command is the escape hatch which preserves the exact MCP surface for
new tools and unusual argument shapes without waiting for a CLI release.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import mimetypes
import os
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any, SupportsFloat
from urllib.parse import quote, urlsplit

import httpx
from fastmcp import Client
from fastmcp.client.auth import OAuth

DEFAULT_MCP_URL = "https://reefwith.me/mcp"
DEFAULT_RESET_TIMEOUT = 300.0
READY_POLL_SECONDS = 2.0
MCP_FILE_BYTES = 25_000_000
DEFAULT_CONFIG_DIR = Path.home() / ".config" / "reef"
#: ``reef token`` refreshes a token that runs out within this many seconds.
DEFAULT_TOKEN_MARGIN = 60.0


class CLIError(Exception):
    """A user-facing command-line error."""


class JsonTokenStore:
    """Small persistent ``AsyncKeyValue`` store for FastMCP OAuth state.

    FastMCP accepts any implementation of its async key-value protocol.  A
    single JSON file keeps the CLI dependency-light and portable.  The parent
    directory and file are user-only on POSIX systems, and writes replace the
    file atomically so an interrupted login cannot leave half-written JSON.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, json.JSONDecodeError) as exc:
            raise CLIError(f"could not read OAuth state at {self.path}: {exc}") from exc
        if not isinstance(raw, dict):
            raise CLIError(f"OAuth state at {self.path} is not a JSON object")
        return raw

    def _write(self, data: dict[str, dict[str, Any]]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name == "posix":
                self.path.parent.chmod(0o700)
            temporary = self.path.with_suffix(self.path.suffix + ".tmp")
            temporary.write_text(
                json.dumps(data, separators=(",", ":")), encoding="utf-8"
            )
            if os.name == "posix":
                temporary.chmod(0o600)
            temporary.replace(self.path)
        except OSError as exc:
            raise CLIError(
                f"could not write OAuth state at {self.path}: {exc}"
            ) from exc

    @staticmethod
    def _entry_key(key: str, collection: str | None) -> str:
        return f"{collection or 'default'}\0{key}"

    async def get(
        self, key: str, *, collection: str | None = None
    ) -> dict[str, Any] | None:
        data = self._read()
        entry_key = self._entry_key(key, collection)
        entry = data.get(entry_key)
        if entry is None:
            return None
        expires_at = entry.get("expires_at")
        if expires_at is not None and float(expires_at) <= time.time():
            del data[entry_key]
            self._write(data)
            return None
        value = entry.get("value")
        return value if isinstance(value, dict) else None

    async def ttl(
        self, key: str, *, collection: str | None = None
    ) -> tuple[dict[str, Any] | None, float | None]:
        value = await self.get(key, collection=collection)
        if value is None:
            return None, None
        entry = self._read()[self._entry_key(key, collection)]
        expires_at = entry.get("expires_at")
        remaining = None if expires_at is None else max(0.0, expires_at - time.time())
        return value, remaining

    async def put(
        self,
        key: str,
        value: Mapping[str, Any],
        *,
        collection: str | None = None,
        ttl: SupportsFloat | None = None,
    ) -> None:
        data = self._read()
        data[self._entry_key(key, collection)] = {
            "value": dict(value),
            "expires_at": None if ttl is None else time.time() + float(ttl),
        }
        self._write(data)

    async def delete(self, key: str, *, collection: str | None = None) -> bool:
        data = self._read()
        removed = data.pop(self._entry_key(key, collection), None) is not None
        if removed:
            self._write(data)
        return removed

    async def get_many(
        self, keys: Sequence[str], *, collection: str | None = None
    ) -> list[dict[str, Any] | None]:
        return [await self.get(key, collection=collection) for key in keys]

    async def ttl_many(
        self, keys: Sequence[str], *, collection: str | None = None
    ) -> list[tuple[dict[str, Any] | None, float | None]]:
        return [await self.ttl(key, collection=collection) for key in keys]

    async def put_many(
        self,
        keys: Sequence[str],
        values: Sequence[Mapping[str, Any]],
        *,
        collection: str | None = None,
        ttl: SupportsFloat | None = None,
    ) -> None:
        if len(keys) != len(values):
            raise ValueError("keys and values must have the same length")
        for key, value in zip(keys, values, strict=True):
            await self.put(key, value, collection=collection, ttl=ttl)

    async def delete_many(
        self, keys: Sequence[str], *, collection: str | None = None
    ) -> int:
        removed = 0
        for key in keys:
            removed += await self.delete(key, collection=collection)
        return removed


def _config_dir() -> Path:
    override = os.environ.get("REEF_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg).expanduser() / "reef"
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "reef"
    return DEFAULT_CONFIG_DIR


def _token_store() -> JsonTokenStore:
    return JsonTokenStore(_config_dir() / "oauth.json")


def _read_exact(file: str) -> str:
    """Read text without changing its line ends.

    :param file: a path, or ``-`` for stdin
    :returns: the text, exactly as stored
    :raises CLIError: when it cannot be read as UTF-8
    """
    try:
        data = sys.stdin.buffer.read() if file == "-" else Path(file).read_bytes()
        return data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CLIError(f"could not read {file}: {exc}") from exc


def _text_source(value: str | None, file: str | None, label: str) -> str:
    if value is not None:
        return _read_exact("-") if value == "-" else value
    if file is None:
        raise CLIError(f"one of --{label} or --{label}-file is required")
    return _read_exact(file)


def _json_source(source: str) -> Any:
    if source == "-":
        text = sys.stdin.read()
        origin = "stdin"
    elif source.startswith("@"):
        origin = source[1:]
        try:
            text = Path(origin).read_text(encoding="utf-8")
        except OSError as exc:
            raise CLIError(f"could not read JSON file {origin}: {exc}") from exc
    else:
        text = source
        origin = "argument"
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CLIError(f"invalid JSON from {origin}: {exc}") from exc


def _add_text_source(parser: argparse.ArgumentParser, name: str) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        f"--{name}", help=f"{name.replace('-', ' ')} text; '-' reads stdin"
    )
    group.add_argument(
        f"--{name}-file",
        metavar="PATH",
        help=f"read {name.replace('-', ' ')} from PATH",
    )


def _seconds(value: str) -> float:
    """Read a number of seconds that is zero or more.

    :param value: the text given on the command line
    :returns: the number
    :raises argparse.ArgumentTypeError: when it is not a number, is
        negative or is NaN
    """
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {value}") from exc
    if not seconds >= 0:  # also refuses NaN, which compares false
        raise argparse.ArgumentTypeError(f"must be 0 or more: {value}")
    return seconds


def _tool_parser(
    subparsers: argparse._SubParsersAction, name: str, help: str
) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(name.replace("_", "-"), help=help)
    parser.set_defaults(tool=name)
    return parser


def build_parser() -> argparse.ArgumentParser:
    """Build the complete CLI parser."""
    parser = argparse.ArgumentParser(
        prog="reef", description="Read and write shared Reef memory over MCP."
    )
    parser.add_argument(
        "--version", action="version", version=f"reef {version('reef-cli')}"
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("REEF_MCP_URL", DEFAULT_MCP_URL),
        help="MCP endpoint (default: %(default)s; env: REEF_MCP_URL)",
    )
    parser.add_argument(
        "--compact", action="store_true", help="emit compact rather than indented JSON"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("login", help="sign in through MCP OAuth and cache the tokens")
    sub.add_parser("logout", help="remove cached OAuth tokens for this endpoint")
    token = sub.add_parser(
        "token", help="print a valid access token for this endpoint (for scripts)"
    )
    token.add_argument(
        "--refresh-within",
        type=_seconds,
        default=DEFAULT_TOKEN_MARGIN,
        metavar="SECONDS",
        help="refresh the token first when it runs out within SECONDS "
        "(default: %(default)s)",
    )
    sub.add_parser("tools", help="list the MCP server's current tool schemas")
    reset = sub.add_parser(
        "reset-test-account",
        help="wipe a test account and reload its fixed memory (test accounts only)",
    )
    reset.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_RESET_TIMEOUT,
        metavar="SECONDS",
        help="how long to wait for search and file reading (default: %(default)s)",
    )
    call = sub.add_parser("call", help="call an exact MCP tool with a JSON object")
    call.add_argument("tool_name")
    call.add_argument(
        "arguments",
        nargs="?",
        default="{}",
        help="JSON object, @file, or '-' for stdin (default: {})",
    )

    _build_tool_parsers(sub)
    return parser


def _reasoned(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Give a tool's parser the optional ``--reason`` every tool but two takes.

    :param parser: the tool's parser
    :returns: the same parser
    """
    parser.add_argument(
        "--reason",
        default="",
        help="why you make this call, in a few words; Reef logs it privately "
        "for the person, to improve Reef",
    )
    return parser


def _confirmable(parser: argparse.ArgumentParser) -> None:
    """Give a staged tool's parser the ``--confirm`` of its second call.

    :param parser: the parser of ``share``, ``forget``, ``instruct`` or ``undo``
    """
    parser.add_argument(
        "--confirm",
        metavar="TOKEN",
        help="the token the first call returned, once the person said yes; "
        "leave out for the first call",
    )


def _build_tool_parsers(sub: argparse._SubParsersAction) -> None:
    """Add one subcommand for each of the tools.

    :param sub: the subparsers of the main parser
    """

    def tool(name: str, help: str, *, reason: bool = True) -> argparse.ArgumentParser:
        parser = _tool_parser(sub, name, help)
        return _reasoned(parser) if reason else parser

    index = tool(
        "load_index", "start here: protocol, persona and the index of every space"
    )
    index.add_argument(
        "--cursor", help="continue from next, without space, folder or search"
    )
    index.add_argument("--space", help="show one space only")
    index.add_argument(
        "--folder", help="expand one folder of that space, such as notes/"
    )
    index.add_argument(
        "--question", action="append", help="search at startup, repeat up to five times"
    )
    index.add_argument("--limit", type=int, help="total search passages")
    recall = tool("recall", "answer one to five questions from memory")
    recall.add_argument("question", nargs="+")
    recall.add_argument("--space", help="search one space only")
    recall.add_argument("--limit", type=int, default=5)
    brief = tool("brief", "get ready to advise or prepare on a topic")
    brief.add_argument("topic")
    brief.add_argument("--space", help="look in one space only")
    brief.add_argument("--entries", type=int, default=10)
    open_ = tool("open", "read whole engrams and stored files by ref")
    open_.add_argument(
        "refs",
        nargs="+",
        help="<space>/<path> for an engram, <space>/file/<key> for a stored "
        "file; end a file ref in #page=N to read a long file from page N",
    )
    open_.add_argument("--as-of", help="ISO-8601 moment to read engrams as of")
    catch_up = tool("catch_up", "list what changed in your spaces")
    catch_up.add_argument("--since", help="ISO-8601 moment; default: last 7 days")
    catch_up.add_argument(
        "--dream-offset",
        type=int,
        help="read the next page of the dream journal, from dream_next_offset",
    )
    remember = tool("remember", "keep one quick fact in a space's inbox")
    remember.add_argument("fact", help="fact text; '-' reads stdin")
    remember.add_argument("--space", default="personal")
    log = tool("log", "add one entry at the end of a log")
    log.add_argument("space")
    log.add_argument("engram", help="the log's path")
    log.add_argument("--heading", required=True)
    _add_text_source(log, "entry")
    write = tool("write", "create or replace up to 20 whole engrams, atomically")
    write.add_argument("space")
    write.add_argument("engrams", help="JSON array, @file, or '-' for stdin")
    write.add_argument("--message", required=True)
    write.add_argument(
        "--confirm", help="token from the first call, after the person's yes"
    )
    store = tool(
        "store_file",
        "keep a document or an image with a description; Reef reads the text "
        "inside, so recall can find it",
    )
    store.add_argument("space")
    store.add_argument("file", type=Path)
    store.add_argument("--mime")
    store.add_argument("--folder", help="destination folder, such as house/contracts")
    store.add_argument("--tag", action="append", help="a tag; repeat for more")
    store.add_argument("--description", required=True)
    store.add_argument("--engram", help="path of the engram the file belongs to")
    keep = tool(
        "keep_artifact",
        "keep a chart, diagram, web page or document you made, exactly as written",
    )
    keep.add_argument("space", nargs="?", help="omit with --artifact share:<id>")
    keep.add_argument("file", help="the source, as a UTF-8 file; '-' reads stdin")
    keep.add_argument("--title", required=True)
    keep.add_argument(
        "--kind",
        required=True,
        help="html, svg, mermaid, markdown, react, slides or sheet. Slides: Markdown with --- on its own line between slides. Sheet: CSV with formulas as written, never computed results. React: one JSX or TSX file with a default export; the viewer provides react, recharts, lucide-react and Tailwind classes",
    )
    keep.add_argument(
        "--keeps-data",
        choices=("true", "false"),
        help="enable html/react window.storage; disables outside libraries",
    )
    keep.add_argument("--description", required=True, help="what it shows")
    keep.add_argument("--message", help="what changed and why")
    keep.add_argument(
        "--based-on",
        help="engrams it was made from, as a JSON array of {engram, version}, "
        "@file, or '-' for stdin",
    )
    keep.add_argument("--artifact", help="id of the artifact to replace")
    keep.add_argument(
        "--expected-version", type=int, help="the version you read, with --artifact"
    )
    keep.add_argument(
        "--tag",
        action="append",
        help="a tag; repeat for more. Leave out to keep those of the artifact",
    )
    tag = tool("tag", "add tags to engrams, files and artifacts, or take them off")
    tag.add_argument("refs", nargs="+", help="refs as recall gives them")
    tag.add_argument("--add", action="append", help="a tag to add; repeat for more")
    tag.add_argument(
        "--remove", action="append", help="a tag to take off; repeat for more"
    )
    correct = tool("correct", "replace one exact passage of an engram or artifact")
    correct.add_argument("space", nargs="?", help="omit with --artifact share:<id>")
    correct.add_argument("engram", nargs="?")
    correct.add_argument("--artifact", help="id of an artifact, instead of an engram")
    _add_text_source(correct, "old-text")
    _add_text_source(correct, "new-text")
    correct.add_argument("--message", required=True)
    correct.add_argument("--expected-version", type=int)
    undo = tool(
        "undo",
        "restore an earlier version of an engram or artifact, or undo a dream in "
        "two calls",
    )
    undo.add_argument("space", nargs="?")
    undo.add_argument("engram", nargs="?")
    undo.add_argument("--version", type=int)
    undo.add_argument("--artifact", help="id of an artifact, instead of an engram")
    undo.add_argument("--dream", help="id of a dream to undo, instead of an engram")
    undo.add_argument("--action", help="undo only this action of the dream")
    _confirmable(undo)
    forget = tool("forget", "delete an engram, artifact or file for good, in two calls")
    forget.add_argument("space")
    target = forget.add_mutually_exclusive_group(required=True)
    target.add_argument("--engram", help="path of the engram to forget")
    target.add_argument("--file", help="key of the file to forget")
    target.add_argument("--artifact", help="id of the artifact to forget")
    _confirmable(forget)
    share = tool("share", "move a personal engram into a shared space, in two calls")
    share.add_argument("engram")
    share.add_argument("to_space")
    share.add_argument("--section", help="exact text to share; '-' reads stdin")
    share.add_argument("--section-file", metavar="PATH")
    share.add_argument(
        "--to-path", help="path of the shared engram; needed with a section"
    )
    _confirmable(share)
    comment = tool(
        "comment_artifact",
        "comment with your name; members and eligible named recipients can read it",
    )
    comment.add_argument("artifact", help="artifact id or share:<id>")
    comment.add_argument(
        "--space", help="required for a member artifact; omit for a share ref"
    )
    comment.add_argument(
        "--action", choices=("add", "resolve", "reopen", "list"), default="add"
    )
    comment.add_argument("--version", type=int)
    comment.add_argument("--text", help="comment text; '-' reads stdin")
    comment.add_argument("--text-file", metavar="PATH")
    comment.add_argument("--quote", help="an exact source passage")
    comment.add_argument("--reply-to")
    comment.add_argument(
        "--comment", help="a comment in the thread to resolve or reopen"
    )
    comment.add_argument("--after", help="next cursor from a comment list")
    artifact_share = tool(
        "share_artifact", "make or stop one artifact share after the person's yes"
    )
    artifact_share.add_argument("space")
    artifact_share.add_argument("artifact")
    artifact_share.add_argument(
        "--email", help="one recipient; omit for a view-only link"
    )
    artifact_share.add_argument(
        "--level", choices=("view", "comment", "edit", "contribute")
    )
    artifact_share.add_argument(
        "--shows-data",
        choices=("true", "false"),
        help="expose saved shared data to anyone with the link",
    )
    artifact_share.add_argument(
        "--version", type=int, help="fixed version; omit for latest"
    )
    artifact_share.add_argument(
        "--expires-at", help="ISO 8601 end; omit for no scheduled end"
    )
    artifact_share.add_argument(
        "--share", help="id of a share to stop instead of making one"
    )
    _confirmable(artifact_share)
    instruct = tool("instruct", "replace the persona, in two calls")
    _add_text_source(instruct, "body")
    _confirmable(instruct)
    # The two-tool connector shape, carried here for parity with the MCP
    # surface. They take no reason: some clients can only ever call these two.
    search = tool("search", "search, in the connector shape", reason=False)
    search.add_argument("query")
    fetch = tool("fetch", "fetch one result from search", reason=False)
    fetch.add_argument("id")


def _file_arguments(args: argparse.Namespace) -> dict[str, Any]:
    """Read a file for ``store_file``: its bytes, name and content type.

    :param args: the parsed ``store-file`` command
    :returns: the arguments of the tool
    :raises CLIError: when the file cannot be read
    """
    try:
        data = args.file.read_bytes()
    except OSError as exc:
        raise CLIError(f"could not read file {args.file}: {exc}") from exc
    mime = args.mime or mimetypes.guess_type(args.file.name)[0]
    return {
        "space": args.space,
        "filename": args.file.name,
        "folder": args.folder,
        "data_base64": base64.b64encode(data).decode("ascii"),
        "mime": mime or "application/octet-stream",
        "description": args.description,
        "engram": args.engram,
        **({"tags": args.tag} if args.tag else {}),
    }


def _artifact_arguments(args: argparse.Namespace) -> dict[str, Any]:
    """Read the arguments of ``keep_artifact``.

    :param args: the parsed ``keep-artifact`` command
    :returns: the arguments of the tool
    :raises CLIError: when the source or the list of engrams cannot be used
    """
    _artifact_space(args.space, args.artifact)
    based_on = None
    if args.based_on is not None:
        if args.file == args.based_on == "-":
            raise CLIError("only one of the source and --based-on can read stdin")
        based_on = _json_source(args.based_on)
        if not isinstance(based_on, list):
            raise CLIError("--based-on must be a JSON array")
    return {
        "space": args.space,
        "title": args.title,
        "kind": args.kind,
        "source": _read_exact(args.file),
        "keeps_data": None if args.keeps_data is None else args.keeps_data == "true",
        "description": args.description,
        "message": args.message,
        "based_on": based_on,
        "artifact": args.artifact,
        "expected_version": args.expected_version,
        **({"tags": args.tag} if args.tag else {}),
    }


def _artifact_space(space: str | None, artifact: str | None) -> None:
    """Require a space for ordinary artifacts and omit it for a share ref.

    :param space: the optional space argument
    :param artifact: the artifact id or share ref
    :raises CLIError: when the two forms are mixed or no target is given
    """
    shared = bool(artifact and artifact.startswith("share:"))
    if shared == bool(space):
        raise CLIError("give a space, or --artifact share:<id> without a space")


def _arguments(args: argparse.Namespace) -> dict[str, Any]:
    """Turn a parsed tool command into the tool's arguments, without ``reason``.

    :param args: the parsed command
    :returns: the arguments; optional ones that were not given are left out
    :raises CLIError: when an argument cannot be used
    """
    tool = args.tool
    if tool in {"recall", "load_index"}:
        search = {}
        if args.question:
            if len(args.question) > 5:
                raise CLIError("Ask at most five questions.")
            if len(args.question) == 1:
                search["question"] = args.question[0]
            else:
                search["questions"] = args.question
            search["limit"] = args.limit
        elif args.limit is not None:
            raise CLIError("--limit needs --question")
        if tool == "recall":
            return {**search, "space": args.space}
        if args.cursor is not None:
            if args.space is not None or args.folder is not None or search:
                raise CLIError(
                    "--cursor cannot be used with --space, --folder or --question"
                )
            return {"cursor": args.cursor}
        if args.folder is not None:
            if args.space is None:
                raise CLIError("--folder needs --space")
            if search:
                raise CLIError("--question cannot be used with --folder")
        return {"space": args.space, "folder": args.folder, **search}
    if tool == "brief":
        return {"topic": args.topic, "space": args.space, "entries": args.entries}
    if tool == "open":
        return {"refs": args.refs, "as_of": args.as_of}
    if tool == "catch_up":
        return {"since": args.since, "dream_offset": args.dream_offset}
    if tool == "remember":
        fact = sys.stdin.read() if args.fact == "-" else args.fact
        return {"fact": fact, "space": args.space}
    if tool == "log":
        return {
            "space": args.space,
            "engram": args.engram,
            "heading": args.heading,
            "entry": _text_source(args.entry, args.entry_file, "entry"),
        }
    if tool == "write":
        engrams = _json_source(args.engrams)
        if not isinstance(engrams, list):
            raise CLIError("write input must be a JSON array")
        return {
            "space": args.space,
            "engrams": engrams,
            "message": args.message,
            **({"confirm": args.confirm} if args.confirm is not None else {}),
        }
    if tool == "store_file":
        return _file_arguments(args)
    if tool == "keep_artifact":
        return _artifact_arguments(args)
    if tool == "tag":
        if not args.add and not args.remove:
            raise CLIError("tag needs --add or --remove")
        return {"refs": args.refs, "add": args.add, "remove": args.remove}
    if tool == "comment_artifact":
        return {
            key: (
                (
                    _text_source(args.text, args.text_file, "text")
                    if args.text is not None or args.text_file is not None
                    else None
                )
                if key == "text"
                else getattr(args, key)
            )
            for key in (
                "artifact",
                "space",
                "action",
                "version",
                "text",
                "quote",
                "reply_to",
                "comment",
                "after",
            )
        }
    if tool == "share_artifact":
        return {
            "shows_data": None if args.shows_data is None else args.shows_data == "true"
        } | {
            key: getattr(args, key)
            for key in (
                "space",
                "artifact",
                "email",
                "level",
                "version",
                "expires_at",
                "share",
                "confirm",
            )
        }
    if tool == "correct":
        _artifact_space(args.space, args.artifact)
        if (args.engram is None) == (args.artifact is None):
            raise CLIError("correct needs either an engram or --artifact")
        return {
            "space": args.space,
            "engram": args.engram,
            "artifact": args.artifact,
            "old_text": _text_source(args.old_text, args.old_text_file, "old-text"),
            "new_text": _text_source(args.new_text, args.new_text_file, "new-text"),
            "message": args.message,
            "expected_version": args.expected_version,
        }
    if tool == "undo":
        targets = [args.engram, args.artifact, args.dream]
        if targets.count(None) != 2 or (args.dream is None) == (args.space is None):
            raise CLIError(
                "undo needs a space and an engram, a space and --artifact, or --dream"
            )
        return {
            "space": args.space,
            "engram": args.engram,
            "artifact": args.artifact,
            "version": args.version,
            "dream": args.dream,
            "action": args.action,
            "confirm": args.confirm,
        }
    if tool == "forget":
        return {
            "space": args.space,
            "engram": args.engram,
            "file": args.file,
            "artifact": args.artifact,
            "confirm": args.confirm,
        }
    if tool == "share":
        if args.section is not None and args.section_file is not None:
            raise CLIError("use only one of --section and --section-file")
        section = None
        if args.section is not None or args.section_file is not None:
            section = _text_source(args.section, args.section_file, "section")
        return {
            "engram": args.engram,
            "to_space": args.to_space,
            "section": section,
            "to_path": args.to_path,
            "confirm": args.confirm,
        }
    if tool == "instruct":
        return {
            "body": _text_source(args.body, args.body_file, "body"),
            "confirm": args.confirm,
        }
    if tool == "search":
        return {"query": args.query}
    if tool == "fetch":
        return {"id": args.id}
    return {}


def tool_call(args: argparse.Namespace) -> tuple[str, dict[str, Any]]:
    """Translate one parsed named command into its exact MCP call.

    :param args: the parsed command
    :returns: the tool's name and its arguments: ``reason`` first, when the
        tool takes one, then every argument that was given
    :raises CLIError: when an argument cannot be used
    """
    tool = args.tool
    arguments = {k: v for k, v in _arguments(args).items() if v is not None}
    if tool not in {"search", "fetch"}:
        arguments = {"reason": args.reason, **arguments}
    return tool, arguments


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return _jsonable(value.model_dump(mode="json"))
    if is_dataclass(value) and not isinstance(value, type):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _print_json(value: Any, *, compact: bool) -> None:
    separators = (",", ":") if compact else None
    print(
        json.dumps(
            _jsonable(value),
            ensure_ascii=False,
            indent=None if compact else 2,
            separators=separators,
        )
    )


def _error_code(response: httpx.Response) -> str:
    """Read the error code of a refused request.

    :param response: the non-200 response
    :returns: the server's code, or ``server_error`` for a 5xx or an unreadable body
    """
    if response.status_code >= 500:
        return "server_error"
    try:
        body = response.json()
    except ValueError:
        return "server_error"
    code = body.get("error") if isinstance(body, dict) else None
    return code if isinstance(code, str) else "server_error"


async def reset_test_account(
    args: argparse.Namespace,
    auth: Any,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    poll_interval: float = READY_POLL_SECONDS,
) -> tuple[dict[str, Any], int]:
    """Reset a test account, then wait until search and file reading work.

    :param args: the parsed command, with ``url`` and ``timeout``
    :param auth: a bearer token, or the OAuth object that signs requests
    :param transport: replaces the network, for tests
    :param poll_interval: seconds between readiness checks
    :returns: what to print, and the exit status
    """
    base = args.url.removesuffix("/").removesuffix("/mcp")
    headers = {"Authorization": f"Bearer {auth}"} if isinstance(auth, str) else {}
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(
            base_url=base,
            headers=headers,
            auth=None if isinstance(auth, str) else auth,
            transport=transport,
            timeout=60.0,
        ) as http:
            response = await http.post("/api/test-account/reset")
            if response.status_code != 200:
                return {"error": _error_code(response)}, 1
            report = response.json()
            while True:
                ready = await http.get("/api/test-account/ready")
                if ready.status_code != 200:
                    return {"error": _error_code(ready)}, 1
                if ready.json().get("ready"):
                    break
                if time.monotonic() - started >= args.timeout:
                    return {"error": "not_ready"}, 1
                await asyncio.sleep(poll_interval)
    except (httpx.HTTPError, ValueError):
        return {"error": "server_error"}, 1
    keys = ("fixture_version", "engrams", "files", "services", "reef_version")
    result = {"reset": True, **{key: report.get(key) for key in keys}}
    result["seconds"] = round(time.monotonic() - started, 1)
    return result, 0


async def access_token(
    url: str,
    store: JsonTokenStore,
    *,
    refresh_within: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str | None, str | None]:
    """Find a valid access token in the cached sign-in, refreshed when needed.

    Never starts a sign-in: without a usable cached sign-in it gives up. A
    refresh goes to the server's ``/token``, as the OAuth client's own
    refresh does, and the new tokens replace the cached ones.

    :param url: the MCP endpoint the sign-in is for
    :param store: the cached OAuth state
    :param refresh_within: refresh first when the token runs out within this
        many seconds
    :param transport: replaces the network, for tests
    :returns: the token and None; or None and the error code,
        ``not_signed_in`` or ``server_error``
    """
    oauth = OAuth(mcp_url=url, client_name="Reef CLI", token_storage=store)
    saved = oauth.token_storage_adapter
    tokens = await saved.get_tokens()
    if tokens is None:
        return None, "not_signed_in"
    expires_at = await saved.get_token_expiry()
    if expires_at is None and tokens.expires_in is None:
        return tokens.access_token, None
    if expires_at is not None and expires_at - time.time() > refresh_within:
        return tokens.access_token, None
    client = await saved.get_client_info()
    if not tokens.refresh_token or client is None or not client.client_id:
        return None, "not_signed_in"
    oauth.context.client_info = client
    form, headers = oauth.context.prepare_token_auth(
        {
            "grant_type": "refresh_token",
            "refresh_token": tokens.refresh_token,
            "client_id": client.client_id,
        },
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    parts = urlsplit(url)
    try:
        async with httpx.AsyncClient(transport=transport, timeout=30.0) as http:
            response = await http.post(
                f"{parts.scheme}://{parts.netloc}/token", data=form, headers=headers
            )
    except httpx.HTTPError:
        return None, "server_error"
    if response.status_code in (400, 401):
        return None, "not_signed_in"
    if response.status_code != 200:
        return None, "server_error"
    try:
        # The cached token's own model, so the CLI needs no import of ``mcp``.
        fresh = type(tokens).model_validate_json(response.content)
    except ValueError:
        # Never echo the body: it may hold a token.
        return None, "server_error"
    if fresh.refresh_token is None:
        fresh = fresh.model_copy(update={"refresh_token": tokens.refresh_token})
    await saved.set_tokens(fresh)
    return fresh.access_token, None


async def upload_file(
    args: argparse.Namespace,
    token: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    """Send a large file as binary multipart, without base64 expansion.

    :param args: the store-file command and server URL
    :param token: the same verified OAuth credential used for MCP
    :param transport: optional test transport
    :returns: the named-command result envelope
    :raises CLIError: for an unreadable file or unsuccessful upload
    """
    origin = urlsplit(args.url)
    url = f"{origin.scheme}://{origin.netloc}/api/uploads/{quote(args.space, safe='')}"
    fields = {"description": args.description, "reason": args.reason}
    for name in ("folder", "engram"):
        if getattr(args, name):
            fields[name] = getattr(args, name)
    if args.tag:
        fields["tags"] = args.tag
    mime = (
        args.mime
        or mimetypes.guess_type(args.file.name)[0]
        or "application/octet-stream"
    )
    try:
        with args.file.open("rb") as source:
            async with httpx.AsyncClient(
                transport=transport,
                timeout=httpx.Timeout(300, connect=30),
                follow_redirects=False,
            ) as http:
                response = await http.post(
                    url,
                    headers={"Authorization": f"Bearer {token}"},
                    files={"file": (args.file.name, source, mime)},
                    data=fields,
                )
    except (OSError, httpx.HTTPError) as error:
        raise CLIError(
            f"Upload did not complete ({type(error).__name__}). Check Reef before retrying."
        ) from error
    if response.status_code != 200:
        try:
            refusal = response.json()
        except ValueError:
            refusal = {}
        detail = refusal.get("detail") if isinstance(refusal, dict) else None
        if isinstance(detail, str):
            raise CLIError(f"{detail[:500]} (HTTP {response.status_code})")
        raise CLIError(
            f"Upload refused (HTTP {response.status_code}). Use Reef's Add files page or check the server version."
        )
    data = response.json()
    return {
        "content": [{"type": "text", "text": json.dumps(data)}],
        "structured_content": data,
        "meta": None,
        "data": data,
        "is_error": False,
    }


async def run(
    args: argparse.Namespace,
    *,
    client_class: type[Client] = Client,
    transport: httpx.AsyncBaseTransport | None = None,
    poll_interval: float = READY_POLL_SECONDS,
) -> int:
    """Execute parsed arguments and return the intended process status.

    :param args: the parsed command
    :param client_class: the MCP client, replaced in tests
    :param transport: the HTTP transport of ``reset-test-account`` and
        ``token``, replaced in tests
    :param poll_interval: seconds between ``reset-test-account`` readiness checks
    :returns: the process status
    """
    store = _token_store()
    if args.command == "logout":
        oauth = OAuth(mcp_url=args.url, client_name="Reef CLI", token_storage=store)
        await oauth.token_storage_adapter.clear()
        _print_json({"logged_out": True, "url": args.url}, compact=args.compact)
        return 0

    if args.command == "token":
        # Only the cached sign-in counts: ``REEF_ACCESS_TOKEN`` is not read.
        found, error = await access_token(
            args.url, store, refresh_within=args.refresh_within, transport=transport
        )
        if found is None:
            print(json.dumps({"error": error}), file=sys.stderr)
            return 1
        print(found)
        return 0

    token = os.environ.get("REEF_ACCESS_TOKEN")
    auth: Any
    if args.command == "login" or not token:
        auth = OAuth(mcp_url=args.url, client_name="Reef CLI", token_storage=store)
    else:
        auth = token

    if args.command == "reset-test-account":
        result, status = await reset_test_account(
            args, auth, transport=transport, poll_interval=poll_interval
        )
        _print_json(result, compact=args.compact)
        return status

    async with client_class(args.url, auth=auth) as client:
        if args.command == "login":
            await client.ping()
            result: Any = {"logged_in": True, "url": args.url}
        elif args.command == "tools":
            result = await client.list_tools()
        elif args.command == "call":
            arguments = _json_source(args.arguments)
            if not isinstance(arguments, dict):
                raise CLIError("call arguments must be a JSON object")
            result = await client.call_tool(args.tool_name, arguments)
        elif args.command == "store-file" and args.file.stat().st_size > MCP_FILE_BYTES:
            bearer = token
            if not bearer:
                saved = await auth.token_storage_adapter.get_tokens()
                bearer = saved.access_token if saved else None
            if not bearer:
                raise CLIError("No upload credential; sign in with reef login.")
            result = await upload_file(args, bearer, transport=transport)
        else:
            name, arguments = tool_call(args)
            result = await client.call_tool(name, arguments)

    serialised = _jsonable(result)
    _print_json(serialised, compact=args.compact)
    if isinstance(serialised, dict):
        # FastMCP wraps the tool payload in CallToolResult.data.
        data = serialised.get("data")
        if (
            "error" in serialised
            or serialised.get("is_error")
            or (isinstance(data, dict) and "error" in data)
        ):
            return 1
    return 0


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        status = asyncio.run(run(args))
    except CLIError as exc:
        parser.exit(2, f"reef: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "reef: interrupted\n")
    except Exception as exc:  # noqa: BLE001 - CLI boundary turns failures into one line
        parser.exit(1, f"reef: {exc}\n")
    raise SystemExit(status)


if __name__ == "__main__":
    main()
