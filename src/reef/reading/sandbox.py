"""Run a file's parser in a child process that holds nothing worth stealing.

Uploaded files are untrusted, and parsers have bugs. So the worker never
parses a file itself. It starts :mod:`reef.reading.child`, writes the bytes
to its stdin and reads JSON from its stdout, and a PNG's raw bytes after it
when the answer holds one. The child:

- gets an environment of three variables, so no storage key, database URL
  or API key of the worker reaches it;
- runs Python isolated (``-I``: no ``PYTHON*`` variables, no user site, no
  current directory on the path) and writes no bytecode (``-B``);
- runs as the unprivileged ``reader`` user, with its group only, when the
  worker runs as root;
- caps its own memory, CPU time, open files and core dumps before it reads
  a byte, and, as ``reader``, the processes it may start
  (:func:`reef.reading.child.apply_limits`);
- runs in a session of its own, so its whole process group can be killed
  once the read ends, however it ended;
- has its stderr thrown away, and is heard on stdout only up to a bound
  derived from its operation and the limits, never from what the file
  declares (see :func:`run_child`).

A process that left the group still runs as ``reader``. A root worker on
Linux kills every process of ``reader`` before and after each reading job
(:func:`kill_reader_processes`).

A killed process stays a zombie until its parent collects it, and Linux
counts a zombie against the child's cap on processes. A process whose
parent was killed goes to the nearest ancestor that adopts orphans, else to
PID 1. That is ``tini`` when the start command names it, and it collects
them; a bare ``uv run`` as PID 1 collects nothing. So a root worker on
Linux does not rely on PID 1: it adopts its descendants' orphans
(:func:`adopt_orphans`) and collects those of ``reader``: around each child,
and in each sweep (:func:`reap_orphans`).

A failure comes back as a :class:`~reef.reading.ReadFailed` class and
nothing else. Whatever the child printed stays out of every exception, log
line and span: it may be the file's own text.
"""

import asyncio
import contextlib
import ctypes
import json
import math
import os
import pwd
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from reef.config import get_settings
from reef.reading import (
    ChildCrashed,
    Encrypted,
    FileKind,
    NoMainPart,
    OutOfProcesses,
    ReadFailed,
    ReadTimedOut,
    SandboxUnavailable,
    TooLarge,
    Unreadable,
)
from reef.reading.pages import MAX_PIXELS, MIN_SCAN_DPI, MIN_SIDE, PNG_SIGNATURE

READER_USER = "reader"
"""The unprivileged user a root worker runs the child as. The Docker image
creates it."""

DEFAULT_ANSWER_BYTES = 16 * 1024 * 1024
"""The most an operation without a bound of its own may print. Parsing JSON
takes many times its size in memory, so an operation that answers with
more must declare a bound derived from its input."""

ANSWER_SLACK = 64 * 1024
"""Room for the JSON around an answer, and for an error. Also the most the
JSON line before a PNG may take."""

MOST_PAGES = 2**31 - 1
"""The most pages a child may say a file has: what the ``pages`` column
holds."""

_COUNTS_TO_ONE_MORE = frozenset({FileKind.DOCX, FileKind.XLSX, FileKind.PPTX})
"""The text formats whose count of parts stops at one past the most read."""

PROC = Path("/proc")
"""Where Linux lists its processes."""

PR_SET_CHILD_SUBREAPER = 36
"""The ``prctl`` option that makes a process adopt its descendants' orphans."""

_SWEEPS = 100
"""How many times a sweep looks again for processes started while it looked."""

PROCESSES_PER_PAGE = 4
"""How many processes of ``reader`` one page read at once may need: its
child, the Tesseract the child starts, and room for two more. Linux counts
each thread as one too. A child that runs as ``reader`` may have this many
times ``reading.parallel_pages``, because Linux counts every process of the
user together. Enough for the reads (in the image, four pages at once peak
at eight), too few for a fork chain."""

_CHUNK_BYTES = 64 * 1024

_FAILURES: dict[str, type[ReadFailed]] = {
    failure.__name__: failure
    for failure in (
        Unreadable,
        NoMainPart,
        Encrypted,
        TooLarge,
        ReadTimedOut,
        ChildCrashed,
    )
}
"""The failures a child may name. Any other name counts as a crash."""


