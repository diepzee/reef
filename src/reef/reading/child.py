"""The child process that parses one file: bytes in on stdin, JSON out on stdout.

Started by :func:`reef.reading.sandbox.run_child`, never by hand::

    python -I -B -m reef.reading.child --memory-mb N --cpu-seconds S \
        [--processes P] <op> ...

It caps itself before it reads a byte, reads the whole file from stdin, runs
one operation and prints one JSON object on one line. An answer that holds a
PNG gives its length as ``"png"``, and the PNG's raw bytes follow a newline:
no base64, so the worker holds the image once. A read that fails prints
``{"error": "<class>"}``, the class of a :class:`~reef.reading.ReadFailed`,
and nothing else. A process or thread that cannot start, because the
child's user has as many processes as it may, prints
``{"error": "OutOfProcesses"}``: not the file's fault, and the worker
treats it as its own (:class:`~reef.reading.OutOfProcesses`). Anything
unexpected ends the child without an answer; its traceback goes to stderr,
which the worker throws away.

Operations:

``parts <kind> <part_chars> <max_parts>``
    Read a file into parts of at most ``part_chars`` characters:
    ``{"parts": [...], "pages": N}``. At most ``max_parts`` parts are given.
    ``pages`` is the true number of parts for a text format. For Word, Excel
    and PowerPoint extraction stops once there are more than ``max_parts``,
    so ``pages`` is then ``max_parts + 1``: "more than ``max_parts``".
``survey <kind> <max_pages>``
    Count a PDF's pages or an image's frames: ``{"pages": N}``. A TIFF's
    count stops at ``max_pages + 1``, which means "more".
``page <number> <dpi> <page_chars>``
    One PDF page: ``{"text": ...}`` from its text layer, at most
    ``page_chars`` characters, or ``{"png": <length>, "dpi": N}`` and the
    PNG, rendered at ``dpi`` or at the lower resolution that fits.
``frame <number>``
    One image, or one frame of a TIFF, upright: ``{"png": <length>}`` and
    the PNG.
``thumb <kind> <side>``
    A small colour picture of a PDF's first page or of an image, at most
    ``side`` pixels on its longer side: ``{"png": <length>}`` and the PNG.
``ocr <tesseract> <languages> <dpi> <page_chars>``
    Read the PNG on stdin with Tesseract: ``{"text": ..., "confidence": ...}``.
``join <length> <length> ...``
    Join the PDFs on stdin, one after another and each as long as its
    ``length``, into one: ``{"pages": [...], "pdf": <length>}`` and the
    joined PDF's raw bytes, after a newline as a PNG's are.

Each operation imports only the libraries it needs. This process reads no
setting and no environment variable: it gets none.
"""

import argparse
import json
import resource
import sys
from collections.abc import Callable

from reef.reading import (
    FileKind,
    OutOfProcesses,
    ReadFailed,
    TooLarge,
    out_of_processes,
)

_OPEN_FILES = 64
"""Enough for a parser and the programs it runs, not for much else."""


def _cap(limit: int, value: int, *, slack: int = 0) -> None:
    """Set a resource limit, never above its current hard limit.

    :param limit: the resource, such as ``resource.RLIMIT_CPU``
    :param value: the new soft limit
    :param slack: how far the hard limit sits above the soft one
    """
    _, hard = resource.getrlimit(limit)
    if hard != resource.RLIM_INFINITY:
        value = min(value, hard)
        top = min(value + slack, hard)
    else:
        top = value + slack
    resource.setrlimit(limit, (value, top))


def apply_limits(
    memory_mb: int, cpu_seconds: int, processes: int | None = None
) -> None:
    """Cap this process before it touches a file.

    Memory is capped as address space, on Linux only: macOS does not
    enforce it. CPU time ends the process with ``SIGXCPU``, and one second
    later with ``SIGKILL`` if that signal is ignored. No core dump is
    written: it would hold the file.

    Processes are capped on Linux only, and only when a cap is given
    (``RLIMIT_NPROC``). Linux counts every process and thread of the real
    user, across the system, not this process's own. So the cap means
    something only when the child runs as ``reader``, and the sandbox gives
    one only then: as the worker's own user, the worker's processes would
    use it up. With it, code that a hostile file runs cannot fork without
    end, and a fork chain stops within the cap.

    :param memory_mb: the most address space, in MB
    :param cpu_seconds: the most CPU time, in seconds
    :param processes: the most processes and threads of this user, this one
        included; None sets no cap
    """
    if sys.platform.startswith("linux"):
        _cap(resource.RLIMIT_AS, memory_mb * 1024 * 1024)
        if processes is not None:
            _cap(resource.RLIMIT_NPROC, processes)
    _cap(resource.RLIMIT_CPU, cpu_seconds, slack=1)
    _cap(resource.RLIMIT_NOFILE, _OPEN_FILES)
    _cap(resource.RLIMIT_CORE, 0)


