"""Exercise actual workflow predicates and release checks without remote writes."""

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import release

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/ci.yml"


def condition(job, context, *, cancelled=False, ancestors_succeeded=False):
    """Evaluate this workflow's small predicate subset, including implicit success.

    This is not a general Actions emulator; the expression comes directly from
    ci.yml, so deleting its status function reproduces the skipped-ancestor bug.
    """
    block = WORKFLOW.read_text().split(f"\n  {job}:\n", 1)[1]
    lines = block.splitlines()
    line = next(i for i, value in enumerate(lines) if value.startswith("    if: "))
    expression = lines[line].split("if: ", 1)[1]
    if expression == ">-":
        expression = " ".join(
            value.strip()
            for value in lines[
                line + 1 : next(
                    i
                    for i in range(line + 1, len(lines))
                    if not lines[i].startswith("      ")
                )
            ]
        )
    expression = expression.removeprefix("${{").removesuffix("}}").strip()
    if (
        not re.search(r"\b(always|cancelled|success|failure)\(", expression)
        and not ancestors_succeeded
    ):
        return False
    expression = (
        re.sub(r"!(?!=)", " not ", expression)
        .replace("&&", " and ")
        .replace("||", " or ")
    )
    return eval(
        expression.strip(),
        {"__builtins__": {}},
        dict(
            context,
            cancelled=lambda: cancelled,
            always=lambda: True,
            startsWith=lambda text, prefix: text.startswith(prefix),
        ),
    )


def context(
    event="push",
    required="success",
    recovery="skipped",
    tag="success",
    published="true",
    ref="refs/heads/main",
    subject="chore(release): 3.16.0 (#425)",
):
    return {
        "github": NS(
            event_name=event, ref=ref, event=NS(head_commit=NS(message=subject))
        ),
        "inputs": NS(recover_release="3.16.0"),
        "needs": NS(
            required=NS(result=required),
            recovery=NS(result=recovery),
            tag=NS(result=tag, outputs=NS(published=published)),
        ),
    }


class WorkflowTests(unittest.TestCase):
    def test_push_release_runs_with_skipped_optional_ancestors(self):
        self.assertTrue(condition("tag", context()))
        self.assertTrue(condition("publish", context()))

    def test_failed_cancelled_or_skipped_required_gate_cannot_tag(self):
        for result in ("failure", "cancelled", "skipped", ""):
            with self.subTest(result=result):
                self.assertFalse(condition("tag", context(required=result)))

    def test_publish_requires_success_and_new_publication(self):
        for result in ("failure", "cancelled", "skipped", ""):
            self.assertFalse(condition("publish", context(tag=result)))
        for published in ("false", ""):
            self.assertFalse(condition("publish", context(published=published)))

    def test_cancellation_vetoes_successful_gates(self):
        for job in ("tag", "publish"):
            self.assertFalse(condition(job, context(), cancelled=True))
        self.assertFalse(
            condition(
                "tag",
                context(
                    event="workflow_dispatch", required="skipped", recovery="success"
                ),
                cancelled=True,
            )
        )

    def test_original_event_ref_subject_guards(self):
        for values in (
            {"event": "pull_request"},
            {"ref": "refs/heads/feature"},
            {"subject": "fix: unrelated"},
        ):
            self.assertFalse(condition("tag", context(**values)))

    def test_manual_recovery_requires_its_own_successful_gate(self):
        self.assertTrue(
            condition(
                "tag",
                context(
                    event="workflow_dispatch", required="skipped", recovery="success"
                ),
            )
        )
        for result in ("failure", "cancelled", "skipped", ""):
            self.assertFalse(
                condition("tag", context(event="workflow_dispatch", recovery=result))
            )
        self.assertFalse(
            condition(
                "recovery",
                context(event="workflow_dispatch", ref="refs/heads/feature"),
                ancestors_succeeded=True,
            )
        )
        self.assertFalse(condition("required", context(event="workflow_dispatch")))
        self.assertFalse(
            condition(
                "changes", context(event="workflow_dispatch"), ancestors_succeeded=True
            )
        )


class ReleaseFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.old = Path.cwd()
        self.addCleanup(os.chdir, self.old)
        os.chdir(self.directory.name)
        release.git("init", "-q")
        release.git("config", "user.name", "Synthetic test")
        release.git("config", "user.email", "test@example.invalid")
        self.write_manifests("3.15.0")
        release.git("add", ".")
        release.git("commit", "-qm", "Initial synthetic release")
        self.base = release.git("rev-parse", "HEAD")
        release.git("tag", "v3.15.0")
        self.write_manifests("3.16.0")
        release.git("add", ".")
        self.commit()
        self.target = release.git("rev-parse", "HEAD")
        release.git("update-ref", "refs/remotes/origin/main", self.target)
        subprocess.run(["git", "init", "--bare", "-q", "remote.git"], check=True)
        release.git("remote", "add", "origin", str(Path.cwd() / "remote.git"))
        self.env = {
            "GITHUB_OUTPUT": str(Path.cwd() / "outputs"),
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_REPOSITORY": release.REPOSITORY,
            "RECOVER_RELEASE": release.VERSION,
        }

    def write_manifests(self, version):
        for path in ("pyproject.toml", "clients/python/pyproject.toml"):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(f'[project]\nversion = "{version}"\n')
        for path in (
            "clients/ts/package.json",
            "server.json",
            "plugins/reef/.claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
        ):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            data = (
                {"version": version}
                if "marketplace" not in path
                else {"plugins": [{"name": "reef", "version": version}]}
            )
            Path(path).write_text(json.dumps(data))

    def commit(self, trailer=None, subject="chore(release): 3.16.0 (#1)"):
        release.git(
            "commit",
            "-qm",
            subject,
            "-m",
            f"Synthetic notes\n\nRelease-base: {self.base if trailer is None else trailer}",
        )

    def test_metadata_and_manifest_checks(self):
        self.assertEqual(release.metadata(self.target)[:2], ("3.16.0", self.base))
        for path in (
            "pyproject.toml",
            "clients/python/pyproject.toml",
            "clients/ts/package.json",
            "server.json",
            "plugins/reef/.claude-plugin/plugin.json",
            ".claude-plugin/marketplace.json",
        ):
            with self.subTest(path=path):
                release.git("reset", "--hard", self.target)
                p = Path(path)
                p.write_text(p.read_text().replace("3.16.0", "9.9.9"))
                release.git("add", path)
                release.git("commit", "--amend", "--no-edit", "-q")
                with self.assertRaisesRegex(ValueError, "[Vv]ersion mismatch"):
                    release.metadata(release.git("rev-parse", "HEAD"))

    def test_invalid_subject_and_duplicate_or_stale_trailers(self):
        for subject, trailer in (
            ("fix: pretend release", self.base),
            ("chore(release): 3.16.0", "0" * 40),
            ("chore(release): 3.16.0", self.base + "\nRelease-base: " + self.base),
        ):
            release.git(
                "commit", "--amend", "-qm", subject, "-m", f"Release-base: {trailer}"
            )
            with self.assertRaises(ValueError):
                release.metadata(release.git("rev-parse", "HEAD"))

    def test_annotated_and_lightweight_tag_collision(self):
        for annotated in (False, True):
            for target in (self.base, self.target):
                with self.subTest(annotated=annotated, target=target):
                    release.git(
                        "tag",
                        "-f",
                        *(["-a", "-m", "Synthetic"] if annotated else []),
                        "v3.16.0",
                        target,
                    )
                    release.git("push", "-q", "--force", "origin", "refs/tags/v3.16.0")
                    with patch.object(release, "api", return_value=None):
                        if target == self.target:
                            self.assertEqual(
                                release.publication_state(self.target, "3.16.0"),
                                (self.target, None),
                            )
                        else:
                            with self.assertRaisesRegex(ValueError, "another commit"):
                                release.publication_state(self.target, "3.16.0")

    def test_existing_release_without_tag_or_unpublished_release_refused(self):
        published = {"tag_name": "v3.16.0", "draft": False, "prerelease": False}
        with (
            patch.object(release, "api", return_value=published),
            self.assertRaisesRegex(ValueError, "no matching"),
        ):
            release.publication_state(self.target, "3.16.0")
        with patch.object(release, "tag_target", return_value=self.target):
            for field in ("draft", "prerelease"):
                with (
                    patch.object(
                        release, "api", return_value=dict(published, **{field: True})
                    ),
                    self.assertRaisesRegex(ValueError, "stable release"),
                ):
                    release.publication_state(self.target, "3.16.0")

    def test_recovery_is_exact_main_ancestor_with_no_client_changes(self):
        with (
            patch.dict(os.environ, self.env),
            patch.object(release, "TARGET", self.target),
            patch.object(release, "BASE", self.base),
        ):
            self.assertEqual(release.recovery_target(), self.target)
            for key, value in (
                ("GITHUB_EVENT_NAME", "push"),
                ("GITHUB_REF", "refs/heads/feature"),
                ("RECOVER_RELEASE", "3.17.0"),
                ("GITHUB_REPOSITORY", "other/repo"),
            ):
                with (
                    patch.dict(os.environ, {key: value}),
                    self.assertRaises(ValueError),
                ):
                    release.recovery_target()
            release.git("update-ref", "refs/remotes/origin/main", self.base)
            with self.assertRaisesRegex(ValueError, "ancestor"):
                release.recovery_target()

    def test_newer_main_does_not_change_release_target(self):
        release.git("commit", "--allow-empty", "-qm", "Later main work")
        release.git(
            "update-ref", "refs/remotes/origin/main", release.git("rev-parse", "HEAD")
        )
        with (
            patch.dict(os.environ, self.env),
            patch.object(release, "TARGET", self.target),
            patch.object(release, "BASE", self.base),
        ):
            self.assertEqual(release.recovery_target(), self.target)
            with self.assertRaisesRegex(ValueError, "immutable release target"):
                release.cut(self.target)

    def test_changed_client_requires_separate_recovery(self):
        release.git("reset", "--hard", self.base)
        Path("clients/python/new.py").write_text("# A real client change\n")
        release.git("add", ".")
        release.git("commit", "-qm", "fix: changed client")
        self.base = release.git("rev-parse", "HEAD")
        self.write_manifests("3.16.0")
        release.git("add", ".")
        self.commit()
        target = release.git("rev-parse", "HEAD")
        release.git("update-ref", "refs/remotes/origin/main", target)
        with (
            patch.dict(os.environ, self.env),
            patch.object(release, "TARGET", target),
            patch.object(release, "BASE", self.base),
            self.assertRaisesRegex(ValueError, "Changed clients"),
        ):
            release.recovery_target()

    def test_missing_trailer_and_multiple_parents_fail(self):
        release.git("commit", "--amend", "-qm", "chore(release): 3.16.0")
        with self.assertRaisesRegex(ValueError, "one matching"):
            release.metadata(release.git("rev-parse", "HEAD"))
        tree = release.git("rev-parse", f"{self.target}^{{tree}}")
        merged = release.git(
            "commit-tree",
            tree,
            "-p",
            self.base,
            "-p",
            self.target,
            "-m",
            f"chore(release): 3.16.0\n\nRelease-base: {self.base}",
        )
        with self.assertRaisesRegex(ValueError, "one matching"):
            release.metadata(merged)

    def test_publish_decisions_ignore_version_bumps_and_manual_never_publishes(self):
        block = WORKFLOW.read_text().split("      - name: 🔎 Decide what changed\n", 1)[
            1
        ]
        shell = block.split("        run: |\n", 1)[1].split("\n      - uses:", 1)[0]
        shell = "\n".join(line[10:] for line in shell.splitlines())
        for event in ("push", "workflow_dispatch"):
            with self.subTest(event=event):
                output = Path("decisions")
                if output.exists():
                    output.unlink()
                subprocess.run(
                    ["bash", "-e", "-o", "pipefail", "-c", shell],
                    env=dict(
                        os.environ,
                        RELEASE_EVENT=event,
                        GITHUB_OUTPUT=str(output.absolute()),
                    ),
                    check=True,
                    capture_output=True,
                )
                self.assertEqual(output.read_text(), "python=false\nts=false\n")

    def test_absent_tag_pushes_exact_sha_without_force(self):
        original = release.command

        def run(*args):
            if args[:2] == ("gh", "release"):
                self.assertIn("--verify-tag", args)
                self.assertEqual(release.tag_target("3.16.0"), self.target)
                return ""
            return original(*args)

        with (
            patch.dict(
                os.environ,
                dict(self.env, GITHUB_EVENT_NAME="push", GITHUB_SHA=self.target),
            ),
            patch.object(release, "api", return_value=None),
            patch.object(release, "command", side_effect=run) as commands,
        ):
            release.cut(self.target)
            pushes = [
                c.args for c in commands.call_args_list if c.args[:2] == ("git", "push")
            ]
            self.assertEqual(
                pushes, [("git", "push", "origin", f"{self.target}:refs/tags/v3.16.0")]
            )
            self.assertIn("published=true", Path("outputs").read_text())

    def test_existing_release_is_noop_only_after_collision_check(self):
        with (
            patch.dict(
                os.environ,
                dict(self.env, GITHUB_EVENT_NAME="push", GITHUB_SHA=self.target),
            ),
            patch.object(release, "publication_state", return_value=(self.target, {})),
            patch.object(release, "command", wraps=release.command) as commands,
        ):
            release.cut(self.target)
            self.assertIn("published=false", Path("outputs").read_text())
            self.assertFalse(
                any(
                    c.args[:2] in (("git", "push"), ("gh", "release"))
                    for c in commands.call_args_list
                )
            )

    def test_tag_only_partial_release_uses_existing_verified_tag(self):
        with (
            patch.dict(
                os.environ,
                dict(self.env, GITHUB_EVENT_NAME="push", GITHUB_SHA=self.target),
            ),
            patch.object(
                release, "publication_state", return_value=(self.target, None)
            ),
            patch.object(release, "tag_target", return_value=self.target),
            patch.object(release, "command", wraps=release.command) as commands,
        ):

            def run(*args):
                return (
                    ""
                    if args[:2] == ("gh", "release")
                    else subprocess.check_output(args, text=True).strip()
                )

            commands.side_effect = run
            release.cut(self.target)
            calls = [
                c.args
                for c in commands.call_args_list
                if c.args[:2] == ("gh", "release")
            ]
            self.assertEqual(len(calls), 1)
            self.assertIn("--verify-tag", calls[0])
            self.assertFalse(
                any(c.args[:2] == ("git", "push") for c in commands.call_args_list)
            )
            self.assertIn("published=true", Path("outputs").read_text())


