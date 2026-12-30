"""Print 12 UTC signup cohorts and entry hints; only aggregates leave Postgres."""

import argparse
import asyncio
import csv
import sys
from collections.abc import Iterable, Mapping
from typing import TextIO

COLUMNS = (
    "week_utc",
    "entry",
    "complete",
    "stage",
    "starts",
    "verified_users",
    "matured_starts",
    "pending_starts",
    "reached",
    "denominator",
    "pct",
    "median_seconds",
    "evidence",
    "availability",
)


def write_report(rows: Iterable[Mapping], output: TextIO) -> None:
    """Keep unavailable counts blank, distinct from observed zeroes."""
    writer = csv.writer(output)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(
            [row.get("week" if key == "week_utc" else key) for key in COLUMNS]
        )


async def report(*, by_entry: bool = True) -> None:
    """Show incomplete windows and explicit evidence separately from proxies."""
    from reef.models import Onboarding

    rows = await Onboarding.raw("SELECT * FROM reef_onboarding_weeks({})", by_entry)
    write_report(rows, sys.stdout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-only", action="store_true", help="Omit entry breakdown")
    parser.add_argument(
        "--shared",
        action="store_true",
        help="Report the separate shared-space pilot units and 28-day recipient windows",
    )
    args = parser.parse_args()
    if args.shared:
        from shared_reuse_report import report as shared_report

        asyncio.run(shared_report())
    else:
        asyncio.run(report(by_entry=not args.all_only))
