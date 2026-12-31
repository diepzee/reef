"""Release metadata, collision checks and the bounded 3.16.0 recovery.

Uses only git, gh and the Python standard library. `recover` is read-only;
`cut` is reserved for the gated tag job in ci.yml.
"""

import argparse
import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path

TARGET = "77f6a7ac63b0f3c58a1d435c6f51e37ef516cc32"
VERSION = "3.16.0"
BASE = "fd79e6ed8ff568a885ab592418b97fbaeda20c33"
RUN = 52981189598
REPOSITORY = "diepzee/reef"


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def git(*args):
    return command("git", *args)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def metadata(target):
    require(re.fullmatch(r"[0-9a-f]{40}", target), "Target must be a full commit SHA")
    require(
        git("rev-parse", f"{target}^{{commit}}") == target, "Target is not a commit"
    )
    subject = git("show", "-s", "--format=%s", target)
    match = re.fullmatch(r"chore\(release\): (\d+\.\d+\.\d+)(?: \(#\d+\))?", subject)
    require(match, "Target does not have a release subject")
    version = match[1]
    body = git("show", "-s", "--format=%b", target)
    parents = git("show", "-s", "--format=%P", target).split()
    trailers = re.findall(r"^Release-base: (.*)$", body, re.MULTILINE)
    require(
        len(parents) == 1 and trailers == parents,
        "Require one matching Release-base trailer and one parent",
    )
    for path in ("pyproject.toml", "clients/python/pyproject.toml"):
        data = tomllib.loads(git("show", f"{target}:{path}"))
        require(data["project"]["version"] == version, f"Version mismatch: {path}")
    for path in (
        "clients/ts/package.json",
        "server.json",
        "plugins/reef/.claude-plugin/plugin.json",
    ):
        data = json.loads(git("show", f"{target}:{path}"))
        require(data["version"] == version, f"Version mismatch: {path}")
    marketplace = json.loads(git("show", f"{target}:.claude-plugin/marketplace.json"))
    reef = [p for p in marketplace["plugins"] if p["name"] == "reef"]
    require(
        len(reef) == 1 and reef[0]["version"] == version, "Marketplace version mismatch"
    )
    notes = "\n".join(
        line
        for line in body.splitlines()
        if not line.startswith(("Co-authored-by:", "Release-base:"))
    )
    return version, parents[0], notes


def api(endpoint, missing_ok=False):
    result = subprocess.run(
        ["gh", "api", "--include", endpoint],
        text=True,
        capture_output=True,
        check=False,
    )
    # Only an actual HTTP 404 means absence. Authentication/network failures
    # must never become permission to create a tag or release.
    raw = result.stdout.replace("\r\n", "\n")
    header, separator, body = raw.partition("\n\n")
    status = re.match(r"HTTP/\S+ (\d+)", header)
    if result.returncode:
        if missing_ok and status and status[1] == "404":
            return None
        raise ValueError(f"GitHub API request failed: {endpoint}")
    require(separator and status and status[1] == "200", "Unexpected API response")
    return json.loads(body)


def tag_target(version):
    ref = f"refs/tags/v{version}"
    lines = git("ls-remote", "--tags", "origin", ref, f"{ref}^{{}}")
    refs = dict(line.split()[::-1] for line in lines.splitlines())
    return refs.get(f"{ref}^{{}}", refs.get(ref))


def publication_state(target, version):
    tagged = tag_target(version)
    require(
        tagged is None or tagged == target,
        "Existing remote tag points at another commit; refusing to retag",
    )
    release = api(f"repos/{REPOSITORY}/releases/tags/v{version}", missing_ok=True)
    if release is not None:
        require(tagged == target, "Existing release has no matching target tag")
        require(
            release["tag_name"] == f"v{version}"
            and not release["draft"]
            and not release["prerelease"],
            "Existing release is not the expected published stable release",
        )
    return tagged, release


