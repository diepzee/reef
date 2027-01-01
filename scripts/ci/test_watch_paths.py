"""Exercise the non-interactive Railway invocation that previously did nothing."""

import json
import unittest
from unittest.mock import patch

import watch_paths


class WatchPathTests(unittest.TestCase):
    def test_explicit_stdin_contains_only_reviewed_fields(self):
        with (
            patch("sys.argv", ["watch_paths.py", "--apply"]),
            patch("watch_paths.subprocess.run") as run,
        ):
            watch_paths.main()
        args, kwargs = run.call_args
        self.assertIn("--project", args[0])
        self.assertIn(watch_paths.PROJECT, args[0])
        self.assertNotIn("--service-config", args[0])
        manifest = json.loads(
            (watch_paths.ROOT / "deploy/watch-paths.json").read_text()
        )
        self.assertEqual(
            json.loads(kwargs["input"]),
            {
                "services": {
                    watch_paths.SERVICE_IDS[name]: {
                        "build": {"watchPatterns": manifest["paths"]}
                    }
                    for name in manifest["services"]
                }
            },
        )
        self.assertTrue(kwargs["text"])
        self.assertTrue(kwargs["check"])