class EvidenceTests(unittest.TestCase):
    def test_only_http_404_is_absence(self):
        for status in (401, 403, 429, 500):
            with (
                patch.object(
                    subprocess,
                    "run",
                    return_value=NS(returncode=1, stdout=f"HTTP/2.0 {status}\n\n{{}}"),
                ),
                self.assertRaises(ValueError),
            ):
                release.api("synthetic", missing_ok=True)
        with patch.object(
            subprocess,
            "run",
            return_value=NS(returncode=1, stdout="HTTP/2.0 404\n\n{}"),
        ):
            self.assertIsNone(release.api("synthetic", missing_ok=True))
        with (
            patch.object(subprocess, "run", return_value=NS(returncode=1, stdout="")),
            self.assertRaises(ValueError),
        ):
            release.api("synthetic", missing_ok=True)

    def test_ci_requires_exact_successful_main_run_and_gates(self):
        run = {
            "id": release.RUN,
            "head_sha": release.TARGET,
            "path": ".github/workflows/ci.yml",
            "event": "push",
            "head_branch": "main",
            "status": "completed",
            "conclusion": "success",
            "repository": {"full_name": release.REPOSITORY},
        }
        names = [
            "Select affected checks",
            "Backend (pytest + ruff)",
            "Frontend (bun test + tsc + build)",
            "Image (docker build)",
            "Viewer and sharing (Playwright in Chromium, Firefox, WebKit)",
            "iOS (package, app and extension)",
            "Required checks",
        ]
        jobs = {
            "total_count": 10,
            "jobs": [{"name": n, "conclusion": "success"} for n in names]
            + [
                {"name": n, "conclusion": "skipped"}
                for n in ("Release dry run", "🔖 Release", "📦 Publish changed clients")
            ],
        }
        release.verify_run(run, jobs)
        for key, value in (
            ("head_sha", "0" * 40),
            ("event", "pull_request"),
            ("conclusion", "failure"),
            ("head_branch", "feature"),
            ("id", 1),
            ("path", "other.yml"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                release.verify_run(dict(run, **{key: value}), jobs)
        for job in jobs["jobs"][:7]:
            for value in ("failure", "cancelled", "skipped"):
                failed = json.loads(json.dumps(jobs))
                next(j for j in failed["jobs"] if j["name"] == job["name"])[
                    "conclusion"
                ] = value
                with self.assertRaises(ValueError):
                    release.verify_run(run, failed)
