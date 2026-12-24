"""Local spreadsheet expressions and literal numbers shared by the export writers."""

import math
import re

from reef.artifact_exports import ExportRefused

FUNCTIONS = frozenset(
    [
        "SUM",
        "AVERAGE",
        "MIN",
        "MAX",
        "COUNT",
        "COUNTA",
        "COUNTIF",
        "SUMIF",
        "AVERAGEIF",
        "PRODUCT",
        "MEDIAN",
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
        "VLOOKUP",
        "INDEX",
        "MATCH",
        "CONCAT",
        "CONCATENATE",
        "LEFT",
        "RIGHT",
        "MID",
        "LEN",
        "TRIM",
        "UPPER",
        "LOWER",
    ]
)


def number(value: str) -> float | None:
    """Recognize app numbers without converting padded or long identifiers.

    :param value: the stored cell text
    :returns: a finite number, or nothing when the cell must remain text
    """
    text = value.strip()
    if not re.fullmatch(
        r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?%?", text
    ):
        return None
    unsigned = text.lstrip("+-")
    if re.match(r"0[0-9]", unsigned):
        return None
    result = float(text.removesuffix("%"))
    if text.endswith("%"):
        result /= 100
    if not math.isfinite(result) or (result.is_integer() and abs(result) >= 1e15):
        return None
    return result


def _reference(value: str) -> bool:
    """Check a local cell or range against Excel's row and column boundaries.

    :param value: a range operand
    :returns: whether every endpoint names an in-sheet cell
    """
    if not re.fullmatch(
        r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6})?",
        value,
    ):
        return False
    for cell in value.split(":"):
        letters, row = re.fullmatch(r"\$?([A-Za-z]+)\$?([0-9]+)", cell).groups()
        column = 0
        for letter in letters.upper():
            column = column * 26 + ord(letter) - ord("A") + 1
        if column > 16384 or int(row) > 1048576:
            return False
    return True


def formula(value: str) -> str | None:
    """Check local syntax and add Excel's prefix for newer pure functions.

    :param value: an expression including its initial equals sign
    :returns: a safe formula, or nothing for malformed syntax to store as text
    :raises ExportRefused: an external reference or unsupported operation
    """
    from openpyxl.formula.tokenizer import Tokenizer, TokenizerError

    if len(value) > 8192:
        raise ExportRefused("export_formula")
    # Text literals are data, including doubled quotes and punctuation. #REF!
    # is also a local error value, not a worksheet or workbook reference.
    outside = re.sub(r'"(?:[^"]|"")*(?:"|$)', '""', value).replace("#REF!", "")
    if any(char in outside for char in "![]|\\"):
        raise ExportRefused("export_formula")
    try:
        original = Tokenizer(value).items
        tokens = [token for token in original if token.type != "WHITE-SPACE"]
    except (TokenizerError, IndexError):
        return None
    for token in tokens:
        if token.type == "FUNC" and token.subtype == "OPEN":
            name = token.value[:-1].upper()
            if name not in FUNCTIONS:
                raise ExportRefused("export_formula")
            token.value = ("_xlfn." if name == "CONCAT" else "") + name + "("
        if (
            token.type == "OPERAND"
            and token.subtype == "RANGE"
            and not _reference(token.value)
        ):
            raise ExportRefused("export_formula")
    expected = True
    stack = []
    for token in tokens:
        if token.type in {"FUNC", "PAREN"} and token.subtype == "OPEN":
            if not expected or len(stack) >= 128:
                return None
            stack.append(token.type)
        elif token.type in {"FUNC", "PAREN"} and token.subtype == "CLOSE":
            if expected or not stack or stack.pop() != token.type:
                return None
            expected = False
        elif token.type == "OPERAND":
            if not expected:
                return None
            expected = False
        elif token.type == "OPERATOR-PREFIX":
            if not expected or token.value not in {"+", "-"}:
                return None
        elif token.type == "OPERATOR-POSTFIX":
            if expected or token.value != "%":
                return None
        elif token.type == "OPERATOR-INFIX":
            if expected or token.value not in {
                "+",
                "-",
                "*",
                "/",
                "^",
                "&",
                "=",
                "<",
                ">",
                "<=",
                ">=",
                "<>",
            }:
                return None
            expected = True
        elif token.type == "SEP" and token.subtype == "ARG":
            if expected or not stack or stack[-1] != "FUNC":
                return None
            expected = True
        else:
            return None
    if expected or stack:
        return None
    return "=" + "".join(token.value for token in original)
