"""Opt-in full local conversation acceptance, run through ``just test-py``."""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest


@pytest.mark.skipif(
    not os.environ.get("REEF_PART_RESCORE_REPORT"),
    reason="Opt-in replay of a saved local conversation report",
)
def test_rescore_recorded_long_engram_conversations() -> None:
    """Apply corrected assertions to the original trace without rerunning a model."""
    from events import Session, ToolCall
    from score import load, score

    root = Path(__file__).resolve().parents[1]
    report = json.loads(Path(os.environ["REEF_PART_RESCORE_REPORT"]).read_text())
    scenarios = {
        item["id"]: item for item in load(root / "tests/conversations/scenarios.toml")
    }
    assert len(report["scenarios"]) == 4
    for item in report["scenarios"]:
        assert item["id"].startswith("long-engram-")
        session = Session(
            "recorded", [ToolCall(**call) for call in item["calls"]], [], item["answer"]
        )
        result = score(
            scenarios[item["id"]],
            session,
            {},
            files=False,
            file_text=False,
            seconds=item["seconds"],
            bearer=True,
        )
        assert result.verdict == "pass", (item["id"], result.reasons)


@pytest.mark.skipif(
    os.environ.get("REEF_PART_CONVERSATIONS") != "1",
    reason="Opt-in local Codex conversation run",
)
def test_full_local_conversations() -> None:
    """Run every scenario on the dedicated local copy, never localhost/reef."""
    from reef.config import DatabaseSettings

    root = Path(__file__).resolve().parents[1]
    only = os.environ.get("REEF_PART_CONVERSATIONS_ONLY", "").split()
    output = (
        root
        / "eval/dream/results"
        / ("rug158-conversations-focused" if only else "rug158-conversations")
    )
    output.mkdir(parents=True, exist_ok=True)
    temporary = output / "temporary"
    temporary.mkdir(exist_ok=True)
    dsn = urlunsplit(
        urlsplit(DatabaseSettings.model_fields["url"].default)._replace(
            path="/reef_dream_c"
        )
    )
    environment = {
        **os.environ,
        "DATABASE_URL": dsn,
        "TMPDIR": str(temporary),
        "REEF_EMBEDDING_URL": "",
        "REEF_RERANK_URL": "",
        "REEF_SEARCH_PARTS": "true",
    }
    environment.pop("REEF_SEED_DATABASE_URL", None)
    with (output / "run.log").open("w") as log:
        result = subprocess.run(
            [
                sys.executable,
                "scripts/conversations/run.py",
                "--target",
                "local",
                *(["--only", *only] if only else []),
            ],
            cwd=root,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    assert result.returncode == 0, (
        f"Conversation runner stopped; see {output / 'run.log'}"
    )
