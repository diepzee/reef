"""Exercise the CI policy without Python dependencies, Xcode or a database."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from policy import ALL, CHECKS, changed_paths, gate, select


class SelectionTests(unittest.TestCase):
    def chosen(self, paths):
        return {k for k, v in select(paths, "push").items() if v}

    def test_native_only_does_not_run_server(self):
        self.assertEqual(self.chosen(["apps/ios/Reef/ReefApp.swift"]), {"ios"})

    def test_backend_only(self):
        self.assertEqual(self.chosen(["src/reef/items.py"]), {"backend", "image"})

    def test_web_change_also_checks_server_source_contracts(self):
        self.assertEqual(
            self.chosen(["frontend/src/App.tsx"]),
            {"backend", "frontend", "viewer", "image"},
        )

    def test_contract_selects_server_and_all_consumers(self):
        self.assertEqual(self.chosen(["contracts/http/openapi.yaml"]), ALL)

    def test_publishing_sources_outputs_and_assets_select_routes_and_browser(self):
        for path in [
            "content/publications/pages.json",
            "content/publications/new-guide.md",
            "content/templates/publication.html",
            "scripts/build_publications.py",
            "site/publications.css",
            "site/publications.js",
            "site/publications/guides/check-an-answer.html",
            "site/publications/routes.json",
        ]:
            with self.subTest(path=path):
                self.assertEqual(
                    self.chosen([path]), {"backend", "frontend", "viewer", "image"}
                )

    def test_cli_changes_select_parity_tests(self):
        self.assertIn("backend", self.chosen(["clients/ts/src/cli.ts"]))
        self.assertEqual(
            self.chosen(["clients/python/src/reef_cli/cli.py"]), {"backend", "image"}
        )

    def test_policy_workflows_and_unknown_paths_fail_open_to_all_tests(self):
        for path in [
            "scripts/ci/policy.py",
            ".github/workflows/ci.yml",
            "new-module/a.txt",
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.chosen([path]), ALL)

    def test_release_analysis_only_on_prs(self):
        self.assertTrue(
            select(["apps/ios/Reef/A.swift"], "pull_request")["release-dry-run"]
        )
        self.assertFalse(select(["apps/ios/Reef/A.swift"], "push")["release-dry-run"])

    def test_missing_history_runs_all_checks(self):
        self.assertEqual(self.chosen(changed_paths("0" * 40, "HEAD", "push")), ALL)
        with patch(
            "policy.subprocess.check_output",
            side_effect=subprocess.CalledProcessError(1, "git"),
        ):
            self.assertEqual(
                self.chosen(changed_paths("missing", "HEAD", "pull_request")), ALL
            )

    def test_full_diff_includes_renames_deletions_spaces_and_more_than_300_files(self):
        with tempfile.TemporaryDirectory() as folder:

            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", folder, *args], stderr=subprocess.DEVNULL, text=True
                ).strip()

            git("init")
            git("config", "user.name", "CI test")
            git("config", "user.email", "ci@example.test")
            root = Path(folder)
            (root / "old.swift").write_text("old")
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            (root / "old.swift").rename(root / "new name.swift")
            for i in range(310):
                (root / f"file-{i}.md").write_text("test")
            git("add", ".")
            git("commit", "-m", "head")
            original = subprocess.check_output
            with patch(
                "policy.subprocess.check_output",
                side_effect=lambda command, **kw: original(command, cwd=folder, **kw),
            ):
                paths = changed_paths(base, "HEAD", "pull_request")
            self.assertEqual(len(paths), 312)
            self.assertIn("old.swift", paths)
            self.assertIn("new name.swift", paths)


class GateTests(unittest.TestCase):
    def needs(self, paths=None):
        chosen = select(paths or ["contracts/http/a.json"], "pull_request")
        return {
            "changes": {
                "result": "success",
                "outputs": {"expected": json.dumps(chosen)},
            },
            **{
                name: {"result": "success" if chosen[name] else "skipped"}
                for name in CHECKS
            },
        }

    def test_success_and_intentional_skips(self):
        for paths in [
            ["apps/ios/Reef/A.swift"],
            ["src/reef/items.py"],
            ["contracts/http/a.json"],
        ]:
            self.assertEqual(gate(self.needs(paths)), [])

    def test_each_expected_failure_cancellation_skip_or_missing_result_blocks(self):
        for name in CHECKS:
            for status in ["failure", "cancelled", "skipped", None, "timed_out"]:
                with self.subTest(name=name, status=status):
                    needs = self.needs()
                    if status is None:
                        del needs[name]
                    else:
                        needs[name]["result"] = status
                    self.assertTrue(gate(needs))

    def test_selection_failure_cancellation_and_missing_outputs_block(self):
        for status in ["failure", "cancelled", "skipped", None]:
            needs = self.needs()
            needs["changes"]["result"] = status
            self.assertTrue(gate(needs))
        for expected in [
            "{}",
            "null",
            "false",
            "not json",
            json.dumps({n: "false" for n in CHECKS}),
        ]:
            needs = self.needs()
            needs["changes"]["outputs"]["expected"] = expected
            self.assertTrue(gate(needs))


class WiringTests(unittest.TestCase):
    """Guard the workflow wiring as well as the pure decision function."""

    def test_gate_is_unconditional_and_depends_on_every_job(self):
        root = Path(__file__).resolve().parents[2]
        workflow = (root / ".github/workflows/ci.yml").read_text()
        gate_job = workflow.split("\n  required:\n", 1)[1].split("\n  recovery:", 1)[0]
        self.assertIn(
            "if: ${{ always() && github.event_name != 'workflow_dispatch' }}",
            gate_job,
        )
        self.assertIn(
            "needs: [changes, backend, frontend, viewer, image, ios, release-dry-run]",
            gate_job,
        )
        self.assertIn("CI_NEEDS: ${{ toJSON(needs) }}", gate_job)
        for job in CHECKS:
            if job == "release-dry-run":
                continue
            # Job indentation isn't parsed here: check the whole section up to the next job.
            import re

            block = re.split(
                r"\n  [a-z][a-z-]+:\n", workflow.split(f"\n  {job}:\n", 1)[1]
            )[0]
            self.assertIn("needs: changes", block)
            self.assertIn(f"if: needs.changes.outputs.{job} == 'true'", block)
        self.assertIn(
            "needs: [required, recovery]",
            workflow.split("\n  tag:\n", 1)[1].split("\n  publish:\n", 1)[0],
        )
        self.assertFalse((root / ".github/workflows/ios.yml").exists())

    def test_gate_cli_exits_nonzero_for_a_cancelled_job(self):
        import os
        import sys

        needs = GateTests().needs(["apps/ios/Reef/A.swift"])
        needs["ios"]["result"] = "cancelled"
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("policy.py")), "gate"],
            env={**os.environ, "CI_NEEDS": json.dumps(needs)},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ios: expected success, got cancelled", result.stdout)

    def test_watch_paths_cover_every_docker_copy_and_exclude_native(self):
        import fnmatch
        import shlex

        root = Path(__file__).resolve().parents[2]
        config = json.loads((root / "deploy/watch-paths.json").read_text())
        patterns = [p.lstrip("/") for p in config["paths"]]

        def watched(path):
            return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)

        for line in (root / "Dockerfile").read_text().splitlines():
            if not line.startswith("COPY "):
                continue
            words = shlex.split(line)
            if not words or words[0] != "COPY" or words[1].startswith("--from="):
                continue
            for source in words[1:-1]:
                if (root / source).is_dir():
                    source = source.rstrip("/") + "/future-file"
                self.assertTrue(watched(source), source)
        for path in [
            "apps/ios/Reef/ReefApp.swift",
            "apps/ios/Packages/ReefCore/Package.swift",
        ]:
            self.assertFalse(watched(path), path)
        self.assertTrue(watched("Dockerfile"))
        self.assertTrue(watched("deploy/watch-paths.json"))
        self.assertEqual(config["services"], ["reef-app", "reef-worker", "reef-backup"])


if __name__ == "__main__":
    unittest.main()
