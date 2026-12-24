"""Read exported files back to cover the export review regressions."""

import csv
import io
from itertools import pairwise
from zipfile import ZipFile

import pytest
from lxml import etree

from reef.artifact_exports import render_export


async def exported(kind, source, format):
    """Render invented source through the bounded production child."""
    return (
        await render_export(kind=kind, source=source, title="Review", format=format)
    ).data


def csv_source(values):
    """Encode cells without changing formula commas or quotes."""
    stream = io.StringIO()
    csv.writer(stream).writerows([[value] for value in values])
    return stream.getvalue()


@pytest.mark.parametrize(
    "expression",
    [
        "=VLOOKUP(A1,A2:B3,2,FALSE)",
        "=INDEX(A1:B3,2,1)",
        "=MATCH(A1,A2:A3,0)",
        "=PRODUCT(A1:A3)",
        '=AVERAGEIF(A1:A3,">0")',
        '=CONCAT("one","two")',
        '=CONCATENATE("one","two")',
        '=LEFT("word",2)',
        '=RIGHT("word",2)',
        '=MID("word",2,2)',
        '=LEN("word")',
        '=TRIM(" word ")',
        '=UPPER("word")',
        '=LOWER("WORD")',
        '=IF(B2>0,"Paid!","Open")',
        '=IF(TRUE,"[]|\\!","safe")',
        "=IFERROR(#REF!,0)",
        "=#REF!+1",
    ],
)
async def test_excel_preserves_all_local_functions_and_quoted_text(expression):
    """Every app function and local error literal remains a real Excel formula."""
    from openpyxl import load_workbook

    data = await exported("sheet", csv_source([expression]), "xlsx")
    cell = load_workbook(io.BytesIO(data)).active["A1"]
    expected = expression.replace("=CONCAT(", "=_xlfn.CONCAT(")
    assert cell.data_type == "f" and cell.value == expected


@pytest.mark.parametrize(
    "expression",
    ["=B2*", "=SUM(A1", "=1 2", "=()", "=SUM(,)", "=1+", "=1)", '=IF(TRUE,"unclosed)'],
)
async def test_malformed_local_formula_is_text(expression):
    """Incomplete expressions cannot produce formula XML that Excel repairs."""
    from openpyxl import load_workbook

    data = await exported("sheet", csv_source([expression]), "xlsx")
    cell = load_workbook(io.BytesIO(data)).active["A1"]
    assert cell.data_type == "s" and cell.value == expression


async def test_excel_numbers_match_app_without_losing_identifiers():
    """Percentages, exponents and signs are numeric; padded or long integers are text."""
    from openpyxl import load_workbook

    values = [
        "10%",
        "1e3",
        "+5",
        "-5",
        ".5",
        "0.5",
        "0012",
        "+0012",
        "1234567890123456",
        "-1234567890123456",
        "-1,5",
    ]
    data = await exported("sheet", csv_source(values), "xlsx")
    cells = list(load_workbook(io.BytesIO(data)).active.values)
    assert [row[0] for row in cells] == [0.1, 1000, 5, -5, 0.5, 0.5, *values[6:]]


async def test_csv_keeps_plain_numbers_but_quotes_other_active_prefixes():
    """Numerical signs stay intact; formulas and non-numerical signs stay inert."""
    values = [
        "-5",
        "+5",
        "-.5",
        "+1e3",
        "-10%",
        "-1,5",
        "-5+1",
        "+cmd",
        "=SUM(A1)",
        "@A1",
    ]
    data = await exported("sheet", csv_source(values), "csv")
    assert list(csv.reader(io.StringIO(data.decode()))) == [
        [value if i < 5 else "'" + value] for i, value in enumerate(values)
    ]


