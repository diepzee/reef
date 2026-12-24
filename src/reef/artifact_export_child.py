"""Render one bounded attachment, returning no source in errors."""

import json
import resource
import sys

from reef.artifact_exports import MAX_OUTPUT, MEMORY_MB, ExportRefused
from reef.reading.child import apply_limits


def peak_bytes() -> int:
    """Measure the most memory this process itself has held.

    On Linux ``ru_maxrss`` starts at what the parent held when it started this
    process, so a large server would be reported instead of the export.

    :returns: the peak resident memory in bytes
    """
    if sys.platform == "darwin":
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    with open("/proc/self/status") as status:
        line = next(line for line in status if line.startswith("VmHWM:"))
    return int(line.split()[1]) * 1024


def main() -> None:
    """Read bounded input, render it, and emit a small header and raw bytes."""
    apply_limits(MEMORY_MB, 17)
    data = b""
    try:
        payload = json.loads(sys.stdin.buffer.read(700_001))
        if payload.pop("limited_user"):
            apply_limits(MEMORY_MB, 17, processes=1)
        from reef.artifact_export_formats import render

        data = render(**payload)
        if len(data) > MAX_OUTPUT:
            raise ExportRefused("export_complex")
        header = {"length": len(data), "peak_bytes": peak_bytes()}
    except (MemoryError, RecursionError):
        header = {"error": "export_complex"}
        data = b""
    except ExportRefused as error:
        header = {"error": error.code}
        data = b""
    except Exception:  # noqa: BLE001 - never expose source or library error text
        header = {"error": "export_unavailable"}
        data = b""
    sys.stdout.buffer.write(json.dumps(header).encode() + b"\n" + data)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
