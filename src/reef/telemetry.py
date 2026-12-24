"""Observability, wired so it can see the shape of traffic but not its content.

reef's whole corpus is private memory. A telemetry backend that mirrored it
would recreate exactly the exposure the RLS work has been shrinking -- the
engrams would simply leak somewhere else, to a third party, outside every
policy Postgres enforces. So the rule here is narrower than "avoid PII":
**no engram body, no engram title, no email address, and no engram path ever
leaves this process.**

Instrumentation is therefore deliberately partial. ``instrument_asyncpg``
would attach every statement's parameters to a span, and those parameters are
engram bodies, so it is not enabled; ``instrument_starlette`` captures request
metadata but is configured not to record headers, which carry the session
cookie. What is left -- request timing, status codes, error types, spans
around the expensive paths -- is enough to answer "is it up, is it slow, what
broke" without holding a copy of anyone's memory.

Absent ``LOGFIRE_TOKEN`` every function here is a no-op, so imports, the test
suite, and local development neither require credentials nor reach the
network. That is a hard requirement, not a convenience: a missing token must
never be able to fail a request.
"""

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from logfire import ScrubbingOptions, ScrubMatch

# Fields Logfire scrubs from spans in addition to its own defaults (which
# already cover password, secret, token, and similar). These are the names
# this codebase actually uses for content and identity, and the list is a
# backstop -- the primary defence is never passing the values in.
SCRUB_PATTERNS = [
    "body",
    # What a stored file is called, what it is said to be, and what Reef read
    # inside it. A job kind, log line or span value must not contain these
    # words: Logfire redacts the whole value.
    "description",
    "display_name",
    "email",
    "engram_path",
    "filename",
    # The same path under the tools' and the web API's name for it.
    "page_path",
    # What recall answers with: a piece of an engram.
    "passage",
    "query",
    # What an assistant asks recall, in the person's words.
    "question",
    # The assistant's own words for why it called a method.
    "reason",
    "section_text",
    "subject",
    "text",
    "title",
]

_configured = False


def configure() -> bool:
    """Configure Logfire once, if a write token is present.

    Called from ``reef.server.main`` before the server starts, so every later
    span has somewhere to go. Safe to call more than once; later calls do
    nothing.

    The base URL is explicit because this project lives on Logfire's EU
    instance, and the SDK would otherwise send to the US default.

    :returns: True if telemetry was configured, False if it is disabled
    """
    global _configured
    if _configured:
        return True
    if not os.environ.get("LOGFIRE_TOKEN"):
        return False

    import logfire

    logfire.configure(
        service_name="reef",
        # Railway injects the deploying commit, which makes it possible to
        # say which build a trace came from. Absent locally, hence the guard.
        service_version=os.environ.get("RAILWAY_GIT_COMMIT_SHA") or None,
        environment=os.environ.get("RAILWAY_ENVIRONMENT_NAME") or "local",
        scrubbing=scrubbing(),
        advanced=logfire.AdvancedOptions(base_url=_base_url()),
        # The console exporter would duplicate every span into Railway's log
        # stream, where it is neither searchable nor scrubbed.
        console=False,
    )
    _configured = True
    return True


def keep_error_class(match: "ScrubMatch") -> str | None:
    """Let error classes and fixed report categories through the scrubber.

    ``QueryCanceledError`` holds "query", so Logfire would hide the one thing
    an alert needs to say. ``error_type`` only ever holds a class name.

    :param match: what the scrubber is about to hide
    :returns: the value to keep, or None to hide it
    """
    if match.path == ("attributes", "error_type"):
        return match.value
    if match.path == ("attributes", "report_reason") and match.value in {
        "deception",
        "harmful",
        "private",
        "other",
    }:
        return match.value
    return None


def scrubbing() -> "ScrubbingOptions":
    """Describe what Logfire hides. The tests use it too.

    :returns: the patterns, and the one exception to them
    """
    import logfire

    return logfire.ScrubbingOptions(
        callback=keep_error_class, extra_patterns=SCRUB_PATTERNS
    )


def _base_url() -> str:
    """Return the Logfire instance to export to.

    :returns: the configured base URL, defaulting to the EU instance
    """
    return os.environ.get("LOGFIRE_BASE_URL") or "https://logfire-eu.pydantic.dev"


def is_configured() -> bool:
    """Report whether telemetry is live.

    Callers that emit records use this to stay inert when it is not, rather
    than importing logfire and discovering there is nowhere to send.

    :returns: True once :func:`configure` has run successfully
    """
    return _configured


