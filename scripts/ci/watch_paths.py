"""Show, or explicitly apply, the reviewed watch paths without touching other settings."""

import argparse
import json
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "38815b4a-12b2-4615-bc88-28ed15747941"
ENVIRONMENT = "production"
SERVICE_IDS = {
    "reef-app": "61c4dcc2-08d8-4c67-9d7b-1a1b42d71969",
    "reef-worker": "dedab0df-a6aa-4602-892d-1df4f1bfcb31",
    "reef-backup": "e7b27205-782f-4c88-b4cf-d1faa0e01f4c",
}


def command() -> list[str]:
    """One Railway change set containing only the three watch-pattern fields."""
    args = [
        "railway",
        "environment",
        "edit",
        "--project",
        PROJECT,
        "--environment",
        ENVIRONMENT,
    ]
    return args + [
        "--message",
        "RUG-228: exclude native-only edits from server deployments",
        "--json",
    ]


def payload() -> dict:
    """Use explicit stdin: Railway ignores CLI flags with non-terminal stdin."""
    config = json.loads((ROOT / "deploy/watch-paths.json").read_text())
    return {
        "services": {
            SERVICE_IDS[name]: {"build": {"watchPatterns": config["paths"]}}
            for name in config["services"]
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply after merge approval; may trigger a config deployment",
    )
    args = parser.parse_args()
    plan = command()
    if not args.apply:
        print(shlex.join(plan))
        print("JSON supplied on stdin:")
        print(json.dumps(payload(), indent=2))
        return
    # Do not log environment config: it contains credentials. The response is a
    # change-set receipt, not a readback. Read back only build.watchPatterns.
    subprocess.run(plan, input=json.dumps(payload()), text=True, check=True)


if __name__ == "__main__":
    main()
