"""Offline font metrics and visible replacements for unsupported PDF characters."""

from functools import cache
from pathlib import Path


@cache
def fonts() -> frozenset[int]:
    """Register bundled open fonts and return their shared character coverage.

    :returns: code points available in both regular and bold
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    coverage = []
    for suffix in ("Regular", "Bold"):
        face = TTFont(
            "Reef" + suffix,
            str(Path(__file__).with_name("export_fonts") / f"NotoSans-{suffix}.ttf"),
        )
        pdfmetrics.registerFont(face)
        coverage.append(set(face.face.charToGlyph))
    return frozenset(coverage[0] & coverage[1])


def printable(text: str) -> str:
    """Replace missing glyphs with visible Unicode labels, keeping line breaks.

    :param text: inert document text
    :returns: text with no invisible missing glyphs
    """
    supported = fonts()
    return "".join(
        char
        if ord(char) in supported or char == "\n"
        else "    "
        if char == "\t"
        else f"[U+{ord(char):04X}]"
        for char in text
    )


def wrapped(text: str, width: float, size: float = 18) -> list[str]:
    """Wrap plain slide text with measured widths and room for font substitution.

    :param text: inert slide text
    :param width: available width in points
    :param size: font size in points
    :returns: explicit lines, including broken long words
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    fonts()
    limit = width * 0.85
    lines = []
    for paragraph in text.split("\n"):
        line, used = "", 0.0
        for word in paragraph.split():
            word_width = stringWidth(word, "ReefRegular", size)
            space = stringWidth(" ", "ReefRegular", size) if line else 0
            if line and used + space + word_width > limit:
                lines.append(line)
                line, used, space = "", 0.0, 0
            if word_width <= limit:
                line += (" " if line else "") + word
                used += space + word_width
            else:
                for char in word:
                    char_width = stringWidth(char, "ReefRegular", size)
                    if line and used + char_width > limit:
                        lines.append(line)
                        line, used = "", 0.0
                    line += char
                    used += char_width
        lines.append(line)
    return lines