def request_middleware() -> list:
    """Return ASGI middleware giving one span per request, for ``mcp.run``.

    Middleware rather than ``logfire.instrument_starlette(app)`` because
    ``FastMCP.run`` builds its own application internally -- instrumenting an
    app from ``mcp.http_app()`` would decorate a throwaway object and export
    nothing, while appearing to work. ``run(middleware=...)`` is passed
    straight through to the application actually served.

    ``capture_headers`` stays off: the session cookie is a header, and a
    captured one is a live credential sitting in a third party's database for
    as long as the trace is retained.

    :returns: middleware to pass to ``mcp.run``, empty when disabled
    """
    if not _configured:
        return []

    from opentelemetry.instrumentation.asgi import OpenTelemetryMiddleware
    from starlette.middleware import Middleware

    return [Middleware(OpenTelemetryMiddleware)]


def instrument_clients() -> None:
    """Instrument outbound HTTP, which is process-wide rather than per-app.

    A no-op when :func:`configure` did not run.

    httpx carries the WorkOS token exchange, and each search's query on its
    way to the embedding service. Headers and bodies are not captured, so
    the authorization code, the client secret and the query stay out of
    spans. That is said outright here, because ``LOGFIRE_HTTPX_CAPTURE_ALL``
    in the environment would otherwise switch body capture on.
    """
    if not _configured:
        return

    import logfire

    logfire.instrument_httpx(capture_all=False)


@contextmanager
def job_span(job_id: UUID, kind: str, attempt: int) -> Iterator[dict[str, str]]:
    """Wrap one worker job in a span that says how it went, and nothing else.

    The span carries the job's id, its kind, the attempt number, the outcome
    and the *class* of any error. Never the person, and never an error's
    message or traceback: both can quote the content a job was working on.
    For the same reason the span is always closed as if nothing was raised,
    so Logfire does not attach an exception that passes through it.

    The caller reports the result by filling the yielded mapping, with
    ``outcome`` and, on failure, ``error_type``. An exception that escapes
    is recorded as outcome ``crashed`` with its class, then raised again.

    Anything else that reports to Logfire while the job runs becomes a child
    of this span. No handler does today. One that starts to, for instance by
    writing an audit record, which names its actor, would tie that person to
    this job's id in Logfire. Weigh that before adding one.

    Without telemetry the mapping is still yielded and simply discarded.

    :param job_id: the job's id, a random value that names no person
    :param kind: the job's kind
    :param attempt: which attempt this is, counting from one
    :returns: a context manager yielding the mapping to report the result in
    """
    result: dict[str, str] = {}
    if not _configured:
        yield result
        return

    import logfire

    span = logfire.span("job {kind}", kind=kind, job_id=str(job_id), attempt=attempt)
    span.__enter__()
    try:
        yield result
    except BaseException as error:
        result["outcome"] = "crashed"
        result["error_type"] = type(error).__name__
        raise
    finally:
        for name, value in result.items():
            span.set_attribute(name, value)
        if result.get("outcome") in {"retry", "failed", "crashed"}:
            span.set_level("warn" if result["outcome"] == "retry" else "error")
        span.__exit__(None, None, None)


def tool_failed(tool: str, error: Exception) -> None:
    """Report that a tool failed unexpectedly, for the alert in the runbook.

    Sends the tool's name and the error's class. Never its message or
    traceback: both can quote an engram or an address. Inert without
    telemetry, and an error while reporting never reaches the caller.

    :param tool: the method's name
    :param error: what ended the call
    """
    if not _configured:
        return

    import logfire

    with suppress(Exception):
        logfire.error(
            "reef.tool.failed",
            tool=tool,
            error_type=type(error).__name__,
            _exc_info=False,
        )


def forward_logs(logger: logging.Logger) -> None:
    """Send one logger's records to Logfire as well as to where they go now.

    Takes a single named logger on purpose. The root logger would also carry
    whatever libraries log, and a database driver's error can quote a
    statement's parameters, which are engram bodies. Only pass a logger whose
    every message is known to be free of content and identity.

    Besides the message and its arguments, the handler sends where in the
    code the record was logged: file path, line and function name.

    A no-op when :func:`configure` did not run, and safe to call twice.

    :param logger: the logger whose records to forward
    """
    if not _configured:
        return

    import logfire

    if any(isinstance(h, logfire.LogfireLoggingHandler) for h in logger.handlers):
        return
    logger.addHandler(logfire.LogfireLoggingHandler())


def artifact_reported(artifact_id: UUID, share_kind: str, reason: str) -> None:
    """Emit the operator's fixed artifact-report event without visitor data.

    :param artifact_id: the artifact resolved by the reporting helper
    :param share_kind: link or named
    :param reason: the fixed report category
    """
    if not _configured:
        return
    import logfire

    with suppress(Exception):
        logfire.warn(
            "reef.artifact.reported",
            artifact_id=str(artifact_id),
            share_kind=share_kind,
            report_reason=reason,
            _exc_info=False,
        )
