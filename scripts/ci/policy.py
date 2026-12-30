"""Dependency-aware CI selection and a gate that fails closed. Standard library only."""

import argparse
import json
import os
import subprocess
from pathlib import Path

CHECKS = ("backend", "frontend", "viewer", "image", "ios", "release-dry-run")
ALL = set(CHECKS) - {"release-dry-run"}
WEB = {"backend", "frontend", "viewer", "image"}
SERVER = {"backend", "image"}


def select(paths: list[str], event: str) -> dict[str, bool]:
    """Unknown paths deliberately run all checks; additions and deletions count alike."""
    chosen: set[str] = set()
    for path in paths:
        if (
            path.startswith((".github/", "scripts/ci/", "contracts/"))
            or path == "Justfile"
        ):
            chosen |= ALL
        elif path.startswith("apps/ios/"):
            chosen.add("ios")
        elif path.startswith("frontend/"):
            # Python tests also assert web/API and bundled-resource contracts.
            chosen |= WEB
        elif path.startswith(("content/", "site/publications")) or path == (
            "scripts/build_publications.py"
        ):
            # Pytest checks generated output and real static routes; Playwright
            # checks the rendered pages, including CSS/JS-only changes.
            chosen |= WEB
        elif path.startswith(
            (
                "src/",
                "tests/",
                "docker/",
                "scripts/",
                "clients/python/",
                "site/",
                "spike/",
            )
        ):
            chosen |= SERVER
        elif path.startswith("clients/ts/"):
            # The backend job builds/tests Node and compares both CLIs.
            chosen.add("backend")
        elif path in {
            "Dockerfile",
            ".dockerignore",
            "pyproject.toml",
            "uv.lock",
            "piccolo_conf.py",
            "README.md",
            "LICENSE",
            "docker-compose.yml",
        } or path.startswith("deploy/"):
            chosen |= SERVER
        elif path.startswith("docs/"):
            # Several backend tests check documentation examples and claims.
            chosen.add("backend")
        elif path.startswith("changes/"):
            pass  # The separate, always-triggered changelog workflow validates these.
        else:
            chosen |= ALL
    if event == "pull_request":
        chosen.add("release-dry-run")
    return {name: name in chosen for name in CHECKS}


def changed_paths(base: str, head: str, event: str) -> list[str]:
    """Use the full git diff, with neither API pagination nor path-count truncation."""
    if not base or set(base) == {"0"}:
        return ["<unknown-base>"]
    try:
        if event == "pull_request":
            base = subprocess.check_output(
                ["git", "merge-base", base, head], text=True
            ).strip()
        raw = subprocess.check_output(
            ["git", "diff", "--no-renames", "--name-only", "-z", base, head, "--"]
        )
    except subprocess.CalledProcessError:
        return ["<unknown-base>"]
    return [
        path.decode("utf-8", errors="surrogateescape")
        for path in raw.split(b"\0")
        if path
    ]


def gate(needs: dict) -> list[str]:
    """Required jobs must succeed. Missing, cancelled and unexpectedly skipped jobs fail."""
    route = needs.get("changes", {})
    if route.get("result") != "success":
        return ["CI selection did not succeed"]
    try:
        expected = json.loads(route["outputs"]["expected"])
        if (
            not isinstance(expected, dict)
            or set(expected) != set(CHECKS)
            or any(type(v) is not bool for v in expected.values())
        ):
            raise ValueError("Invalid selection")
    except (KeyError, TypeError, ValueError):
        return ["CI selection is missing or malformed"]
    failures = []
    for name in CHECKS:
        result = needs.get(name, {}).get("result", "missing")
        allowed = {"success"} if expected[name] else {"success", "skipped"}
        if result not in allowed:
            failures.append(
                f"{name}: expected {'success' if expected[name] else 'success or skipped'}, got {result}"
            )
    return failures


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("select", "gate"))
    args = parser.parse_args()
    if args.command == "gate":
        failures = gate(json.loads(os.environ["CI_NEEDS"]))
        for failure in failures:
            print(f"::error::{failure}")
        if failures:
            raise SystemExit(1)
        print("All expected checks succeeded.")
        return
    event = os.environ["CI_EVENT"]
    paths = changed_paths(os.environ.get("CI_BASE", ""), os.environ["CI_HEAD"], event)
    chosen = select(paths, event)
    print(json.dumps({"changed_files": len(paths), "expected": chosen}, indent=2))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        output.writelines(
            f"{name}={str(run).lower()}\n" for name, run in chosen.items()
        )
        output.write(f"expected={json.dumps(chosen, separators=(',', ':'))}\n")


if __name__ == "__main__":
    main()