def parts_answer_bytes(part_chars: int, max_parts: int) -> int:
    """Return the most the ``parts`` operation can print.

    The answer holds at most ``max_parts`` parts of at most ``part_chars``
    characters. A character is at most four bytes in UTF-8, and JSON escaping
    at most doubles one that stays a byte. Each part adds a quote pair and a
    separator. So the bound depends on the limits, never on the file: no
    file, however it unpacks, makes the worker read more.

    :param part_chars: the most characters in one part
    :param max_parts: the most parts in the answer
    :returns: the bound, in bytes
    """
    return max_parts * (4 * part_chars + 4) + ANSWER_SLACK


def _is_parts(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``parts`` gives.

    :param answer: the child's answer
    :param args: ``parts``, the kind, the part size and the most parts
    :returns: True for ``{"parts": [str, ...], "pages": int}`` with no more
        than the most parts, and ``pages`` at least as many as are given and
        at most :data:`MOST_PAGES`; for Word, Excel and PowerPoint, at most
        one more than the most parts
    """
    parts = answer.get("parts")
    pages = answer.get("pages")
    most = MOST_PAGES
    if args[1] in _COUNTS_TO_ONE_MORE:
        most = min(most, int(args[3]) + 1)
    return (
        answer.keys() == {"parts", "pages"}
        and isinstance(parts, list)
        and len(parts) <= int(args[3])
        and all(isinstance(part, str) for part in parts)
        and _is_count(pages)
        and len(parts) <= pages <= most
    )


def text_answer_bytes(chars: int) -> int:
    """Return the most an answer holding one page of text can print.

    The same reckoning as :func:`parts_answer_bytes`, for one part. Room for
    a confidence or a resolution is in the slack.

    :param chars: the most characters in the text
    :returns: the bound, in bytes
    """
    return parts_answer_bytes(chars, 1)


def png_answer_bytes(pixels: int) -> int:
    """Return the most an answer holding one page's PNG can print.

    The PNG is greyscale, a byte a pixel, and each row adds a filter byte:
    at worst, with rows :data:`~reef.reading.pages.MIN_SIDE` pixels wide,
    1/64 more. Deflate and the PNG's chunks add well under 0.1%; 0.2% is
    allowed. The PNG travels as raw bytes after a one-line JSON header, which
    the slack holds. So the bound follows from the pixel cap, never from the
    file: about 41 MB for a page of 40 million pixels.

    :param pixels: the most pixels in the page
    :returns: the bound, in bytes
    """
    png = pixels + pixels // MIN_SIDE + pixels // 500 + ANSWER_SLACK
    return png + ANSWER_SLACK


def _is_count(value: object) -> bool:
    """Tell whether a value is a whole number, and not a truth value.

    :param value: from the child's answer
    :returns: True for an ``int`` that is not a ``bool``
    """
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: object, chars: int) -> bool:
    """Tell whether a value is a text no longer than allowed.

    :param value: from the child's answer
    :param chars: the most characters
    :returns: True for a ``str`` of at most ``chars`` characters
    """
    return isinstance(value, str) and len(value) <= chars


def _is_survey(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``survey`` gives.

    :param answer: the child's answer
    :param args: ``survey``, the kind and the most pages that will be read
    :returns: True for ``{"pages": int}``, from one page to
        :data:`MOST_PAGES`; for an image, at most one more than will be read
    """
    if answer.keys() != {"pages"} or not _is_count(answer["pages"]):
        return False
    most = MOST_PAGES
    if args[1] == FileKind.IMAGE:
        most = min(most, int(args[2]) + 1)
    return 1 <= answer["pages"] <= most


def _is_png(value: object) -> bool:
    """Tell whether a value is a PNG's bytes.

    :param value: from the child's answer, after :func:`_answer` has taken
        the bytes that followed it
    :returns: True for ``bytes`` that start with the PNG signature
    """
    return isinstance(value, bytes) and value.startswith(PNG_SIGNATURE)


def _is_page(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``page`` gives.

    :param answer: the child's answer
    :param args: ``page``, the number, the resolution and the most characters
    :returns: True for ``{"text": str}`` within the most characters, or for
        a PNG with the resolution it was rendered at: the one asked for, or
        a lower one down to :data:`~reef.reading.pages.MIN_SCAN_DPI`
    """
    if answer.keys() == {"text"}:
        return _is_text(answer["text"], int(args[3]))
    if answer.keys() != {"png", "dpi"} or not _is_count(answer["dpi"]):
        return False
    asked = int(args[2])
    return _is_png(answer["png"]) and min(MIN_SCAN_DPI, asked) <= answer["dpi"] <= asked


def _is_frame(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``frame`` gives.

    :param answer: the child's answer
    :param args: ``frame`` and the number
    :returns: True for ``{"png": bytes}``
    """
    return answer.keys() == {"png"} and _is_png(answer["png"])


def thumb_answer_bytes(side: int) -> int:
    """Return the most an answer holding one thumbnail's PNG can print.

    The PNG is colour, three bytes a pixel, with a filter byte a row; 1% is
    allowed for deflate and the PNG's chunks. So the bound follows from the
    side asked for, never from the file: about 1.3 MB for 640 pixels.

    :param side: the most pixels on the thumbnail's longer side
    :returns: the bound, in bytes
    """
    raw = 3 * side * side + side
    return raw + raw // 100 + 2 * ANSWER_SLACK


def _is_thumb(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``thumb`` gives.

    :param answer: the child's answer
    :param args: ``thumb``, the kind and the side
    :returns: True for ``{"png": bytes}``
    """
    return answer.keys() == {"png"} and _is_png(answer["png"])


def join_answer_bytes(lengths: list[int]) -> int:
    """Return the most an answer holding a joined PDF can print.

    The joined PDF holds the parts' pages and little else. PDFium may write
    them less compactly than a part did, so twice the parts' size is allowed.

    :param lengths: how many bytes each part takes
    :returns: the bound, in bytes
    """
    total = sum(lengths)
    return 2 * total + 16 * ANSWER_SLACK


def _is_join(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``join`` gives.

    :param answer: the child's answer
    :param args: ``join`` and each part's length
    :returns: True for a page count for each part and a PDF's bytes
    """
    pages = answer.get("pages")
    pdf = answer.get("pdf")
    return (
        answer.keys() == {"pages", "pdf"}
        and isinstance(pages, list)
        and len(pages) == len(args) - 1
        and all(_is_count(count) and count > 0 for count in pages)
        and isinstance(pdf, bytes)
        and pdf.startswith(b"%PDF-")
    )


def _is_confidence(value: object) -> bool:
    """Tell whether a value is a confidence, or none.

    :param value: from the child's answer
    :returns: True for None, or a finite number from 0 to 1
    """
    if value is None:
        return True
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def _is_ocr(answer: dict, args: list[str]) -> bool:
    """Tell whether an answer is what ``ocr`` gives.

    :param answer: the child's answer
    :param args: ``ocr``, the program, the languages, the resolution and the
        most characters
    :returns: True for a text within the most characters and a confidence
    """
    return (
        answer.keys() == {"text", "confidence"}
        and _is_text(answer["text"], int(args[4]))
        and _is_confidence(answer["confidence"])
    )


class _Operation(NamedTuple):
    """What one operation may print, and what its answer looks like."""

    answer_bytes: Callable[[list[str]], int]
    """The most it may print in all, from its arguments and the limits."""
    shaped: Callable[[dict, list[str]], bool]
    """The check of its answer's shape."""
    json_bytes: Callable[[list[str]], int] | None = None
    """The most its JSON may take when no PNG follows it; None when the
    answer is JSON alone, bounded by :attr:`answer_bytes`. Parsing takes many
    times its input in memory, so an answer that may hold a PNG bounds its
    JSON on its own."""


_OPERATIONS: dict[str, _Operation] = {
    "parts": _Operation(
        lambda args: parts_answer_bytes(int(args[2]), int(args[3])), _is_parts
    ),
    "survey": _Operation(lambda args: ANSWER_SLACK, _is_survey),
    "page": _Operation(
        lambda args: max(text_answer_bytes(int(args[3])), png_answer_bytes(MAX_PIXELS)),
        _is_page,
        lambda args: text_answer_bytes(int(args[3])),
    ),
    "frame": _Operation(
        lambda args: png_answer_bytes(MAX_PIXELS), _is_frame, lambda args: ANSWER_SLACK
    ),
    "thumb": _Operation(
        lambda args: thumb_answer_bytes(int(args[2])),
        _is_thumb,
        lambda args: ANSWER_SLACK,
    ),
    "ocr": _Operation(lambda args: text_answer_bytes(int(args[4])), _is_ocr),
    "join": _Operation(
        lambda args: join_answer_bytes([int(length) for length in args[1:]]),
        _is_join,
        lambda args: ANSWER_SLACK,
    ),
}
"""Each operation's bounds, derived from its arguments and the limits, and
the check of its answer's shape. An operation not here gets
:data:`DEFAULT_ANSWER_BYTES` and no check: every operation a later reader
adds belongs here."""


def child_command() -> list[str]:
    """Return the command that starts the child, without its arguments.

    :returns: this Python, isolated and writing no bytecode, running
        :mod:`reef.reading.child`
    """
    return [sys.executable, "-I", "-B", "-m", "reef.reading.child"]


def child_environment() -> dict[str, str]:
    """Return the child's whole environment.

    Built from nothing, never copied from the worker's.

    :returns: a fixed search path, a UTF-8 locale, and one OpenMP thread
    """
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "OMP_THREAD_LIMIT": "1"}


def child_user() -> str | None:
    """Tell which user the child runs as.

    :returns: ``reader`` when the worker runs as root; None otherwise, and
        the child runs as the worker's own user
    :raises SandboxUnavailable: when the worker runs as root and ``reader``
        does not exist: a root child would undo the sandbox
    """
    if os.geteuid() != 0:
        return None
    try:
        pwd.getpwnam(READER_USER)
    except KeyError:
        raise SandboxUnavailable from None
    return READER_USER


def _identity() -> dict[str, Any]:
    """Return the user options for starting the child.

    :returns: the user, group and supplementary groups to switch to, or
        nothing when the worker is not root
    :raises SandboxUnavailable: when the worker is root and ``reader`` is missing
    """
    user = child_user()
    if user is None:
        return {}
    entry = pwd.getpwnam(user)
    # Without the group and an empty group list, the child would keep
    # root's group and every supplementary group of the worker.
    return {"user": entry.pw_uid, "group": entry.pw_gid, "extra_groups": []}


def _kill_group(process: asyncio.subprocess.Process) -> None:
    """Kill the child and every process it started that stayed in its group.

    :param process: the child, leader of its own process group
    """
    # The group is gone already, or only zombies are left in it, which
    # macOS answers with a refusal.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def _sweeps_reader() -> bool:
    """Tell whether this process sweeps ``reader``: a root process on Linux.

    Elsewhere the child runs as the process's own user, and nothing tells
    the child's processes from the process's own.

    :returns: True on Linux as root
    """
    return sys.platform.startswith("linux") and os.geteuid() == 0


def reader_uid() -> int | None:
    """Return the user id of ``reader`` when this process sweeps it.

    :returns: the id; None when this process does not sweep, or there is
        no such user
    """
    if not _sweeps_reader():
        return None
    try:
        return pwd.getpwnam(READER_USER).pw_uid
    except KeyError:
        return None


def adopt_orphans() -> bool:
    """Make this process adopt the orphans of its descendants.

    When the read's process group is killed, a Tesseract the child started
    loses its parent. Linux hands it to the nearest ancestor that adopts
    orphans (``PR_SET_CHILD_SUBREAPER``), else to PID 1. Where PID 1 is a
    bare ``uv run``, it never collects them, and each zombie counts against
    the child's cap on processes until it is collected. With this, the
    orphans come to this process, whatever PID 1 is, and
    :func:`reap_orphans` collects them. An init process at PID 1 (``tini``,
    see the Dockerfile) does not change that: Linux asks the nearest
    adopting ancestor first, so the init gets only the orphans of processes
    that do not descend from this one.

    The worker calls it once at start-up, and so does every script that
    reads through the sandbox as root. Linux only, and only as root, like
    the sweep: elsewhere nothing here collects orphans, so they are better
    left to PID 1.

    :returns: whether this process now adopts orphans
    :raises OSError: when Linux refuses
    """
    if not _sweeps_reader():
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))
    return True


