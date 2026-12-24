"""Inert text and Office writers, imported only by the bounded export child."""

import csv
import io
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from reef.artifact_exports import ExportRefused
from reef.export_sheet import formula, number
from reef.export_text import fonts, printable, wrapped

MAX_CELLS = 10_000
MAX_SLIDES = 500
#: On every computer, unlike Noto Sans, and narrower: measured lines still fit.
SLIDE_FONT = "Arial"


@dataclass
class Block:
    """Plain text with a little document structure, never a URL or raw markup."""

    kind: str
    text: str = ""
    level: int = 0
    rows: list[list[str]] | None = None
    depth: int = 0
    list_id: int = 0
    number: int = 0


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
    cells, list_id = 0, 0
    for token in tokens:
        if token.type == "heading_open":
            mode, level = "heading", int(token.tag[1:])
        elif token.type in {"bullet_list_open", "ordered_list_open"}:
            list_id += 1
            lists.append(
                {
                    "kind": "bullet" if token.type == "bullet_list_open" else "number",
                    "id": list_id,
                    "number": int(token.attrs.get("start", 1)) - 1,
                    "first": False,
                }
            )
        elif token.type == "list_item_open":
            lists[-1]["number"] += 1
            lists[-1]["first"] = True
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
                entry = lists[-1] if lists else None
                result.append(
                    Block(
                        entry["kind"] if entry and entry["first"] else mode,
                        text,
                        level,
                        depth=max(0, len(lists) - 1),
                        list_id=entry["id"] if entry else 0,
                        number=entry["number"] if entry else 0,
                    )
                )
                if entry:
                    entry["first"] = False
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
            elif (
                run[0] == fence[0]
                and len(run) >= len(fence)
                and not line[marker.end() :].strip()
            ):
                fence = ""
        if not fence and line.strip() == "---":
            if "".join(lines).strip():
                parts.append(blocks("".join(lines)))
            lines = []
            if len(parts) > MAX_SLIDES:
                raise ExportRefused("export_complex")
        else:
            lines.append(line)
    if "".join(lines).strip():
        parts.append(blocks("".join(lines)))
    if len(parts) > MAX_SLIDES:
        raise ExportRefused("export_complex")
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


def inert_cell(value: str) -> str:
    """Quote cells whose first meaningful character could start a formula.

    :param value: the exact stored CSV cell
    :returns: the unchanged cell or an apostrophe-prefixed cell
    """
    if number(value) is not None:
        return value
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
    for row_index, row in enumerate(rows, 1):
        for column, value in enumerate(row, 1):
            expression = formula(value) if value.startswith("=") else None
            numeric = number(value)
            cell = sheet.cell(row_index, column)
            if expression is not None:
                cell.value = expression
            elif numeric is not None:
                cell.value = numeric
                if value.strip().endswith("%"):
                    # Keep the percent sign, with the decimals that were typed.
                    decimals = len(value.strip(" %").partition(".")[2])
                    cell.number_format = (
                        f"0.{'0' * decimals}%" if 0 < decimals <= 10 else "0%"
                    )
            else:
                cell.value = value
                cell.data_type = "s"
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def docx_file(content: list[Block]) -> bytes:
    """Write headings, lists, paragraphs and tables without hyperlinks.

    :param content: inert document blocks
    :returns: a Word document
    """
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches

    document = Document()
    numbering = document.part.numbering_part.element
    abstract_id = (
        max(
            int(node.get(qn("w:abstractNumId")))
            for node in numbering.findall(qn("w:abstractNum"))
        )
        + 1
    )
    lists = {}
    for block in content:
        if block.kind == "table":
            table = document.add_table(rows=0, cols=len(block.rows[0]))
            table.style = "Table Grid"
            table.style = "Table Grid"
            for row in block.rows:
                for cell, text in zip(table.add_row().cells, row, strict=True):
                    cell.text = text
        elif block.kind == "heading":
            document.add_heading(block.text, level=block.level)
        else:
            paragraph = document.add_paragraph(
                block.text,
                style={"bullet": "List Bullet", "number": "List Paragraph"}.get(
                    block.kind
                ),
            )
            if block.list_id:
                paragraph.paragraph_format.left_indent = Inches(0.3 * (block.depth + 1))
            if block.kind == "number":
                depth = min(block.depth, 8)
                if block.list_id not in lists:
                    abstract = OxmlElement("w:abstractNum")
                    abstract.set(qn("w:abstractNumId"), str(abstract_id))
                    for index in range(9):
                        level = OxmlElement("w:lvl")
                        level.set(qn("w:ilvl"), str(index))
                        for name, value in (
                            ("start", str(block.number) if index == depth else "1"),
                            ("numFmt", "decimal"),
                            ("lvlText", f"%{index + 1}."),
                        ):
                            child = OxmlElement("w:" + name)
                            child.set(qn("w:val"), value)
                            level.append(child)
                        abstract.append(level)
                    # Definitions must precede numbering instances in OOXML.
                    # A separate definition also preserves restarts in previews
                    # that ignore startOverride on a reused definition.
                    numbering.insert(0, abstract)
                    num = numbering.add_num(abstract_id)
                    abstract_id += 1
                    num.add_lvlOverride(depth).add_startOverride(block.number)
                    lists[block.list_id] = num.numId
                properties = paragraph._p.get_or_add_pPr().get_or_add_numPr()
                properties.get_or_add_numId().val = lists[block.list_id]
                properties.get_or_add_ilvl().val = depth
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def label(block: Block) -> str:
    """Prefix a list item with its source number or bullet.

    :param block: an inert block
    :returns: visible text with any list marker
    """
    return (
        "• "
        if block.kind == "bullet"
        else f"{block.number}. "
        if block.kind == "number"
        else ""
    ) + block.text


