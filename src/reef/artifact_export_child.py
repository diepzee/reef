"""Render one bounded attachment, returning no source in errors."""

import json
import resource
import sys

from reef.artifact_exports import MAX_OUTPUT, MEMORY_MB, ExportRefused
from reef.reading.child import apply_limits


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
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        header = {
            "length": len(data),
            "peak_bytes": peak if sys.platform == "darwin" else peak * 1024,
        }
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
