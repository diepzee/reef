"""Show, or explicitly apply, the reviewed watch paths without touching other settings."""

import argparse
import json
import shlex
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "38815b4a-12b2-4615-bc88-28ed15747941"
ENVIRONMENT = "production"


def command() -> list[str]:
    """One Railway change set containing only the three watch-pattern fields."""
    config = json.loads((ROOT / "deploy/watch-paths.json").read_text())
    args = [
        "railway",
        "environment",
        "edit",
        "--project",
        PROJECT,
        "--environment",
        ENVIRONMENT,
    ]
    for service in config["services"]:
        args += [
            "--service-config",
            service,
            "build.watchPatterns",
            json.dumps(config["paths"]),
        ]
    return args + [
        "--message",
        "RUG-228: exclude native-only edits from server deployments",
        "--json",
    ]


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
        return
    # Do not log environment config: it contains credentials. The response is a
    # change-set receipt, not a readback. Read back only build.watchPatterns.
    subprocess.run(plan, check=True)


if __name__ == "__main__":
    main()
