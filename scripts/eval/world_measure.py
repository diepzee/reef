"""Measure the loaded public eval world with process-only search settings.

Pass the exported recall sets on stdin. Output is one numeric report per run.
Warnings invalidate a run rather than silently measuring a fallback route.
No search is logged. No deployment variable is changed.
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

import asyncpg
import world_account

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import measure_recall

from reef.config import get_settings
from reef.db import DB


class WarningCounts(logging.Handler):
    """Count warning events without retaining or printing their messages."""

    def __init__(self) -> None:
        """Start with no warnings."""
        super().__init__(logging.WARNING)
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        """Count one warning without formatting its content.

        :param record: the discarded event
        """
        self.count += 1


async def run(questions: list[dict], repeats: int) -> None:
    """Run baseline and independent lifts, restoring all settings afterwards.

    :param questions: public questions with their original session boundaries
    :param repeats: measured repetitions per setting, after a warm-up
    :raises Refused: when the world is not ready or retrieval falls back
    """
    connection = await asyncpg.connect(get_settings().migration_dsn)
    try:
        async with connection.transaction(readonly=True):
            principal = await world_account.select_account(connection)
            inspection = await world_account.inspect_account(connection, principal, [])
    finally:
        await connection.close()
    if any(inspection.values()):
        raise world_account.Refused("test account is not idle and isolated")
    settings = get_settings()
    previous = (
        settings.search.priming,
        settings.search.spreading,
        settings.search.priming_lift,
        settings.search.spreading_lift,
        settings.reading.enabled,
    )
    warnings = WarningCounts()
    root = logging.getLogger()
    handlers = root.handlers[:]
    root.handlers = [warnings]
    await DB.start_connection_pool()
    try:
        ready = await world_account.status(principal)
        if (
            not ready["ready"]
            or not ready["embedding_enabled"]
            or ready["failed_jobs"]
            or (ready["engrams"], ready["files"]) != (250, 18)
        ):
            raise world_account.Refused("the complete world must be indexed first")
        settings.reading.enabled = True
        # Each round starts with baseline; reversing the lift order on odd
        # rounds helps reveal ordering and cache effects in elapsed times.
        variants = [(1, lift, 0.0) for lift in (0.3, 0.5, 1.0)] + [
            (2, 0.0, lift) for lift in (0.3, 0.5, 1.0)
        ]
        schedule = [(-1, 0, 0.0, 0.0)]
        for repeat in range(repeats):
            schedule.append((repeat, 0, 0.0, 0.0))
            for variant, priming, spreading in (
                variants if repeat % 2 == 0 else variants[::-1]
            ):
                schedule.append((repeat, variant, priming, spreading))
        for repeat, variant, priming, spreading in schedule:
            settings.search.priming = bool(priming)
            settings.search.spreading = bool(spreading)
            settings.search.priming_lift = priming
            settings.search.spreading_lift = spreading
            warnings.count = 0
            report = await measure_recall.measure(principal, questions)
            row: dict[str, Any] = {
                "repeat": repeat,
                "variant": variant,
                "priming_lift": priming,
                "spreading_lift": spreading,
                "warnings": warnings.count,
                **report,
            }
            print(json.dumps(row), flush=True)
            if warnings.count:
                raise world_account.Refused("retrieval warned; this run is invalid")
    finally:
        (
            settings.search.priming,
            settings.search.spreading,
            settings.search.priming_lift,
            settings.search.spreading_lift,
            settings.reading.enabled,
        ) = previous
        root.handlers = handlers
        await DB.close_connection_pool()


def main() -> None:
    """Read exported questions and print reports without sensitive exceptions."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    try:
        questions = measure_recall.parse_questions(sys.stdin.read())
        asyncio.run(run(questions, args.repeats))
    except Exception as error:  # noqa: BLE001 - never echo content in errors
        print(json.dumps({"error_type": type(error).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
