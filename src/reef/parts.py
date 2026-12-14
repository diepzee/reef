"""Literal part reads bound to text, independent of Markdown parser versions.

Format 1 uses the first 16 SHA-256 hex characters and absolute Unicode
character offsets, with exclusive ends. Markdown only supplies context.
"""

import hashlib
import json
import re
from bisect import bisect_right
from dataclasses import dataclass

from markdown_it import MarkdownIt

BODY_CHARS = 6000
CONTEXT_CHARS = 500
CORE_CHARS = BODY_CHARS - 2 * CONTEXT_CHARS
LONG_CHARS = BODY_CHARS
MAX_PARTS = 8
_ANCHOR = re.compile(r"part=1:([a-f0-9]{16}):([0-9]{1,9})-([0-9]{1,9})")
_MARKDOWN = MarkdownIt("commonmark").enable("table")
_BLOCKS = {
    "paragraph_open",
    "heading_open",
    "list_item_open",
    "table_open",
    "fence",
    "code_block",
    "html_block",
    "hr",
}


@dataclass(frozen=True)
class Part:
    """An exact source range tied to a body digest and the frozen format."""

    version: str
    start: int
    end: int


def parse(anchor: str) -> Part | None:
    """Parse bounded integers without accepting another format.

    :param anchor: everything following the reference's hash
    :returns: the requested range, or None for malformed input
    """
    match = _ANCHOR.fullmatch(anchor)
    return (
        Part(match[1], *(int(value) for value in match.groups()[1:])) if match else None
    )


