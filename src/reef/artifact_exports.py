"""Bounded exports in a separate process, without credentials or active links."""

import asyncio
import contextlib
import json
import os
import pwd
import signal
import sys
from dataclasses import dataclass

MAX_SOURCE = 100_000
MAX_OUTPUT = 8 * 1024 * 1024
MEMORY_MB = 256
DEADLINE = 19
_active = False
_FORMATS = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "csv": "text/csv; charset=utf-8",
    "source": "text/plain; charset=utf-8",
}
_KINDS = {
    "markdown": {"docx", "pdf"},
    "slides": {"pptx", "pdf"},
    "sheet": {"xlsx", "csv"},
    "html": set(),
    "svg": set(),
    "mermaid": set(),
    "react": set(),
}
_ERRORS = {"export_formula", "export_complex", "export_unavailable"}


class ExportRefused(Exception):
    """An export refusal whose fixed code contains no source text."""

    def __init__(self, code: str) -> None:
        """Keep a fixed, safe failure code.

        :param code: the reason for refusing
        """
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Export:
    """A complete attachment and the child's measured peak resident memory."""

    data: bytes
    media_type: str
    extension: str
    peak_bytes: int


async def render_export(kind: str, source: str, title: str, format: str) -> Export:
    """Render one export without blocking the event loop or queuing sources.

    One child per application process, no waiting queue. The production child
    has its own user, distinct from the uploaded-file reader. It inherits no
    credentials, cannot fork, and has bounded CPU, address space and output.

    :param kind: the stored artifact kind
    :param source: the unchanged stored source
    :param title: the stored title
    :param format: the requested attachment format
    :returns: the attachment and measured memory
    :raises ExportRefused: a fixed refusal, never library error text
    """
    global _active
    if kind not in _KINDS or format not in (_KINDS[kind] | {"source"}):
        raise ExportRefused("export_format")
    if len(source) > MAX_SOURCE or len(title) > 200:
        raise ExportRefused("export_complex")
    if _active:
        raise ExportRefused("export_busy")
    _active = True  # No await between testing and taking this process's slot.
    process = None
    try:
        identity = {}
        if os.getuid() == 0:
            user = pwd.getpwnam("exporter")
            identity = {"user": user.pw_uid, "group": user.pw_gid, "extra_groups": []}
        async with asyncio.timeout(DEADLINE):
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-B",
                "-m",
                "reef.artifact_export_child",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"},
                cwd="/",
                start_new_session=True,
                limit=8192,
                **identity,
            )
            process.stdin.write(
                json.dumps(
                    {
                        "kind": kind,
                        "source": source,
                        "title": title,
                        "format": format,
                        "limited_user": bool(identity),
                    },
                    ensure_ascii=False,
                ).encode()
            )
            await process.stdin.drain()
            process.stdin.close()
            header = json.loads(await process.stdout.readline())
            if header.get("error") in _ERRORS:
                raise ExportRefused(header["error"])
            size, peak = header.get("length"), header.get("peak_bytes")
            if (
                type(size) is not int
                or not 0 <= size <= MAX_OUTPUT
                or type(peak) is not int
            ):
                raise ExportRefused("export_unavailable")
            data = await process.stdout.readexactly(size)
            if await process.stdout.read(1) or await process.wait() != 0:
                raise ExportRefused("export_unavailable")
            return Export(
                data, _FORMATS[format], "txt" if format == "source" else format, peak
            )
    except ExportRefused:
        raise
    except TimeoutError:
        raise ExportRefused("export_timeout") from None
    except Exception:  # noqa: BLE001 - never expose source or library error text
        raise ExportRefused("export_unavailable") from None
    finally:
        if process is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
        _active = False