def kill_reader_processes() -> int:
    """Kill every process of the ``reader`` user, and collect its zombies.

    A child that runs code from a hostile file can start a process that
    outlives its read. One that stays in the child's process group dies with
    it; one that left the group (``setsid``) does not. It would run as
    ``reader``, like every later child, so it could read the files they are
    given through their ``/proc/<pid>/fd``.

    The worker calls this at the start and at the end of each reading job.
    It runs one job at a time, so no read is in flight then, and every
    process of ``reader`` is one left behind. Nothing else in the worker's
    container may run as ``reader`` meanwhile: a timing run of
    ``scripts/file_report.py`` beside a reading job loses its read.

    Before and after the kills it collects every zombie of ``reader`` this
    process adopted, session leaders too (:func:`reap_orphans`): with no
    read in flight, none of them is a child asyncio waits for. A process
    killed here may end only after the second look; the next sweep, or the
    next read, collects it.

    Linux only, and only when the worker runs as root: elsewhere the child
    runs as the worker's own user, and nothing tells its processes from the
    worker's. It reads ``/proc`` and signals with the standard library.

    :returns: how many processes were killed
    :raises OSError: when ``/proc`` cannot be read
    """
    uid = reader_uid()
    if uid is None:
        return 0
    reap_orphans(uid, PROC, leaders=True)
    killed = kill_owned_by(uid, PROC)
    reap_orphans(uid, PROC, leaders=True)
    return killed