def verify_run(run, jobs):
    expected = {
        "id": RUN,
        "head_sha": TARGET,
        "path": ".github/workflows/ci.yml",
        "event": "push",
        "head_branch": "main",
        "status": "completed",
        "conclusion": "success",
    }
    require(
        all(run.get(k) == v for k, v in expected.items()),
        "Recovery requires successful exact-target push/main CI",
    )
    require(
        run.get("repository", {}).get("full_name") == REPOSITORY, "Wrong CI repository"
    )
    expected_jobs = {
        "Select affected checks": "success",
        "Backend (pytest + ruff)": "success",
        "Frontend (bun test + tsc + build)": "success",
        "Image (docker build)": "success",
        "Viewer and sharing (Playwright in Chromium, Firefox, WebKit)": "success",
        "iOS (package, app and extension)": "success",
        "Required checks": "success",
        "Release dry run": "skipped",
        "🔖 Release": "skipped",
        "📦 Publish changed clients": "skipped",
    }
    actual = {j["name"]: j["conclusion"] for j in jobs["jobs"]}
    require(
        jobs["total_count"] == len(expected_jobs) == len(jobs["jobs"]),
        "Unexpected or truncated CI jobs",
    )
    require(
        actual == expected_jobs,
        "Recovery CI gates do not match the reviewed successful run",
    )


def recovery_target():
    require(
        os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch",
        "Recovery is manual only",
    )
    require(os.environ.get("GITHUB_REF") == "refs/heads/main", "Recovery is main-only")
    require(
        os.environ.get("GITHUB_REPOSITORY") == REPOSITORY,
        "Recovery is repository-bound",
    )
    require(
        os.environ.get("RECOVER_RELEASE") == VERSION,
        "Only 3.16.0 is authorized for recovery",
    )
    version, parent, _ = metadata(TARGET)
    require(version == VERSION and parent == BASE, "Recovery release metadata changed")
    require(
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", TARGET, "origin/main"], check=False
        ).returncode
        == 0,
        "Recovery target is not an ancestor of main",
    )
    # This recovery intentionally cannot resume changed-client publication.
    previous = git("describe", "--tags", "--abbrev=0", f"{TARGET}^")
    require(previous == "v3.15.0", "Unexpected previous release")
    subjects = git("log", "--format=%s", f"{previous}..{TARGET}").splitlines()
    require(
        sum(s.startswith("chore(release):") for s in subjects) == 1,
        "Invalid client comparison range",
    )
    require(
        not git(
            "diff",
            "--name-only",
            previous,
            f"{TARGET}^",
            "--",
            "clients/python",
            "clients/ts",
        ),
        "Changed clients require a separately reviewed recovery",
    )
    return TARGET


def recover():
    target = recovery_target()
    verify_run(
        api(f"repos/{REPOSITORY}/actions/runs/{RUN}"),
        api(f"repos/{REPOSITORY}/actions/runs/{RUN}/jobs?per_page=100"),
    )
    publication_state(target, VERSION)
    print(f"Verified exact target {target}; python=false; ts=false (no client changes)")
    output(commit=target, version=VERSION, python="false", ts="false")


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        stream.writelines(f"{key}={value}\n" for key, value in values.items())


def cut(target):
    require(
        git("rev-parse", "HEAD") == target,
        "Checkout is not the immutable release target",
    )
    require(os.environ.get("GITHUB_REF") == "refs/heads/main", "Tagging is main-only")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY, "Wrong repository")
    event = os.environ.get("GITHUB_EVENT_NAME")
    if event == "workflow_dispatch":
        require(target == recovery_target(), "Wrong recovery target")
    else:
        require(
            event == "push" and target == os.environ.get("GITHUB_SHA"),
            "Automatic release must use the tested push commit",
        )
    version, _, notes = metadata(target)
    tagged, release = publication_state(target, version)
    output(version=version, commit=target)
    if release is not None:
        print(f"v{version} already published at the verified target; no registry retry")
        output(published="false")
        return
    if tagged is None:
        # Push the explicit SHA directly: never use or overwrite a local tag.
        command("git", "push", "origin", f"{target}:refs/tags/v{version}")
    require(tag_target(version) == target, "Tag changed before release creation")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "notes.md"
        path.write_text(notes + "\n")
        command(
            "gh",
            "release",
            "create",
            f"v{version}",
            "--repo",
            REPOSITORY,
            "--verify-tag",
            "--title",
            f"v{version}",
            "--notes-file",
            str(path),
        )
    output(published="true")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("recover", "cut"))
    parser.add_argument("--target")
    args = parser.parse_args()
    try:
        if args.action == "recover":
            recover()
        else:
            cut(args.target or "")
    except (ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Release refused: {error}") from error