async def test_pdf_embeds_letters_and_marks_missing_glyphs():
    """European scripts survive PDF text extraction and absent glyphs are explicit."""
    from pypdf import PdfReader

    data = await exported(
        "markdown", "# Łódź ş Привет Αθήνα\n\nChinese 中文 and emoji 😀.", "pdf"
    )
    pdf = PdfReader(io.BytesIO(data))
    text = "".join(page.extract_text() for page in pdf.pages)
    assert "Łódź ş Привет Αθήνα" in text
    assert "[U+4E2D]" in text and "[U+1F600]" in text
    assert any(
        "/FontFile2" in font.get_object().get("/FontDescriptor", {})
        for font in pdf.pages[0]["/Resources"]["/Font"].values()
    )


LISTS = "# Lists\n\n3. Three\n4. Four\n\n   7. Seven\n   8. Eight\n\nBreak.\n\n1. Restart\n2. Next\n\nAnother list.\n\n0. Zero\n1. One\n"


@pytest.mark.parametrize("format", ["pdf", "pptx", "docx"])
async def test_numbered_lists_keep_start_restart_count_and_nesting(format):
    """Each output records the list numbers and the nested indentation."""
    kind = "slides" if format == "pptx" else "markdown"
    data = await exported(kind, LISTS, format)
    if format == "pdf":
        from pypdf import PdfReader

        text = "".join(
            page.extract_text() for page in PdfReader(io.BytesIO(data)).pages
        )
        for item in [
            "3. Three",
            "4. Four",
            "7. Seven",
            "8. Eight",
            "1. Restart",
            "2. Next",
            "0. Zero",
            "1. One",
        ]:
            assert item in text
    elif format == "pptx":
        from pptx import Presentation

        shapes = [
            shape
            for slide in Presentation(io.BytesIO(data)).slides
            for shape in slide.shapes
            if shape.has_text_frame
        ]
        for item in [
            "3. Three",
            "4. Four",
            "7. Seven",
            "8. Eight",
            "1. Restart",
            "2. Next",
            "0. Zero",
            "1. One",
        ]:
            assert any(item in shape.text for shape in shapes)
        assert next(s.left for s in shapes if "7. Seven" in s.text) > next(
            s.left for s in shapes if "3. Three" in s.text
        )
    else:
        from docx import Document
        from docx.oxml.ns import qn

        doc = Document(io.BytesIO(data))
        paragraphs = {p.text: p for p in doc.paragraphs}
        numbers = {}
        for text in [
            "Three",
            "Four",
            "Seven",
            "Eight",
            "Restart",
            "Next",
            "Zero",
            "One",
        ]:
            properties = paragraphs[text]._p.pPr
            assert properties.numPr is not None
            numbers[text] = properties.numPr.numId.val
        assert numbers["Three"] == numbers["Four"]
        assert numbers["Restart"] == numbers["Next"] != numbers["Three"]
        assert (
            paragraphs["Seven"].paragraph_format.left_indent
            > paragraphs["Three"].paragraph_format.left_indent
        )
        with ZipFile(io.BytesIO(data)) as archive:
            numbering = etree.fromstring(archive.read("word/numbering.xml"))
        for word, start in [
            ("Three", "3"),
            ("Seven", "7"),
            ("Restart", "1"),
            ("Zero", "0"),
        ]:
            node = numbering.find(f"{qn('w:num')}[@{qn('w:numId')}='{numbers[word]}']")
            assert node.find(f".//{qn('w:startOverride')}").get(qn("w:val")) == start
            abstract_id = node.find(qn("w:abstractNumId")).get(qn("w:val"))
            abstract = numbering.find(
                f"{qn('w:abstractNum')}[@{qn('w:abstractNumId')}='{abstract_id}']"
            )
            depth = paragraphs[word]._p.pPr.numPr.ilvl.val
            assert (
                abstract.find(
                    f"{qn('w:lvl')}[@{qn('w:ilvl')}='{depth}']/{qn('w:start')}"
                ).get(qn("w:val"))
                == start
            )
            assert list(numbering).index(abstract) < list(numbering).index(
                numbering.find(qn("w:num"))
            )