def pptx_file(pages: list[list[Block]], title: str) -> bytes:
    """Lay out measured blocks and continue long text onto bounded extra slides.

    :param pages: inert source slides
    :param title: fallback heading
    :returns: a PowerPoint presentation
    """
    from pptx import Presentation
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)

    def new_slide(heading: str):
        """Start a slide with a bounded title and room for body text.

        :param heading: the title of the source slide
        :returns: the slide and the body's top coordinate
        """
        if len(deck.slides) >= MAX_SLIDES:
            raise ExportRefused("export_complex")
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        # The template is 4:3, so its title box is too narrow for these slides.
        box = slide.shapes.title
        box.left, box.top, box.width, box.height = map(Pt, (50.4, 20, 864, 72))
        frame = box.text_frame
        lines = wrapped(heading, 840, 24)
        if len(lines) > 2:
            raise ExportRefused("export_complex")
        frame.text = "\n".join(lines)
        for paragraph in frame.paragraphs:
            paragraph.font.size = Pt(24)
            paragraph.font.name = SLIDE_FONT
            paragraph.alignment = PP_ALIGN.LEFT
        return slide, 96.0

    for page in pages:
        heading = next((block for block in page if block.kind == "heading"), None)
        heading_text = heading.text if heading else title
        slide, top = new_slide(heading_text)
        for block in page:
            if block is heading:
                continue
            if block.kind == "table":
                width = 864 / len(block.rows[0])
                measured = [
                    [wrapped(text, width - 16, 14) for text in row]
                    for row in block.rows
                ]
                heights = [max(map(len, row)) * 20 + 12 for row in measured]
                if sum(heights) <= 408:
                    if top + sum(heights) > 504:
                        slide, top = new_slide(heading_text)
                    table = slide.shapes.add_table(
                        len(measured),
                        len(block.rows[0]),
                        Inches(0.7),
                        Pt(top),
                        Pt(864),
                        Pt(sum(heights)),
                    ).table
                    for row_index, row in enumerate(measured):
                        table.rows[row_index].height = Pt(heights[row_index])
                        for column, lines in enumerate(row):
                            cell = table.cell(row_index, column)
                            cell.text = "\n".join(lines)
                            for paragraph in cell.text_frame.paragraphs:
                                paragraph.font.size = Pt(14)
                                paragraph.font.name = SLIDE_FONT
                                paragraph.font.bold = row_index == 0
                                paragraph.line_spacing = Pt(20)
                                paragraph.space_after = Pt(0)
                    top += sum(heights) + 8
                    continue
                for row_index, row in enumerate(block.rows):
                    lines = [wrapped(text, width - 16, 14) for text in row]
                    offset = 0
                    while offset < max(map(len, lines)):
                        available = int((504 - top - 12) // 20)
                        if available < 1:
                            slide, top = new_slide(heading_text)
                            continue
                        count = min(available, max(map(len, lines)) - offset)
                        height = count * 20 + 12
                        table = slide.shapes.add_table(
                            1, len(row), Inches(0.7), Pt(top), Pt(864), Pt(height)
                        ).table
                        for column, cell_lines in enumerate(lines):
                            cell = table.cell(0, column)
                            cell.text = "\n".join(cell_lines[offset : offset + count])
                            for paragraph in cell.text_frame.paragraphs:
                                paragraph.font.size = Pt(14)
                                paragraph.font.name = SLIDE_FONT
                                paragraph.font.bold = row_index == 0
                                paragraph.line_spacing = Pt(20)
                                paragraph.space_after = Pt(0)
                        top += height
                        offset += count
                top += 8
            else:
                indent = min(block.depth * 22, 350)
                lines = wrapped(label(block), 864 - indent)
                while lines:
                    available = int((504 - top - 12) // 26)
                    if available < 1:
                        slide, top = new_slide(heading_text)
                        continue
                    chunk, lines = lines[:available], lines[available:]
                    height = len(chunk) * 26 + 12
                    frame = slide.shapes.add_textbox(
                        Pt(50.4 + indent), Pt(top), Pt(864 - indent), Pt(height)
                    ).text_frame
                    frame.word_wrap = False
                    frame.text = "\n".join(chunk)
                    for paragraph in frame.paragraphs:
                        paragraph.font.size = Pt(18)
                        paragraph.font.name = SLIDE_FONT
                        paragraph.line_spacing = Pt(26)
                        paragraph.space_after = Pt(0)
                        paragraph.space_before = Pt(0)
                    top += height + 8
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
    fonts()
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = (
            "ReefBold" if style.name.startswith(("Heading", "Title")) else "ReefRegular"
        )
    story = []
    for index, page in enumerate(pages):
        if index:
            story.append(PageBreak())
        for block in page:
            if block.kind == "table":
                rows = [
                    [
                        Paragraph(escape(printable(cell)), styles["BodyText"])
                        for cell in row
                    ]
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
                if block.list_id:
                    style = style.clone(
                        "nested", leftIndent=18 * (block.depth + 1), firstLineIndent=-12
                    )
                story.append(
                    Paragraph(
                        escape(printable(label(block))).replace("\n", "<br/>"), style
                    )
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