def reap_orphans(uid: int, proc: Path, *, leaders: bool) -> int:
    """Collect the zombies of one user that this process adopted.

    Only a zombie whose parent is this process, and whose every thread has
    ended, is waited on, and never with a wait that blocks. Nothing else is
    waited on: not another user's process, not another parent's.

    Each child :func:`run_child` starts leads its own session, and asyncio
    collects it. While reads run, a session leader is left alone
    (``leaders=False``): what is collected then is a process a child
    started, such as its Tesseract. Between reads, when no child runs,
    session leaders are collected too: processes that hostile code moved to
    a session of their own.

    :param uid: the user
    :param proc: where the processes are listed, ``/proc`` on Linux
    :param leaders: whether to collect a process that leads its session
    :returns: how many were collected
    :raises OSError: when ``proc`` cannot be listed
    """
    me = str(os.getpid())
    collected = 0
    for pid, fields in _statuses(proc):
        if (
            not _ended(fields)
            or fields.get("PPid", "").strip() != me
            or str(uid) not in fields.get("Uid", "").split()
        ):
            continue
        # Ours until we collect it, so the id cannot be given to another.
        try:
            if not leaders and os.getsid(pid) == pid:
                continue
            collected += os.waitpid(pid, os.WNOHANG)[0] == pid
        except (ChildProcessError, ProcessLookupError):
            continue
    return collected


