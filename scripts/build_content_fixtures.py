"""Rebuild invented guide fixtures; no network, accounts or source documents."""

import io
import json
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "docs/content-wave/fixtures"
PAGES = [
    [
        "LANTERN LAB / INVENTED PRACTICE MANUAL",
        "Equipment checkout",
        "Edition 1 / synthetic data only",
        "",
        "Return the violet lantern to shelf 7 by 16:30 on Friday.",
        "The checkout code is ORBIT-742.",
        "These are invented instructions for a source-check exercise.",
        "They are not real safety or workplace instructions.",
    ],
    [
        "LANTERN LAB / INVENTED PRACTICE MANUAL",
        "When a lantern is unavailable",
        "Page 2 / synthetic data only",
        "",
        "Reserve the spare amber lantern for the next practice session.",
        "Record the request in the practice log before 11:00.",
        "Do not infer a replacement time from the first page.",
    ],
]
SCENARIO = {
    "notice": "Invented data; use only in an authorized synthetic Reef space.",
    "fact": "The synthetic Lantern rehearsal starts on 8 May at 14:00.",
    "question": "When does the synthetic Lantern rehearsal start?",
    "decision_path": "lantern-decision.md",
    "decision_title": "Lantern project delivery decision",
    "initial": "The synthetic Lantern project uses the violet crate for Friday delivery. Decision recorded by the practice team.",
    "updated": "The synthetic Lantern project now uses the amber crate for Friday delivery. This replaces the earlier violet-crate decision.",
    "decision_question": "Which crate does the synthetic Lantern project currently use for Friday delivery? Cite the saved source.",
    "pdf_question": "In the Lantern practice manual, where and by when must the violet lantern be returned? Quote the passage and page; open the original source.",
    "expected_pdf": "Return the violet lantern to shelf 7 by 16:30 on Friday.",
    "expected_page": 1,
}


def readable_pdf() -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1, pageCompression=1)
    canvas.setTitle("Lantern practice manual - synthetic")
    canvas.setAuthor("Reef documentation synthetic fixture")
    for number, lines in enumerate(PAGES, 1):
        for i, line in enumerate(lines):
            canvas.setFont(
                "Helvetica-Bold" if i < 2 else "Helvetica", 17 if i == 1 else 11
            )
            canvas.drawString(48, A4[1] - 60 - i * 32, line)
        canvas.setFont("Helvetica", 10)
        canvas.drawString(48, 40, f"Synthetic fixture / Page {number} of {len(PAGES)}")
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def build() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    raw = readable_pdf()
    (DEST / "lantern-readable.pdf").write_bytes(raw)
    document = pdfium.PdfDocument(raw)
    target = io.BytesIO()
    canvas = Canvas(target, pagesize=A4, invariant=1, pageCompression=1)
    canvas.setTitle("Lantern practice manual - image-only scan")
    canvas.setAuthor("Reef documentation synthetic fixture")
    for page in document:
        image = page.render(scale=200 / 72).to_pil()
        canvas.drawImage(ImageReader(image), 0, 0, width=A4[0], height=A4[1])
        canvas.showPage()
        image.close()
        page.close()
    document.close()
    canvas.save()
    scanned = target.getvalue()
    assert all(
        not page.extract_text().strip() for page in PdfReader(io.BytesIO(scanned)).pages
    )
    (DEST / "lantern-scanned.pdf").write_bytes(scanned)
    (DEST / "scenario.json").write_text(json.dumps(SCENARIO, indent=2) + "\n")


if __name__ == "__main__":
    build()
