"""Frozen fictional topics experiment; bind its only database before Reef imports."""

import argparse
import fcntl
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import dream_scale as scale

DATABASE = "reef_topics_fiction_163"
DSN = f"postgresql://reef:reef@localhost:5433/{DATABASE}"
OUTPUT = Path.home() / ".reef-eval-private/topics-fiction/2026-12-15"
PROTOCOL = scale.ROOT / "eval/dream/topics/PROTOCOL.md"
SEED = 16320261215
LIMIT = 300
SESSIONS = 900
SECONDS = 4 * 3600


def configure() -> None:
    """Reject alternate connections before importing any product module."""
    for key in ("DATABASE_URL", "REEF_DATABASE_URL", "RIF_DATABASE_URL"):
        value = os.environ.get(key)
        if value:
            parsed = urlsplit(value)
            if (
                parsed.scheme not in {"postgres", "postgresql"}
                or parsed.hostname not in scale.LOCAL
                or parsed.port != 5433
                or parsed.path != "/" + DATABASE
                or parsed.username != "reef"
                or parsed.query
                or parsed.fragment
            ):
                raise scale.PilotError("Only the topics fiction database is allowed")
    if any(
        os.environ.get(k)
        for k in ("REEF_MIGRATION_DATABASE_URL", "RIF_MIGRATION_DATABASE_URL")
    ) or any(k.startswith("RAILWAY_") for k in os.environ):
        raise scale.PilotError("Deployment or migration overrides refused")
    os.environ["DATABASE_URL"] = os.environ.get("DATABASE_URL", DSN)
    os.environ["REEF_DATABASE_URL"] = os.environ["DATABASE_URL"]
    os.environ["REEF_DREAM_ENABLED"] = "0"
    os.environ["REEF_SEARCH_LOG"] = "0"
    os.environ["REEF_EMBEDDING_DAILY_CAP"] = "100000"
    os.environ["REEF_RERANK_PASSAGES"] = "1"
    os.environ["REEF_RERANK_PASSAGE_CHARS"] = "1000"
    os.environ["REEF_RERANK_SECONDS"] = "5"
    os.environ.pop("LOGFIRE_TOKEN", None)


def output_path(path: Path) -> Path:
    """Keep every text-bearing artifact in this task's approved directory."""
    resolved = path.expanduser().resolve()
    if resolved != OUTPUT.resolve():
        raise scale.PilotError("Use the fixed topics-fiction output directory")
    return resolved


def stop_reason(receipts: list[dict], count: int, elapsed: float) -> str | None:
    """Apply the frozen hard caps and trailing 100-session futility projection."""
    completed = len(receipts)
    if count >= LIMIT:
        return "count"
    if completed >= SESSIONS:
        return "sessions"
    if elapsed >= SECONDS:
        return "time"
    if completed >= 300 and completed % 50 == 0:
        window = receipts[-100:]
        before = receipts[-101]["count"] if completed > 100 else 0
        rate = (count - before) / len(window)
        seconds = sum(r["seconds"] for r in window) / len(window)
        capacity = min(SESSIONS - completed, (SECONDS - elapsed) / max(seconds, 0.001))
        if rate <= 0 or rate * capacity < LIMIT - count:
            return "creation_rate"
    return None


def manifest(output: Path) -> dict:
    """Require both a frozen script and a review bound to the exact draft."""
    script = scale.read(output / "script.json")
    review = scale.read(output / "script-review.json")
    if review.get("script_hash") != scale.digest(script) or not review.get(
        "observations"
    ):
        raise scale.PilotError("Read and review the drafted script before freezing")
    return {
        "script": scale.digest(script),
        "protocol": scale.digest(PROTOCOL.read_text()),
        "seed": SEED,
        "limits": {"engrams": LIMIT, "sessions": SESSIONS, "seconds": SECONDS},
        "model": "gpt-6-astra",
        "corrections": scale.digest(
            [
                {"file": p.name, "record": scale.read(p)}
                for p in sorted((output / "corrections").glob("*.json"))
            ]
        ),
    }


def main() -> None:
    """Select an isolated process role before importing its product adapter."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "generate", "serve", "measure"))
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--date")
    parser.add_argument("--session")
    parser.add_argument("--deadline", type=float)
    args = parser.parse_args()
    args.output = output_path(args.output)
    configure()
    import asyncio

    import topics_fixture_runtime as runtime

    if args.action == "serve":
        if not args.date or not args.session or not args.deadline:
            parser.error("serve requires date, session and deadline")
        runtime.serve(args)
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        with (args.output / "generation.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise scale.PilotError("Another topics process owns this run") from None
            asyncio.run(runtime.run(args))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 — no configuration values in diagnostics
        print(f"Topics run stopped: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1) from None
