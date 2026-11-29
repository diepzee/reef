"""Load the benchmark into the local database, as the eval person's engrams.

Run as: ``python scripts/eval/seed.py [--questions N] [--write-slice PATH]``

With ``--test-account`` it loads the small slice kept in the repository
into a separate local person, ``test@reef.local``, for trying things by hand.
Nothing is downloaded.

With ``--private`` it loads your own export instead, as a second local
person. See "The private set" in the README. An export of the eval world
(``world.py export``, with its format marker) loads as a person of its own,
``world-<digest 12>@reef.local``, through ``world_load.load_export``.

Never in production: see :func:`evalkit.refuse_unless_local`.
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import evalkit
import world_load

from reef.config import get_settings
from reef.db import DB

DEFAULT_QUESTIONS = 100

#: The slice kept in the repository: a few questions of each type, each with
#: its evidence and a couple of sessions without, so it stays small.
SLICE_PER_KIND = 4
SLICE_DISTRACTORS = 2


def superuser_dsn(app_dsn: str) -> str:
    """Return the connection string that creates the eval person.

    Defaults to the superuser the local ``docker-compose.yml`` creates, on
    the same database as the app. Override with ``REEF_SEED_DATABASE_URL``.

    :param app_dsn: the app's own connection string
    :returns: a connection string for the superuser
    """
    override = os.environ.get("REEF_SEED_DATABASE_URL")
    if override:
        return override
    parts = urlsplit(app_dsn)
    host = parts.hostname or "localhost"
    port = f":{parts.port}" if parts.port else ""
    return urlunsplit(parts._replace(netloc=f"postgres:postgres@{host}{port}"))


def _progress(done: int, total: int) -> None:
    """Print how far the seeding is.

    :param done: engrams written so far
    :param total: engrams to write
    """
    print(f"\r  {done}/{total} engrams", end="", flush=True)


async def seed(count: int | None) -> None:
    """Create the eval person and load the chosen questions' sessions.

    :param count: how many questions to load, or None for all
    """
    app_dsn = get_settings().dsn
    seed_dsn = superuser_dsn(app_dsn)
    evalkit.refuse_unless_local(app_dsn, seed_dsn)
    chosen = evalkit.choose(evalkit.load_benchmark(), count)
    eval_set = evalkit.convert(chosen)
    print(f"{len(eval_set.questions)} questions, {len(eval_set.pages)} engrams")
    await DB.start_connection_pool()
    try:
        principal = await evalkit.ensure_eval_person(seed_dsn)
        written = await evalkit.seed_engrams(
            principal, eval_set.pages, progress=_progress
        )
    finally:
        await DB.close_connection_pool()
    print(
        f"\nwrote {written} engrams; {len(eval_set.pages) - written} were there already"
    )


async def seed_test_account() -> None:
    """Load the repository's slice as the test person's engrams.

    The slice is 80 made-up conversations with 24 questions whose answers
    are known. It needs no download, so this works on a fresh checkout.
    """
    app_dsn = get_settings().dsn
    seed_dsn = superuser_dsn(app_dsn)
    evalkit.refuse_unless_local(app_dsn, seed_dsn)
    eval_set = evalkit.EvalSet.from_json(evalkit.SLICE_FILE.read_text())
    await DB.start_connection_pool()
    try:
        principal = await evalkit.ensure_eval_person(
            seed_dsn, evalkit.TEST_EMAIL, "Test"
        )
        written = await evalkit.seed_engrams(principal, eval_set.pages, tag="test")
    finally:
        await DB.close_connection_pool()
    print(
        f"{evalkit.TEST_EMAIL}: wrote {written} engrams; "
        f"{len(eval_set.pages) - written} were there already"
    )
    print(f"Open it with: just dev {evalkit.TEST_EMAIL}")


async def seed_private(export_path: Path) -> None:
    """Load your own export as the private eval person's engrams.

    :param export_path: the JSON export downloaded from the site
    :raises FileNotFoundError: if the export is not there
    """
    app_dsn = get_settings().dsn
    seed_dsn = superuser_dsn(app_dsn)
    evalkit.refuse_unless_local(app_dsn, seed_dsn)
    if not export_path.exists():
        raise FileNotFoundError(
            f"{export_path} is missing. Export your engrams as JSON on the site "
            "and save the file there."
        )
    export = json.loads(export_path.read_text())
    if world_load.is_world_export(export):
        await seed_world(seed_dsn, export)
        return
    engrams = evalkit.private_engrams(export)
    print(f"{len(engrams)} engrams in the export")
    await DB.start_connection_pool()
    try:
        principal = await evalkit.ensure_eval_person(
            seed_dsn, evalkit.PRIVATE_EMAIL, "Private eval"
        )
        written = await evalkit.seed_engrams(
            principal, engrams, progress=_progress, tag="private"
        )
    finally:
        await DB.close_connection_pool()
    print(f"\nwrote {written} engrams; {len(engrams) - written} were there already")


async def seed_world(seed_dsn: str, export: dict) -> None:
    """Load the eval world's export as a local person of its own.

    The export is checked before anything is written. The person is
    ``world-<digest 12>@reef.local``, with a personal space and the shared
    space ``gezin``. A world loaded before is not written again; other
    content where it would write stops the load. See ``eval/world/README.md``.

    :param seed_dsn: a connection string for the local superuser
    :param export: the parsed ``export.json`` of ``world.py export``
    :raises SystemExit: when the export cannot be loaded; nothing is written
    """
    problems = world_load.export_problems(export)
    if problems:
        raise SystemExit("the world export cannot be loaded:\n" + "\n".join(problems))
    email = world_load.world_email(export["digest"])
    await DB.start_connection_pool()
    try:
        principal = await evalkit.ensure_eval_person(seed_dsn, email, "Eval world")
        for space in export["spaces"]:
            if space["alias"] != "personal":
                await world_load.ensure_shared_space(principal, space["alias"])
        loaded = await world_load.load_export(principal, export)
    finally:
        await DB.close_connection_pool()
    print(f"{email}: wrote {loaded.engrams} engrams and {loaded.files} files")
    print(
        "Measure with: python scripts/measure_recall.py "
        f"--email {email} --file-text on < questions.json"
    )


def _evidence_size(record: dict) -> int:
    """Count the characters in a question's evidence sessions.

    :param record: one question as the benchmark file holds it
    :returns: the total length of its evidence
    """
    return sum(
        len(turn["content"])
        for session_id, session in zip(
            record["haystack_session_ids"], record["haystack_sessions"], strict=True
        )
        if session_id in record["answer_session_ids"]
        for turn in session
    )


def write_slice(path: Path) -> None:
    """Write the small slice that the test suite runs.

    Takes the same number of questions of each type, and of each type the
    ones with the least evidence text, so the file stays small. That makes
    the slice easier than the benchmark. It is there to catch a regression,
    not to measure quality.

    :param path: where to write it
    """
    by_kind: dict[str, list[dict]] = {}
    for record in evalkit.choose(evalkit.load_benchmark(), None):
        by_kind.setdefault(record["question_type"], []).append(record)
    chosen = [
        record
        for kind in sorted(by_kind)
        for record in sorted(
            by_kind[kind], key=lambda r: (_evidence_size(r), r["question_id"])
        )[:SLICE_PER_KIND]
    ]
    eval_set = evalkit.convert(chosen, distractors=SLICE_DISTRACTORS)
    path.write_text(eval_set.to_json() + "\n")
    print(f"{path}: {len(eval_set.questions)} questions, {len(eval_set.pages)} engrams")


def main() -> None:
    """Parse the command line and run."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--questions",
        default=str(DEFAULT_QUESTIONS),
        help=f"how many questions to load, or 'all' (default {DEFAULT_QUESTIONS})",
    )
    parser.add_argument(
        "--write-slice", type=Path, help="write the test slice and stop"
    )
    parser.add_argument(
        "--private",
        nargs="?",
        type=Path,
        const=evalkit.PRIVATE_EXPORT,
        help=f"load your own JSON export instead (default {evalkit.PRIVATE_EXPORT})",
    )
    parser.add_argument(
        "--test-account",
        action="store_true",
        help="load the repository's slice as test@reef.local and stop",
    )
    args = parser.parse_args()
    if args.test_account:
        try:
            asyncio.run(seed_test_account())
        except evalkit.NotLocal as error:
            sys.exit(str(error))
        return
    if args.write_slice:
        write_slice(args.write_slice)
        return
    count = None if args.questions == "all" else int(args.questions)
    try:
        asyncio.run(seed_private(args.private) if args.private else seed(count))
    except (evalkit.NotLocal, FileNotFoundError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