def kill_descendants(uid: int, proc: Path) -> int:
    """Kill every live process of one user that descends from this process.

    For a script that reads through the sandbox and adopts orphans, such as
    ``scripts/file_report.py``, once no read of its own is in flight: what
    its reads left is its own, and when it ends, its orphans would go to
    PID 1, which never collects them. The worker's processes descend from
    the worker, not from it, and are left alone. Descent is followed
    through each process's parent, so a process a leftover started goes
    too. Like :func:`kill_owned_by`, it looks again after each round, at
    most :data:`_SWEEPS` times.

    Each process is looked at once more just before it is killed
    (:func:`_still_there`): it must still be the user's, and its parent must
    be the one it was listed under, or this process, which adopts it when
    that parent ends. A process is killed before its parent, so the kills
    themselves change no parent that is still to be checked.

    :param uid: the user
    :param proc: where the processes are listed, ``/proc`` on Linux
    :returns: how many processes were killed
    :raises OSError: when ``proc`` cannot be listed
    """
    me = os.getpid()
    killed: set[int] = set()
    for _ in range(_SWEEPS):
        statuses = dict(_statuses(proc))
        children: dict[int, list[int]] = {}
        for pid, fields in statuses.items():
            parent = fields.get("PPid", "").strip()
            if parent.isdecimal():
                children.setdefault(int(parent), []).append(pid)
        found: list[int] = []
        seen: set[int] = set()
        below = list(children.get(me, []))
        while below:
            pid = below.pop()
            if pid in seen:
                continue
            seen.add(pid)
            below.extend(children.get(pid, []))
            fields = statuses[pid]
            if (
                pid not in killed
                and not _ended(fields)
                and str(uid) in fields.get("Uid", "").split()
            ):
                found.append(pid)
        if not found:
            break
        # Listed parent first, so reversed: every process before its parent.
        for pid in reversed(found):
            parents = {statuses[pid].get("PPid", "").strip(), str(me)}
            if not _still_there(pid, uid, proc, parents):
                continue
            # It may have ended since it was listed.
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
            killed.add(pid)
    return len(killed)


