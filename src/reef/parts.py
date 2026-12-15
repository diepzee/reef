"""Literal windows bound to text, independent of Markdown parser versions.

Format 1 uses the first 16 SHA-256 hex characters and absolute Unicode
character offsets, with exclusive ends. Markdown only supplies context.
"""

import hashlib
import json
import re
import tomllib
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

import yaml
from markdown_it import MarkdownIt

BODY_CHARS = 6000
CONTEXT_CHARS = 500
CORE_CHARS = BODY_CHARS - 2 * CONTEXT_CHARS
LONG_CHARS = BODY_CHARS
MAX_PARTS = 8
OUTLINE_SCAN_CHARS = 16384
_ANCHOR = re.compile(r"part=1:([a-f0-9]{16}):([0-9]{1,9})-([0-9]{1,9})")
_MARKDOWN = MarkdownIt("commonmark").enable("table").disable("inline")


@dataclass(frozen=True)
class Part:
    """An exact source range tied to a body digest."""

    version: str
    start: int
    end: int


def parse(anchor: str) -> Part | None:
    """Parse bounded integers without accepting another format.

    :param anchor: everything following the reference's hash
    :returns: the requested range, or None for malformed input
    """
    match = _ANCHOR.fullmatch(anchor)
    return Part(match[1], int(match[2]), int(match[3])) if match else None


def _front_matter(lines: list[str]) -> int:
    """Recognize a bounded mapping preamble without swallowing real headings.

    :param lines: source lines with original endings
    :returns: lines to mask, or zero for ordinary Markdown
    """
    if not lines or lines[0].strip() not in {"---", "+++"}:
        return 0
    size = len(lines[0])
    for index, line in enumerate(lines[1:], 1):
        size += len(line)
        if size > OUTLINE_SCAN_CHARS:
            break
        if re.match(r"^#{1,6}\s", line):
            return 0
        if line.strip() == lines[0].strip():
            source = "".join(lines[1:index])
            try:
                value = (
                    yaml.safe_load(source)
                    if lines[0].strip() == "---"
                    else tomllib.loads(source)
                )
            except (yaml.YAMLError, tomllib.TOMLDecodeError, RecursionError):
                return 0
            return index + 1 if isinstance(value, dict) and value else 0
    return 0