def _parts(data: bytes, operands: list[str]) -> dict:
    """Read a text format into parts.

    :param data: the file's bytes
    :param operands: the kind, the most characters in one part and the most
        parts to give
    :returns: ``{"parts": [...], "pages": N}``
    """
    from reef.reading.formats import text_parts

    kind, part_chars, max_parts = operands
    parts = text_parts(data, FileKind(kind), int(part_chars), int(max_parts))
    return {"parts": parts[: int(max_parts)], "pages": len(parts)}


def _survey(data: bytes, operands: list[str]) -> dict:
    """Count a PDF's pages or an image's frames.

    :param data: the file's bytes
    :param operands: the kind and the most pages that will be read
    :returns: ``{"pages": N}``
    """
    from reef.reading.pages import survey

    kind, max_pages = operands
    return {"pages": survey(data, FileKind(kind), int(max_pages))}


def _page(data: bytes, operands: list[str]) -> dict:
    """Read one PDF page, or render it.

    :param data: the file's bytes
    :param operands: the page number, the resolution and the most characters
    :returns: ``{"text": ...}``, or ``{"png": ..., "dpi": ...}`` with the
        PNG's bytes
    """
    from reef.reading.pages import pdf_page

    number, dpi, page_chars = operands
    return pdf_page(data, int(number), int(dpi), int(page_chars))


def _frame(data: bytes, operands: list[str]) -> dict:
    """Turn one image or TIFF frame into an upright PNG.

    :param data: the file's bytes
    :param operands: the frame number
    :returns: ``{"png": ...}``, the PNG's bytes
    """
    from reef.reading.pages import image_frame

    (number,) = operands
    return image_frame(data, int(number))


def _thumb(data: bytes, operands: list[str]) -> dict:
    """Make a small colour picture of a PDF's first page or of an image.

    :param data: the file's bytes
    :param operands: the kind and the most pixels on the longer side
    :returns: ``{"png": ...}``, the PNG's bytes
    """
    from reef.reading.pages import thumbnail

    kind, side = operands
    return thumbnail(data, FileKind(kind), int(side))


def _ocr(data: bytes, operands: list[str]) -> dict:
    """Read a scan page with Tesseract.

    :param data: the page, a PNG
    :param operands: Tesseract's path, the languages, the resolution and the
        most characters
    :returns: ``{"text": ..., "confidence": ...}``
    """
    from reef.reading.pages import ocr

    tesseract, languages, dpi, page_chars = operands
    return ocr(data, tesseract, languages, int(dpi), int(page_chars))


def _join(data: bytes, operands: list[str]) -> dict:
    """Join the PDFs on stdin into one.

    :param data: the parts' bytes, one after another
    :param operands: how many bytes each part takes, in order
    :returns: ``{"pages": [...], "pdf": ...}``, the joined PDF's bytes
    """
    from reef.reading.pages import join_pdfs

    return join_pdfs(data, [int(length) for length in operands])


_OPERATIONS: dict[str, Callable[[bytes, list[str]], dict]] = {
    "parts": _parts,
    "survey": _survey,
    "page": _page,
    "frame": _frame,
    "thumb": _thumb,
    "ocr": _ocr,
    "join": _join,
}


def _arguments(argv: list[str]) -> argparse.Namespace:
    """Read the command line.

    :param argv: the arguments after the program name
    :returns: the limits, the process cap if any, the operation and its
        operands
    """
    parser = argparse.ArgumentParser(prog="reef.reading.child", add_help=False)
    parser.add_argument("--memory-mb", type=int, required=True)
    parser.add_argument("--cpu-seconds", type=int, required=True)
    parser.add_argument("--processes", type=int)
    parser.add_argument("operation", choices=sorted(_OPERATIONS))
    parser.add_argument("operands", nargs=argparse.REMAINDER)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Cap this process, read the file from stdin, answer on stdout.

    :param argv: ``--memory-mb N --cpu-seconds S [--processes P] <op> ...``
    :returns: 0 once an answer is printed, a failure's class included
    :raises Exception: anything unexpected, so the child ends without an
        answer
    """
    arguments = _arguments(argv)
    apply_limits(arguments.memory_mb, arguments.cpu_seconds, arguments.processes)
    try:
        data = sys.stdin.buffer.read()
        answer = _OPERATIONS[arguments.operation](data, arguments.operands)
    except ReadFailed as failure:
        answer = {"error": type(failure).__name__}
    except MemoryError:
        answer = {"error": TooLarge.__name__}
    except Exception as error:
        # Such as a thread an import starts, or Tesseract's fork.
        if not out_of_processes(error):
            raise
        answer = {"error": OutOfProcesses.__name__}
    # An answer holds raw bytes under at most one of these names.
    name = next(
        (key for key in ("png", "pdf") if isinstance(answer.get(key), bytes)), None
    )
    raw = answer[name] if name else None
    if name:
        answer[name] = len(raw)
    output = json.dumps(answer, ensure_ascii=False).encode("utf-8", "replace")
    sys.stdout.buffer.write(output)
    if name:
        sys.stdout.buffer.write(b"\n")
        sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