def collect_orphans() -> None:
    """Collect the zombies of ``reader`` a child left, around a read.

    Session leaders are left to the sweep: see :func:`reap_orphans`. Never
    raises: a ``/proc`` that cannot be read fails the next sweep, which
    reports it, and must not take the place of the read's own outcome.
    Linux only, and only as root; elsewhere it does nothing.
    """
    uid = reader_uid()
    if uid is not None:
        with contextlib.suppress(OSError):
            reap_orphans(uid, PROC, leaders=False)


def kill_owned_by(uid: int, proc: Path) -> int:
    """Kill every live process of one user, then look again until none is left.

    A process is the user's when any of its user ids is: real, effective,
    saved or file system. So a setuid program the user started counts too. A
    zombie with no other thread has ended and is passed over. A zombie with
    more threads has not: code can end its main thread alone, and the others
    run on as the user. It is killed like any live process: a signal to its
    id reaches every thread. After each round of kills the sweep looks
    again, for processes forked while it looked, at most :data:`_SWEEPS`
    times.

    Each process is looked at once more just before it is killed
    (:func:`_still_there`): its id may have gone to another user's process
    since it was listed.

    :param uid: the user
    :param proc: where the processes are listed, ``/proc`` on Linux
    :returns: how many processes were killed
    """
    killed: set[int] = set()
    for _ in range(_SWEEPS):
        found = [pid for pid in _owned_by(uid, proc) if pid not in killed]
        if not found:
            break
        for pid in found:
            if not _still_there(pid, uid, proc):
                continue
            # It may have ended since it was listed.
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
            killed.add(pid)
    return len(killed)


def _still_there(
    pid: int, uid: int, proc: Path, parents: set[str] | None = None
) -> bool:
    """Tell whether a process listed a moment ago is still the one to kill.

    A process can end between the listing and the kill, and the kernel may
    then give its id to a new process: another user's, or one that descends
    from somewhere else. So its status is read again, as near to the kill as
    can be. This narrows the gap to the time between two system calls; it
    does not close it.

    :param pid: the process
    :param uid: the user it must still belong to
    :param proc: where the processes are listed
    :param parents: the parent ids it may have, as ``/proc`` writes them;
        None when its parent does not matter
    :returns: True when it is listed, has not ended, is the user's, and has
        one of the parents asked for
    """
    try:
        fields = _fields((proc / str(pid) / "status").read_text(errors="replace"))
    except OSError:
        return False
    return (
        not _ended(fields)
        and str(uid) in fields.get("Uid", "").split()
        and (parents is None or fields.get("PPid", "").strip() in parents)
    )


def _owned_by(uid: int, proc: Path) -> list[int]:
    """List the live processes of one user.

    A zombie, or a process being removed, counts as ended only when it has
    at most one thread, its main thread, which has ended. One whose thread
    count cannot be read counts as live.

    The kernel escapes a line break in a process's name, so no process can
    write a line of its status that reads as another field.

    :param uid: the user
    :param proc: where the processes are listed
    :returns: their ids, lowest first
    """
    owned = [
        pid
        for pid, fields in _statuses(proc)
        if not _ended(fields) and str(uid) in fields.get("Uid", "").split()
    ]
    return sorted(owned)


