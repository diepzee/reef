"""Inert text and Office writers, imported only by the bounded export child."""

import csv
import io
import math
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from reef.artifact_exports import ExportRefused

MAX_CELLS = 10_000
MAX_SLIDES = 500


@dataclass
class Block:
    """Plain text with a little document structure, never a URL or raw markup."""

    kind: str
    text: str = ""
    level: int = 0
    rows: list[list[str]] | None = None


def blocks(source: str) -> list[Block]:
    """Parse bounded Markdown into plain text blocks and rectangular tables.

    :param source: Markdown with untrusted links and HTML
    :returns: blocks containing no executable markup
    :raises ExportRefused: excessively nested or large structures
    """
    from markdown_it import MarkdownIt

    if re.search(r"(?:>\s*){33}", source):
        raise ExportRefused("export_complex")
    tokens = (
        MarkdownIt("commonmark", {"html": False, "maxNesting": 32})
        .enable("table")
        .parse(source)
    )
    if len(tokens) > 20_000 or any(token.level > 32 for token in tokens):
        raise ExportRefused("export_complex")
    result = []
    mode, level, lists, rows = "paragraph", 0, [], None
    cells = 0
    for token in tokens:
        if token.type == "heading_open":
            mode, level = "heading", int(token.tag[1:])
        elif token.type in {"bullet_list_open", "ordered_list_open"}:
            lists.append("bullet" if token.type == "bullet_list_open" else "number")
        elif token.type in {"bullet_list_close", "ordered_list_close"}:
            lists.pop()
        elif token.type == "table_open":
            rows = []
        elif token.type == "tr_open":
            rows.append([])
        elif token.type == "table_close":
            if rows:
                width = max(map(len, rows))
                if width > 64:
                    raise ExportRefused("export_complex")
                result.append(
                    Block(
                        "table", rows=[row + [""] * (width - len(row)) for row in rows]
                    )
                )
            rows = None
        elif token.type == "inline":
            text = "".join(
                child.content
                if child.type in {"text", "code_inline", "image"}
                else "\n"
                if child.type in {"softbreak", "hardbreak"}
                else ""
                for child in token.children or []
            )
            if rows is not None:
                rows[-1].append(text)
                cells += 1
                if cells > MAX_CELLS:
                    raise ExportRefused("export_complex")
            else:
                result.append(Block(lists[-1] if lists else mode, text, level))
            mode, level = "paragraph", 0
        elif token.type in {"fence", "code_block"}:
            result.append(Block("code", token.content))
    return result


def slides(source: str) -> list[list[Block]]:
    """Split slide boundaries outside fenced code blocks.

    :param source: Markdown separated by lines containing three dashes
    :returns: bounded slides as structured text
    """
    parts, lines, fence = [], [], ""
    for line in source.splitlines(keepends=True):
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            run = marker[1]
            if not fence:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence):
                fence = ""
        if not fence and line.strip() == "---":
            parts.append(blocks("".join(lines)))
            lines = []
            if len(parts) >= MAX_SLIDES:
                raise ExportRefused("export_complex")
        else:
            lines.append(line)
    parts.append(blocks("".join(lines)))
    return parts


def cells(source: str) -> list[list[str]]:
    """Read CSV with limits before handing it to a workbook writer.

    :param source: the unchanged CSV source
    :returns: cells, including formulas exactly as stored
    :raises ExportRefused: a malformed or excessive table
    """
    rows, count = [], 0
    try:
        for row in csv.reader(io.StringIO(source), strict=True):
            count += len(row)
            if count > MAX_CELLS or len(row) > 256 or len(rows) >= 10_000:
                raise ExportRefused("export_complex")
            rows.append(row)
    except csv.Error:
        raise ExportRefused("export_complex") from None
    return rows


def formula(value: str) -> str:
    """Allow only local cell arithmetic and a small set of pure functions.

    :param value: a formula, including its initial equals sign
    :returns: the unchanged formula
    :raises ExportRefused: external, dynamic or unsupported operations
    """
    from openpyxl.formula.tokenizer import Tokenizer, TokenizerError

    functions = {
        "SUM",
        "AVERAGE",
        "MIN",
        "MAX",
        "COUNT",
        "COUNTA",
        "COUNTIF",
        "SUMIF",
        "ROUND",
        "ROUNDUP",
        "ROUNDDOWN",
        "ABS",
        "IF",
        "IFERROR",
        "AND",
        "OR",
        "NOT",
        "MOD",
        "INT",
        "SQRT",
        "POWER",
        "MEDIAN",
    }
    if any(char in value for char in "![]|\\") or len(value) > 8192:
        raise ExportRefused("export_formula")
    try:
        tokens = Tokenizer(value).items
    except TokenizerError:
        raise ExportRefused("export_formula") from None
    for token in tokens:
        if (
            token.type == "FUNC"
            and token.subtype == "OPEN"
            and token.value[:-1].upper() not in functions
        ):
            raise ExportRefused("export_formula")
        if (
            token.type == "OPERAND"
            and token.subtype == "RANGE"
            and not re.fullmatch(
                r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6})?",
                token.value,
            )
        ):
            raise ExportRefused("export_formula")
    return value


