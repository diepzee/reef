"""Publish the verified PDF scope while other practical drafts stay private."""

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "publication_builder", ROOT / "scripts/build_publications.py"
)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
DRAFTS = {
    "connect-claude",
    "connect-chatgpt",
    "share-context-claude-chatgpt",
}


class ContentDraftTests(unittest.TestCase):
    def test_wave_is_unserved_unindexed_and_reviewable(self):
        records = json.loads((ROOT / "content/publications/pages.json").read_text())
        pages = [p for p in records if p["slug"] in DRAFTS]
        self.assertEqual({p["slug"] for p in pages}, DRAFTS)
        public = "\n".join(
            p.read_text() for p in (ROOT / "site/publications").rglob("*.html")
        )
        public += (ROOT / "site/sitemap.xml").read_text() + (
            ROOT / "site/publications/routes.json"
        ).read_text()
        for page in pages:
            self.assertEqual(page["status"], "draft")
            self.assertNotIn("/guides/" + page["slug"], public)
            self.assertIn(
                "Unserved draft",
                (ROOT / "content/publications" / page["body"]).read_text(),
            )
            self.assertIn(page["entry"], builder.ENTRIES)
        # Validate all reserved links/template metadata in a disposable preview only.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "content", root / "content")
            shutil.copytree(ROOT / "site", root / "site")
            for page in records:
                if page["slug"] in DRAFTS:
                    page["status"] = "published"
            (root / "content/publications/pages.json").write_text(json.dumps(records))
            builder.build(root)
            self.assertEqual(builder.build(root, check=True), [])

    def test_pdf_guide_ships_with_safe_action_but_not_its_archived_evidence(self):
        records = json.loads((ROOT / "content/publications/pages.json").read_text())
        page = next(p for p in records if p["slug"] == "pdf-later-answer")
        self.assertEqual(page["status"], "published")
        output = (ROOT / "site/publications/guides/pdf-later-answer.html").read_text()
        for value in (
            'href="/app/add?entry=guide-pdf"',
            'href="https://reefwith.me/guides/pdf-later-answer"',
            "100,000,000 bytes",
            "rolling 14 days",
            "/guides/samples/lantern-practice.pdf",
        ):
            self.assertIn(value, output)
        self.assertNotIn("/docs/content-wave/", output)
        self.assertNotIn("/private/tmp/", output)
        self.assertIn(
            "/guides/pdf-later-answer", (ROOT / "site/sitemap.xml").read_text()
        )

    def test_readable_and_scan_are_two_pages_but_only_one_has_a_text_layer(self):
        fixture = ROOT / "docs/content-wave/fixtures"
        readable = PdfReader(fixture / "lantern-readable.pdf")
        scanned = PdfReader(fixture / "lantern-scanned.pdf")
        self.assertEqual(len(readable.pages), 2)
        self.assertEqual(len(scanned.pages), 2)
        self.assertIn("shelf 7 by 16:30", readable.pages[0].extract_text())
        self.assertIn("spare amber lantern", readable.pages[1].extract_text())
        self.assertTrue(all(not page.extract_text().strip() for page in scanned.pages))
        scenario = json.loads((fixture / "scenario.json").read_text())
        self.assertIn(scenario["expected_pdf"], readable.pages[0].extract_text())
        self.assertNotIn("violet", scenario["decision_question"])