async def test_slides_drop_empty_boundaries_and_keep_fenced_separators():
    """Only a three-dash line outside a fence starts a nonempty slide."""
    from pptx import Presentation

    source = (
        "\n---\n\n# First\n\n----\n\n```text\n---\n```\n  ---  \n\n---\n# Second\n---\n"
    )
    data = await exported("slides", source, "pptx")
    deck = Presentation(io.BytesIO(data))
    assert len(deck.slides) == 2
    assert [s.shapes.title.text for s in deck.slides] == ["First", "Second"]
    assert any("---" in s.text for s in deck.slides[0].shapes if s.has_text_frame)


async def test_long_slide_paragraph_continues_without_overlapping():
    """A long block gets enough vertical room and continues before the next block."""
    from pptx import Presentation

    source = (
        "# Long review\n\n"
        + "Long paragraph words. " * 350
        + "\n\nFinal separate paragraph."
    )
    data = await exported("slides", source, "pptx")
    deck = Presentation(io.BytesIO(data))
    assert len(deck.slides) > 1
    for slide in deck.slides:
        body = sorted(
            (s for s in slide.shapes if s != slide.shapes.title), key=lambda s: s.top
        )
        assert all(s.top + s.height <= deck.slide_height for s in body)
        assert all(a.top + a.height <= b.top for a, b in pairwise(body))
    assert "Final separate paragraph." in "\n".join(
        s.text for slide in deck.slides for s in slide.shapes if s.has_text_frame
    )


async def test_long_single_paragraph_stays_within_export_budget():
    """The new slide layout also bounds one unbroken 100,000-character paragraph."""
    import time

    from pptx import Presentation

    started = time.monotonic()
    result = await render_export(
        kind="slides", source="x" * 100_000, title="Long paragraph", format="pptx"
    )
    assert time.monotonic() - started < 20
    assert result.peak_bytes < 256 * 1024 * 1024
    deck = Presentation(io.BytesIO(result.data))
    assert 1 < len(deck.slides) <= 500
    assert (
        sum(
            shape.text.count("x")
            for slide in deck.slides
            for shape in slide.shapes
            if shape.has_text_frame
        )
        == 100_000
    )


def test_a_percentage_keeps_its_sign_in_excel() -> None:
    """The cell holds the number to calculate with, and shows what was typed."""
    from io import BytesIO

    from openpyxl import load_workbook

    from reef.artifact_export_formats import sheet_file

    row = load_workbook(BytesIO(sheet_file("10%,2.5%,-3%,0.1", "xlsx"))).active[1]
    assert [cell.value for cell in row] == [0.1, 0.025, -0.03, 0.1]
    assert [cell.number_format for cell in row] == ["0%", "0.0%", "0%", "General"]


def test_slides_ask_only_for_a_font_every_computer_has() -> None:
    """A font that is missing gives a warning in Keynote and other line breaks."""
    from io import BytesIO

    from pptx import Presentation

    from reef.artifact_export_formats import pptx_file, slides

    source = "# Title\n\nText\n\n1. One\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    deck = Presentation(BytesIO(pptx_file(slides(source), "Deck")))
    frames = []
    for shape in deck.slides[0].shapes:
        if shape.has_table:
            frames += [cell.text_frame for cell in shape.table.iter_cells()]
        else:
            frames.append(shape.text_frame)
    assert len(frames) == 7
    assert {p.font.name for frame in frames for p in frame.paragraphs} == {"Arial"}


async def test_export_memory_is_its_own_and_not_the_servers() -> None:
    """On Linux a new process starts with its parent's peak in ``ru_maxrss``."""
    held = bytearray(b"x") * (300 * 1024 * 1024)
    result = await render_export(
        kind="markdown", source="# Small", title="Small", format="docx"
    )
    assert len(held) > 256 * 1024 * 1024 > result.peak_bytes > 0