def inert_cell(value: str) -> str:
    """Quote cells whose first meaningful character could start a formula.

    :param value: the exact stored CSV cell
    :returns: the unchanged cell or an apostrophe-prefixed cell
    """
    first = next(
        (
            char
            for char in value
            if not (char.isspace() or ord(char) < 33 or char in "\x7f\ufeff")
        ),
        "",
    )
    return "'" + value if first in {"=", "+", "-", "@"} else value


def sheet_file(source: str, format: str) -> bytes:
    """Export inert CSV or an XLSX workbook with local formulas.

    :param source: stored CSV
    :param format: csv or xlsx
    :returns: the attachment bytes
    """
    rows = cells(source)
    if format == "csv":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        for row in rows:
            writer.writerow([inert_cell(value) for value in row])
        return stream.getvalue().encode()
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sheet"
    for row in rows:
        converted = []
        for value in row:
            if value.startswith("="):
                converted.append(formula(value))
            elif (
                re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value)
                and len(value) <= 15
            ):
                number = float(value) if "." in value else int(value)
                converted.append(number if math.isfinite(number) else value)
            else:
                converted.append(value)
        sheet.append(converted)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def docx_file(content: list[Block]) -> bytes:
    """Write headings, lists, paragraphs and tables without hyperlinks.

    :param content: inert document blocks
    :returns: a Word document
    """
    from docx import Document

    document = Document()
    for block in content:
        if block.kind == "table":
            table = document.add_table(rows=0, cols=len(block.rows[0]))
            table.style = "Table Grid"
            for row in block.rows:
                for cell, text in zip(table.add_row().cells, row, strict=True):
                    cell.text = text
        elif block.kind == "heading":
            document.add_heading(block.text, level=block.level)
        else:
            document.add_paragraph(
                block.text,
                style={"bullet": "List Bullet", "number": "List Number"}.get(
                    block.kind
                ),
            )
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def pptx_file(pages: list[list[Block]], title: str) -> bytes:
    """Write one slide per source boundary, using real titles and tables.

    :param pages: inert slide blocks
    :param title: fallback title for slides without a heading
    :returns: a PowerPoint presentation
    """
    from pptx import Presentation
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    for page in pages:
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        heading = next((block for block in page if block.kind == "heading"), None)
        slide.shapes.title.text = heading.text if heading else title
        body = [block for block in page if block is not heading]
        height = 5.7 / max(1, len(body))
        for index, block in enumerate(body):
            top = Inches(1.3 + index * height)
            if block.kind == "table":
                table = slide.shapes.add_table(
                    len(block.rows),
                    len(block.rows[0]),
                    Inches(0.7),
                    top,
                    Inches(12),
                    Inches(height),
                ).table
                for r, row in enumerate(block.rows):
                    for c, text in enumerate(row):
                        table.cell(r, c).text = text
            else:
                frame = slide.shapes.add_textbox(
                    Inches(0.7), top, Inches(12), Inches(height)
                ).text_frame
                frame.word_wrap = True
                frame.text = (
                    "• "
                    if block.kind == "bullet"
                    else "1. "
                    if block.kind == "number"
                    else ""
                ) + block.text
                for paragraph in frame.paragraphs:
                    paragraph.font.size = Pt(18)
    output = io.BytesIO()
    deck.save(output)
    return output.getvalue()


def pdf_file(pages: list[list[Block]], is_slides: bool, title: str) -> bytes:
    """Write only escaped text and tables; never interpret source URLs or HTML.

    :param pages: one document or several slides
    :param is_slides: whether to begin a PDF page for every slide
    :param title: the document title
    :returns: a PDF without actions, annotations or fetched images
    """
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Table,
        TableStyle,
    )

    output = io.BytesIO()
    size = (960, 540) if is_slides else (595, 842)
    document = SimpleDocTemplate(
        output,
        pagesize=size,
        title=title,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )
    styles = getSampleStyleSheet()
    story = []
    for index, page in enumerate(pages):
        if index:
            story.append(PageBreak())
        for block in page:
            if block.kind == "table":
                rows = [
                    [Paragraph(escape(cell), styles["BodyText"]) for cell in row]
                    for row in block.rows
                ]
                table = Table(
                    rows,
                    colWidths=[(size[0] - 72) / len(rows[0])] * len(rows[0]),
                    repeatRows=1,
                    splitInRow=1,
                )
                table.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ]
                    )
                )
                story.append(table)
            else:
                style = (
                    styles[f"Heading{min(block.level, 6)}"]
                    if block.kind == "heading"
                    else styles["BodyText"]
                )
                prefix = (
                    "• "
                    if block.kind == "bullet"
                    else "1. "
                    if block.kind == "number"
                    else ""
                )
                story.append(
                    Paragraph(escape(prefix + block.text).replace("\n", "<br/>"), style)
                )
    document.build(story)
    return output.getvalue()


def render(kind: str, source: str, title: str, format: str) -> bytes:
    """Choose a writer without running source or reading any address it contains.

    :param kind: the stored kind
    :param source: stored text
    :param title: stored title
    :param format: requested supported format
    :returns: the attachment
    """
    if format == "source":
        return source.encode()
    if kind == "sheet":
        return sheet_file(source, format)
    pages = slides(source) if kind == "slides" else [blocks(source)]
    if format == "docx":
        return docx_file(pages[0])
    if format == "pptx":
        return pptx_file(pages, title)
    return pdf_file(pages, kind == "slides", title)
