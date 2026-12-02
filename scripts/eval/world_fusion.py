"""Measure how merging the two rankings changes what search finds on the eval world.

Pass the exported recall sets on stdin. Each variant changes search settings
for this process only and restores them afterwards. No search is logged and
no deployment variable is changed. Output is one numeric line per variant:
per set, how many answers stand at place one and in the first five. A second
question of a session is counted in its own set, named ``<set>#2``, and is
searched by itself.

``--depth 5`` (the default) asks for five results, as ``recall`` does, so its
numbers compare with ``measure_recall.py``. ``--depth 50`` also counts the
first ten and fifty, to see how far down a missed answer stands. The two are
not the same search: replaced engrams step behind every current one in what
is returned, so the more results a search asks for, the further back they go.
"""

import argparse
import asyncio
import json
import logging
import statistics
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import asyncpg
import world_account
from world_measure import WarningCounts

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import measure_recall

from reef.access import Principal
from reef.config import get_settings
from reef.db import DB, transaction_scope
from reef.memory_settings import require_defaults
from reef.search import search_engrams

CUTS = (1, 5, 10, 50)
"""The places an answer is counted at."""

VARIANTS: list[tuple[str, dict[str, Any], bool]] = [
    ("baseline", {}, True),
    ("words_only", {}, False),
    ("meaning_only", {"search.semantic_weight": 1000.0, "search.sure_words": 0}, True),
    ("k_5", {"search.rrf_k": 5}, True),
    ("k_10", {"search.rrf_k": 10}, True),
    ("k_20", {"search.rrf_k": 20}, True),
    ("depth_10", {"search.fusion_depth": 10}, True),
    ("depth_20", {"search.fusion_depth": 20}, True),
    ("weight_4", {"search.semantic_weight": 4.0}, True),
    ("weight_8", {"search.semantic_weight": 8.0}, True),
    ("k_10_depth_20", {"search.rrf_k": 10, "search.fusion_depth": 20}, True),
    ("rerank_all", {"rerank.min_engrams": 0}, True),
    ("codes_first", {"search.codes_first": True}, True),
    ("codes_first_k_10", {"search.codes_first": True, "search.rrf_k": 10}, True),
    ("codes_first_k_5", {"search.codes_first": True, "search.rrf_k": 5}, True),
]
"""Each variant: its name, the settings it changes, and whether meaning is on."""


def tally(places: list[int | None], depth: int) -> dict[str, int]:
    """Count the answers found at each cut up to the depth searched.

    :param places: the place of the first right result of each question, or
        None when it is not among the results
    :param depth: how many results each search asked for
    :returns: the number asked and the number found within each cut
    """
    counts = {"asked": len(places)}
    for cut in (cut for cut in CUTS if cut <= depth):
        counts[f"at_{cut}"] = sum(
            1 for place in places if place is not None and place <= cut
        )
    return counts


@contextmanager
def changed(settings: Any, changes: dict[str, Any]) -> Iterator[None]:
    """Change settings for the length of a block, then put them back.

    :param settings: the process's settings
    :param changes: dotted names such as ``search.rrf_k`` and their values
    """
    before: list[tuple[Any, str, Any]] = []
    try:
        for name, value in changes.items():
            group, field = name.split(".")
            holder = getattr(settings, group)
            before.append((holder, field, getattr(holder, field)))
            setattr(holder, field, value)
        yield
    finally:
        for holder, field, value in reversed(before):
            setattr(holder, field, value)


async def places(
    principal: Principal, questions: list[dict], *, semantic: bool, depth: int
) -> tuple[dict[str, list[int | None]], float]:
    """Search every question by itself and note where its answer stands.

    :param principal: the test account
    :param questions: checked questions, single or in sessions
    :param semantic: whether search by meaning takes part
    :param depth: how many results each search asks for
    :returns: per set the place of each answer, and the median time in ms
    """
    found: dict[str, list[int | None]] = {}
    milliseconds: list[float] = []
    for item in questions:
        for index, question in enumerate(item.get("session", [item])):
            name = question.get("set", "none")
            if index:
                name = f"{name}#{index + 1}"
            expected = set(question["expected"])
            started = time.monotonic()
            async with transaction_scope():
                hits = await search_engrams(
                    principal,
                    question["text"],
                    limit=depth,
                    log=False,
                    semantic=semantic,
                )
            milliseconds.append((time.monotonic() - started) * 1000)
            found.setdefault(name, []).append(
                next(
                    (
                        place
                        for place, hit in enumerate(hits, 1)
                        if measure_recall.ref_of(hit) in expected
                    ),
                    None,
                )
            )
    return found, round(statistics.median(milliseconds), 1)


async def run(questions: list[dict], only: list[str], depth: int) -> None:
    """Measure each variant on the loaded world and print its numbers.

    :param questions: the public questions of the eval world
    :param only: the variants to run, or an empty list for all
    :param depth: how many results each search asks for
    :raises world_account.Refused: when the world is not loaded and indexed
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
        await require_defaults(principal)
        for name, changes, semantic in VARIANTS:
            if only and name not in only:
                continue
            warnings.count = 0
            with changed(settings, {"reading.enabled": True, **changes}):
                found, median = await places(
                    principal, questions, semantic=semantic, depth=depth
                )
            row = {
                "variant": name,
                "warnings": warnings.count,
                "median_ms": median,
                "depth": depth,
                "all": tally(
                    [place for group in found.values() for place in group], depth
                ),
                "sets": {
                    key: tally(group, depth) for key, group in sorted(found.items())
                },
            }
            print(json.dumps(row), flush=True)
    finally:
        root.handlers = handlers
        await DB.close_connection_pool()


def main() -> None:
    """Read exported questions and print numbers, never an exception's text."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("variants", nargs="*", help="the variants to run; all if none")
    parser.add_argument("--depth", type=int, choices=[5, 50], default=5)
    args = parser.parse_args()
    try:
        questions = measure_recall.parse_questions(sys.stdin.read())
        asyncio.run(run(questions, args.variants, args.depth))
    except Exception as error:  # noqa: BLE001 - never echo content in errors
        print(json.dumps({"error_type": type(error).__name__}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