class Document:
    """Locate block context lazily, after checking the body digest."""

    def __init__(self, body: str) -> None:
        """Retain literal source positions without parsing inline content.

        :param body: Markdown source as stored
        """
        self.body = body
        self.version = hashlib.sha256(body.encode()).hexdigest()[:16]
        self._lines = [
            match[0]
            for match in re.finditer(r".*?(?:\r\n|\r|\n|$)", body, re.DOTALL)
            if match[0]
        ]
        self.lines = [0]
        for line in self._lines:
            self.lines.append(self.lines[-1] + len(line))
        self._parsed_chars = -1
        self._headings: list[tuple[int, int, str]] = []
        self.tables: list[tuple[int, int, str]] = []

    def _parse(self, limit: int | None = None) -> None:
        """Parse only blocks, with a bounded prefix for stale-ref outlines.

        :param limit: maximum prefix characters, or the complete body
        """
        stop = len(self.body) if limit is None else min(len(self.body), limit)
        if self._parsed_chars >= stop:
            return
        count = bisect_right(self.lines, stop) - 1
        lines = self._lines[:count]
        front = _front_matter(lines)
        source = "\n" * front + "".join(lines[front:])
        self._headings = []
        self.tables = []
        tokens = _MARKDOWN.parse(source)
        for index, token in enumerate(tokens):
            if token.map is None:
                continue
            start, end = token.map
            if token.type == "heading_open":
                self._headings.append(
                    (self.lines[start], int(token.tag[1:]), tokens[index + 1].content)
                )
            elif token.type == "table_open":
                self.tables.append(
                    (
                        self.lines[start],
                        self.lines[end],
                        self.body[self.lines[start] : self.lines[start + 2]],
                    )
                )
        self._parsed_chars = stop

    @property
    def headings(self) -> list[tuple[int, int, str]]:
        """Return the complete block-heading map."""
        self._parse()
        return self._headings

    def ref(self, base: str, start: int, end: int) -> str:
        """Make a copyable reference for an exact range.

        :param base: whole-engram reference
        :param start: inclusive source offset
        :param end: exclusive source offset
        :returns: versioned part reference
        """
        return f"{base}#part=1:{self.version}:{start}-{end}"

    def around(self, start: int, end: int) -> tuple[int, int]:
        """Put a passage inside a bounded core.

        :param start: passage start
        :param end: passage end
        :returns: inclusive core start and exclusive end
        """
        left = max(0, start - max(0, CORE_CHARS - (end - start)) // 2)
        nearby = self.lines[max(0, bisect_right(self.lines, left) - 1)]
        if left - nearby <= 120 and end <= nearby + CORE_CHARS:
            left = nearby
        return left, min(len(self.body), left + CORE_CHARS)

    def heading_path(self, position: int, title: str = "") -> list[str]:
        """Read compact heading ancestry, without a redundant title.

        :param position: source character offset
        :param title: engram title, omitted when repeated by its H1
        :returns: headings capped to 80 characters each
        """
        path: dict[int, str] = {}
        for start, level, heading in self.headings:
            if start > position:
                break
            path = {key: value for key, value in path.items() if key < level}
            path[level] = heading
        return [
            heading[:80]
            for level, heading in path.items()
            if not (level == 1 and heading.strip() == title.strip())
        ]

    def outline(self, base: str, *, limited: bool = False) -> tuple[list[dict], bool]:
        """Return a capped outline with ready-to-open refs.

        :param base: whole-engram reference
        :param limited: scan at most 16,384 source characters for a stale ref
        :returns: at most 32 entries and 4,096 JSON characters, and truncation
        """
        self._parse(OUTLINE_SCAN_CHARS if limited else None)
        result = [
            {
                "heading": heading[:80],
                "level": level,
                "ref": self.ref(base, start, min(len(self.body), start + CORE_CHARS)),
            }
            for start, level, heading in self._headings
        ]
        if len(result) > 32 or len(json.dumps(result, ensure_ascii=False)) > 4096:
            result = [item for item in result if item["level"] == 2]
        result = result[:32]
        while len(json.dumps(result, ensure_ascii=False)) > 4096:
            result.pop()
        return result, len(result) < len(self._headings) or self._parsed_chars < len(
            self.body
        )

    def read(self, base: str, part: Part, *, outline: bool = False) -> dict:
        """Return a literal window, with any repeated table header separate.

        :param base: whole-engram reference
        :param part: parsed range
        :param outline: include a capped outline on request
        :returns: part payload or a clear error; changed refs get a bounded outline
        """
        changed = part.version != self.version
        meta = {"body_version": self.version, "engram_chars": len(self.body)}
        if outline or changed:
            meta["outline"], meta["outline_truncated"] = self.outline(
                base, limited=changed
            )
        if changed:
            return {
                **meta,
                "error": "engram_changed",
                "message": "The engram changed. Copy a current outline ref, recall again, or open the plain engram ref.",
            }
        start, end = part.start, part.end
        if not (0 <= start < end <= len(self.body) and end - start <= CORE_CHARS):
            return {
                **meta,
                "error": "invalid_part",
                "message": f"Use a nonempty range of at most {CORE_CHARS} characters within this engram.",
            }
        self._parse()
        left, right = (
            max(0, start - CONTEXT_CHARS),
            min(len(self.body), end + CONTEXT_CHARS),
        )
        left = min(start, self.lines[bisect_left(self.lines, left)])
        header = ""
        for table_start, table_end, candidate in self.tables:
            header_end = table_start + len(candidate)
            if (
                table_start < left
                and header_end <= start < table_end
                and len(candidate) <= CONTEXT_CHARS
            ):
                left = max(left, header_end, start - (CONTEXT_CHARS - len(candidate)))
                left = min(start, self.lines[bisect_left(self.lines, left)])
                header = candidate
                break
        return {
            **meta,
            "body": self.body[left:right],
            **({"table_header": header} if header else {}),
            "heading_path": self.heading_path(start),
            "read_before": self.ref(base, max(0, start - CORE_CHARS), start)
            if start
            else None,
            "read_after": self.ref(base, end, min(len(self.body), end + CORE_CHARS))
            if end < len(self.body)
            else None,
        }
