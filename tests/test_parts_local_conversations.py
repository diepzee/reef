"""Opt-in full local conversation acceptance, run through ``just test-py``."""

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest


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
