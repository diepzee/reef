"""Shared-space pilot aggregates; never a per-person or per-space reading report."""

import asyncio
import csv
import sys
from collections.abc import Iterable, Mapping
from typing import TextIO

COLUMNS = (
    "week_utc",
    "unit",
    "stage",
    "complete",
    "reached",
    "denominator",
    "pending",
    "pct",
    "median_seconds",
    "evidence",
    "availability",
)


def write_report(rows: Iterable[Mapping], output: TextIO) -> None:
    """Unknown coverage and unsupported stages remain blank, never zero."""
    writer = csv.writer(output)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(
            [row.get("week" if key == "week_utc" else key) for key in COLUMNS]
        )


async def report() -> None:
    from reef.models import SharedNoteWeek

    rows = await SharedNoteWeek.raw("SELECT * FROM reef_shared_reuse_weeks()")
    write_report(rows, sys.stdout)


if __name__ == "__main__":
    asyncio.run(report())
