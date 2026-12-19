"""Print weekly signup cohorts in UTC. No personal data leaves Postgres."""

import asyncio
import csv
import sys
from datetime import UTC, datetime, timedelta

from reef.models import Onboarding


async def report() -> None:
    """Mark cohorts provisional until the last start has had two weeks."""
    rows = await Onboarding.raw("SELECT * FROM reef_onboarding_weeks()")
    writer = csv.writer(sys.stdout)
    writer.writerow(
        ("week_utc", "complete", "stage", "starts", "reached", "pct", "median_seconds")
    )
    today = datetime.now(UTC).date()
    for row in rows:
        week = row["week"]
        complete = today >= week + timedelta(weeks=3)
        writer.writerow(
            (
                week,
                complete,
                row["stage"],
                row["starts"],
                row["reached"],
                row["pct"],
                row["median_seconds"],
            )
        )


if __name__ == "__main__":
    asyncio.run(report())