def _statuses(proc: Path) -> Iterator[tuple[int, dict[str, str]]]:
    """Read the status of every process listed.

    :param proc: where the processes are listed
    :returns: each process's id and the fields of its status, in the order
        listed; a process that ended while it was read is left out
    :raises OSError: when ``proc`` cannot be listed
    """
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            status = (entry / "status").read_text(errors="replace")
        except OSError:
            # It ended while the sweep looked.
            continue
        yield int(entry.name), _fields(status)


def _fields(status: str) -> dict[str, str]:
    """Split a process's status into its fields.

    :param status: the text of its ``status`` file
    :returns: each field's name and value
    """
    lines = status.splitlines()
    return dict(line.split(":", 1) for line in lines if ":" in line)


def _ended(fields: dict[str, str]) -> bool:
    """Tell whether a process has ended: a zombie, or being removed, with no
    thread left running.

    :param fields: the fields of its status
    :returns: True once its last thread has ended; False when its thread
        count cannot be read
    """
    state = fields.get("State", "").strip()[:1]
    return state in ("Z", "X") and fields.get("Threads", "").strip() in ("0", "1")


async def run_child(
    args: list[str],
    data: bytes,
    *,
    seconds: float,
    answer_bytes: int | None = None,
) -> dict:
    """Run one operation in the child and return its answer.

    The answer is read only up to a bound, and parsed only within it: a
    child that gets code from a hostile file must not cost the worker its
    memory. Each operation needs a bound derived from its input and the
    limits, declared in ``_OPERATIONS`` or passed as ``answer_bytes``, with
    its answer's shape: ``parts`` (:func:`parts_answer_bytes`), ``survey``,
    ``page``, ``frame`` (:func:`png_answer_bytes`) and ``ocr``
    (:func:`text_answer_bytes`). The JSON is bounded on its own: the line
    before a PNG to :data:`ANSWER_SLACK`, a page's text to its text's bound.
    A PNG that follows the JSON is checked against the length the JSON
    gives, and handed back as ``bytes``. When the read ends, however it
    ends, the child's process group is killed.

    A child that runs as ``reader`` is also given a cap on its processes:
    :data:`PROCESSES_PER_PAGE` for each page read at once. One that runs as
    the worker's own user is not: Linux would count the worker's processes
    against it. Before the child starts and after it ends, the zombies
    earlier children left are collected, so they do not fill the cap within
    a job (:func:`reap_orphans`).

    :param args: the operation and its operands, as
        :func:`reef.reading.child.main` takes them after the limits
    :param data: the bytes the child reads from stdin
    :param seconds: the longest the child may run, wall clock; its CPU time
        is capped at this, rounded up
    :param answer_bytes: the most the child may print; by default the
        operation's own bound, else :data:`DEFAULT_ANSWER_BYTES`
    :returns: the child's answer, a JSON object without an ``error`` key,
        in the operation's shape; its ``png``, if any, is the PNG's bytes
    :raises ReadTimedOut: when the child runs out of time
    :raises ReadFailed: the class the child named, when it named one
    :raises ChildCrashed: when the child prints more than its bound, or
        ends without an answer of the right shape
    :raises OutOfProcesses: when the child could not start a process or a
        thread: the worker is short of room, the file is not at fault
    :raises SandboxUnavailable: when the child cannot be started safely
    """
    operation = _OPERATIONS.get(args[0])
    if answer_bytes is None:
        answer_bytes = (
            DEFAULT_ANSWER_BYTES if operation is None else operation.answer_bytes(args)
        )
    json_bytes = answer_bytes
    if operation is not None and operation.json_bytes is not None:
        json_bytes = min(json_bytes, operation.json_bytes(args))
    reading = get_settings().reading
    identity = _identity()
    cap = PROCESSES_PER_PAGE * reading.parallel_pages
    command = [
        *child_command(),
        "--memory-mb",
        str(reading.memory_mb),
        "--cpu-seconds",
        str(math.ceil(seconds)),
        *(["--processes", str(cap)] if identity else []),
        *args,
    ]
    collect_orphans()
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=child_environment(),
            cwd="/",
            start_new_session=True,
            **identity,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise SandboxUnavailable from error
    try:
        async with asyncio.timeout(seconds):
            stdout = await _exchange(process, data, answer_bytes)
    except TimeoutError:
        raise ReadTimedOut from None
    finally:
        # However the read ended. A child that timed out, was cancelled or
        # talked too much may be gone already while a process it started
        # holds the pipe open; one that answered may have left a process
        # running. The group goes, whatever the child's own state.
        _kill_group(process)
        await process.wait()
        collect_orphans()
    answer = _answer(process.returncode, stdout, json_bytes)
    if operation is not None and not operation.shaped(answer, args):
        raise ChildCrashed
    return answer