class Document:
    """Locate Markdown context in one immutable body."""

    def __init__(self, body: str) -> None:
        """Parse source maps, retaining all original text and line endings.

        :param body: the Markdown source as stored
        """
        self.body = body
        # Addressing is computed before parsing and never depends on tokens.
        self.version = hashlib.sha256(body.encode()).hexdigest()[:16]
        lines = [
            match[0]
            for match in re.finditer(r".*?(?:\r\n|\r|\n|$)", body, re.DOTALL)
            if match[0]
        ]
        offsets = [0]
        for line in lines:
            offsets.append(offsets[-1] + len(line))
        front = 0
        if lines and lines[0].strip() in {"---", "+++"}:
            front = next(
                (
                    i + 1
                    for i, line in enumerate(lines[1:], 1)
                    if line.strip() == lines[0].strip()
                ),
                0,
            )
            # Only a metadata-shaped preamble is front matter. Two thematic
            # breaks enclosing prose or headings are ordinary Markdown.
            separator = ":" if lines[0].strip() == "---" else "="
            fields = [
                line.strip()
                for line in lines[1 : front - 1]
                if line.strip() and not line.lstrip().startswith("#")
            ]
            if not fields or any(separator not in line for line in fields):
                front = 0
        # Mask front matter while retaining its line positions.
        source = "\n" * front + "".join(lines[front:])
        starts = {0} if body else set()
        leading_whitespace = len(body) - len(body.lstrip())
        headings: list[tuple[int, int, str]] = []
        self.tables: list[tuple[int, int, str]] = []
        self.lines = offsets
        opaque_end = front
        tokens = _MARKDOWN.parse(source)
        for i, token in enumerate(tokens):
            if token.map is None or token.type not in _BLOCKS:
                continue
            start, end = token.map
            if start < opaque_end:
                continue
            if front or offsets[start] > leading_whitespace:
                starts.add(offsets[start])
            if token.type in {"table_open", "fence", "code_block", "html_block"}:
                opaque_end = end
            if token.type == "table_open":
                self.tables.append(
                    (
                        offsets[start],
                        offsets[end],
                        body[offsets[start] : offsets[start + 2]],
                    )
                )
            if token.type == "heading_open":
                headings.append(
                    (offsets[start], int(token.tag[1:]), tokens[i + 1].content)
                )
        self.starts = sorted(starts)
        self.headings = headings

    def point(self, position: int, *, end: bool = False) -> tuple[int, int]:
        """Express a source position as a block and an offset within it.

        :param position: absolute character position
        :param end: assign an exclusive end at a boundary to its preceding block
        :returns: one-based block number and zero-based offset
        """
        index = bisect_right(self.starts, position - int(end)) - 1
        return index + 1, position - self.starts[index]

    def ref(self, base: str, start: int, end: int) -> str:
        """Make a copyable reference for an exact range.

        :param base: the whole-engram reference
        :param start: inclusive source offset
        :param end: exclusive source offset
        :returns: versioned part reference
        """
        return f"{base}#part=1:{self.version}:{start}-{end}"

    def around(self, start: int, end: int) -> tuple[int, int]:
        """Put a short passage inside a bounded core.

        :param start: passage start
        :param end: passage end
        :returns: the core's inclusive start and exclusive end
        """
        left = max(0, start - max(0, CORE_CHARS - (end - start)) // 2)
        # Snap backwards by at most 120 characters, without losing the passage.
        nearby = self.lines[max(0, bisect_right(self.lines, left) - 1)]
        if left - nearby <= 120 and end <= nearby + CORE_CHARS:
            left = nearby
        return left, min(len(self.body), left + CORE_CHARS)

    def heading_path(self, position: int) -> list[str]:
        """Read the heading ancestry at one source position.

        :param position: source character offset
        :returns: headings from outermost to innermost
        """
        path: dict[int, str] = {}
        for start, level, title in self.headings:
            if start > position:
                break
            path = {key: value for key, value in path.items() if key < level}
            path[level] = title
        return list(path.values())

    def outline(self) -> list[dict]:
        """Describe heading subtrees with character ranges, under a fixed cap.

        :returns: at most 32 entries and 4,096 JSON characters; dense trees
            fall back to level-two headings, then truncate in source order
        """
        result = []
        ends = [len(self.body)] * len(self.headings)
        stack: list[int] = []
        for index, (start, level, _) in enumerate(self.headings):
            while stack and self.headings[stack[-1]][1] >= level:
                ends[stack.pop()] = start
            stack.append(index)
        for (start, level, title), end in zip(self.headings, ends):
            result.append(
                {
                    "heading": title[:120],
                    "level": level,
                    "start": start,
                    "end": end,
                }
            )
        if len(result) > 32 or len(json.dumps(result, ensure_ascii=False)) > 4096:
            result = [item for item in result if item["level"] == 2]
        result = result[:32]
        while len(json.dumps(result, ensure_ascii=False)) > 4096:
            result.pop()
        return result

    def read(self, base: str, part: Part, *, outline: bool = False) -> dict:
        """Validate the version and bounds, then return a literal bounded part.

        Changed bodies are always refused, including moves and duplicates.
        There is no attempt to guess which current paragraph an old one meant.

        :param base: whole-engram reference
        :param part: parsed range
        :param outline: include a capped outline on request
        :returns: part payload or a clear error with the current outline
        """
        meta = {
            "body_version": self.version,
            "engram_chars": len(self.body),
        }
        if outline or part.version != self.version:
            meta["outline"] = self.outline()
            meta["outline_truncated"] = len(meta["outline"]) < len(self.headings)
        if part.version != self.version:
            return {
                **meta,
                "error": "engram_changed",
                "message": "The engram changed. Recall again or open the plain engram ref; the current outline is included.",
            }
        start, end = part.start, part.end
        if not (0 <= start < end <= len(self.body) and end - start <= CORE_CHARS):
            return {
                **meta,
                "error": "invalid_part",
                "message": f"Use a nonempty range of at most {CORE_CHARS} characters within this engram.",
            }
        left, right = (
            max(0, start - CONTEXT_CHARS),
            min(len(self.body), end + CONTEXT_CHARS),
        )
        # A detached table fragment needs its header. Spend the before-context
        # allowance on an exact repeated header; never spend the core budget.
        header = next(
            (
                header
                for table_start, table_end, header in self.tables
                if table_start < left < table_end and len(header) <= CONTEXT_CHARS
            ),
            "",
        )
        if header:
            left = max(left, start - (CONTEXT_CHARS - len(header)))
        nearby = self.lines[bisect_right(self.lines, left) - 1]
        if left - nearby <= 120 and start - nearby + len(header) <= CONTEXT_CHARS:
            left = nearby
        return {
            **meta,
            "body": header + self.body[left:right],
            "heading_path": self.heading_path(start),
            "read_before": self.ref(base, max(0, start - CORE_CHARS), start)
            if start
            else None,
            "read_after": self.ref(base, end, min(len(self.body), end + CORE_CHARS))
            if end < len(self.body)
            else None,
        }

    def matching(self, base: str, query: str, start: int, end: int) -> list[dict]:
        """Suggest at most three other cores with literal query-word matches.

        A match holds at least two distinct query words of four or more
        characters (one if the query has only one). Case is ignored; words
        are not stemmed. Common question words are excluded. This does not
        change the primary search ranking or require an embedding or SQL.

        :param base: whole-engram reference
        :param query: question as asked
        :param start: selected core's start, excluded from suggestions
        :param end: selected core's end, excluded from suggestions
        :returns: only refs and heading paths, in match-count then source order
        """
        stop = {
            "what",
            "which",
            "when",
            "where",
            "does",
            "that",
            "this",
            "with",
            "from",
            "have",
            "voor",
            "over",
            "mijn",
            "welke",
            "hoeveel",
            "waar",
            "staat",
            "zijn",
            "wordt",
            "moet",
            "volgens",
        }
        words = {
            word for word in re.findall(r"\w+", query.casefold()) if len(word) >= 4
        } - stop
        if not words:
            return []
        candidates = []
        for left, right in ((0, start), (end, len(self.body))):
            for at in range(left, right, CORE_CHARS):
                until = min(right, at + CORE_CHARS)
                matches = words & set(
                    re.findall(r"\w+", self.body[at:until].casefold())
                )
                if len(matches) >= min(2, len(words)):
                    candidates.append((-len(matches), at, until))
        return [
            {"ref": self.ref(base, at, until), "heading_path": self.heading_path(at)}
            for _, at, until in sorted(candidates)[:3]
        ]