async def _feed(stdin: asyncio.StreamWriter, data: bytes) -> None:
    """Write the file to the child and close its stdin.

    :param stdin: the child's stdin
    :param data: the file's bytes
    """
    # A child may end without reading all of it; that is for its answer
    # to tell, as in ``Process.communicate``.
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        stdin.write(data)
        await stdin.drain()
    stdin.close()


async def _exchange(
    process: asyncio.subprocess.Process, data: bytes, limit: int
) -> bytearray:
    """Give the child the file and take its answer, as ``communicate`` would.

    Unlike ``communicate``, it reads no more than one byte past ``limit``,
    into one buffer that is not copied again.

    :param process: the child, started with pipes for stdin and stdout
    :param data: the file's bytes
    :param limit: the most the child may print
    :returns: everything the child printed, once it has ended
    :raises ChildCrashed: when the child prints more than ``limit``
    """
    assert process.stdin is not None and process.stdout is not None
    feeder = asyncio.create_task(_feed(process.stdin, data))
    try:
        printed = bytearray()
        while chunk := await process.stdout.read(
            min(_CHUNK_BYTES, limit + 1 - len(printed))
        ):
            printed += chunk
            if len(printed) > limit:
                raise ChildCrashed
        await feeder
        await process.wait()
    finally:
        feeder.cancel()
    return printed


def _answer(returncode: int | None, stdout: bytearray, json_bytes: int) -> dict:
    """Turn what the child left behind into its answer or a failure.

    The answer is one line of JSON. When it holds a ``png``, that is the
    length of the raw bytes after the line, which must be exactly that long;
    they replace it. Anything else after the line is a crash. JSON longer
    than it can be is a crash too, and is never parsed: the line before
    raw bytes may take :data:`ANSWER_SLACK`, an answer of JSON alone, with
    or without a line break at its end, ``json_bytes``.

    Raised outside any ``except`` block, so no failure carries the parse
    error, and with it the child's output, as its context.

    :param returncode: how the child ended
    :param stdout: everything it printed
    :param json_bytes: the most an answer without raw bytes may take
    :returns: its answer
    :raises ReadTimedOut: when it ran out of CPU time
    :raises OutOfProcesses: when it named that class: not a
        :class:`~reef.reading.ReadFailed`, so the file keeps no failure
    :raises ReadFailed: the class it named
    :raises ChildCrashed: for anything else that is not an answer
    """
    if returncode == -signal.SIGXCPU:
        raise ReadTimedOut
    if returncode != 0:
        raise ChildCrashed
    end = stdout.find(b"\n")
    rest = 0 if end < 0 else len(stdout) - end - 1
    json_end = len(stdout) if end < 0 else end
    # Only a PNG's header has bytes after it, and a header is short.
    if json_end > (ANSWER_SLACK if rest else json_bytes):
        raise ChildCrashed
    # A long JSON answer, such as ``parts``, has no newline: parsed in place.
    head = stdout if end < 0 else stdout[:end]
    try:
        answer = json.loads(head)
    except (ValueError, RecursionError):
        answer = None
    del head
    if not isinstance(answer, dict):
        raise ChildCrashed
    if "error" in answer:
        named = str(answer["error"])
        if named == OutOfProcesses.__name__:
            raise OutOfProcesses
        raise _FAILURES.get(named, ChildCrashed)
    # Raw bytes follow the line under one name: a PNG, or a joined PDF.
    name = next((key for key in ("png", "pdf") if key in answer), None)
    if name:
        if end < 0 or not _is_count(answer[name]) or answer[name] != rest:
            raise ChildCrashed
        with memoryview(stdout) as view:
            answer[name] = bytes(view[end + 1 :])
    elif rest:
        raise ChildCrashed
    return answer
