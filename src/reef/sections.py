"""Cut an engram into the pieces that get embedded.

An engram is searched by meaning through its sections, not as one block: a
question is usually answered by one passage, and one vector for a long engram
blurs every passage in it together.

**What the pieces are.** An engram that fits in one piece is one piece. A
longer engram gets one piece for the engram as a whole, cut at
``REEF_EMBEDDING_ENGRAM_CHARS``, and one for each section under a level 2 or level 3
heading. Deeper headings stay inside their parent. Text before the first
such heading is a section of its own.

**Nothing is dropped.** A section shorter than ``REEF_EMBEDDING_PIECE_MIN_CHARS`` says too
little to embed on its own, so it joins the section before it. A section
longer than ``REEF_EMBEDDING_PIECE_MAX_CHARS`` is cut between paragraphs into parts.

**What is embedded.** Not the bare text. Each piece starts with the engram's
title, its one-line description and the headings above it. A passage like
"Renewed in March, costs 45 a month" means little alone and a lot under
"Insurance > Car". This is contextual retrieval without a model call: the
context is already on the engram.

**When to embed again.** Each piece carries a digest of exactly the text
that is embedded. Unchanged text has an unchanged digest, so an edit to one
section costs two embeddings, that section and the whole-engram piece, not
one per section. An edit beyond ``REEF_EMBEDDING_ENGRAM_CHARS`` costs one.

Sections are not stored as rows of their own. They exist only as the
embedding rows made from them: see ``docs/specs/memory-engine.md``,
section 2.1.

This module is pure. It reads no table and knows no model.
"""

import hashlib
import re
from dataclasses import dataclass

#: The anchor of the text before an engram's first section heading. A heading
#: cannot produce it: a slug holds no tilde.
INTRO = "~intro"

#: Deliberately simple. An earlier pattern also matched the optional closing
#: ``#`` marks, and took cubic time on a line of alternating marks and
#: spaces: one crafted heading could occupy the worker for hours. The
#: closing marks are stripped in code instead. See :func:`_heading`.
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")

#: A line longer than this is not a heading, whatever it starts with.
HEADING_CHARS = 300
_FENCE = re.compile(r"^\s*(```|~~~)")
_NOT_SLUG = re.compile(r"[^\w]+", re.UNICODE)


@dataclass(frozen=True)
class Section:
    """One piece of an engram, as it is embedded.

    ``anchor`` names the piece within its engram and is stable while its
    headings are: None for the engram as a whole, :data:`INTRO` for the text
    before the first heading, otherwise the heading path as a slug. A later
    part of a long section ends in ``~2``, ``~3`` and so on.
    """

    anchor: str | None
    heading_path: tuple[str, ...]
    body: str
    text: str
    content_hash: str
    source_start: int = 0


def _slug(heading: str) -> str:
    """Turn a heading into the form used in an anchor.

    :param heading: the heading text
    :returns: lower case, words joined by hyphens
    """
    return _NOT_SLUG.sub("-", heading.lower()).strip("-") or "section"


def _heading(line: str) -> tuple[int, str] | None:
    """Read a line as a heading, if it is one.

    :param line: one line of the engram
    :returns: the level and the heading text, or None
    """
    if len(line) > HEADING_CHARS:
        return None
    match = _HEADING.match(line)
    if match is None:
        return None
    text = match.group(2).rstrip().rstrip("#").rstrip()
    return (len(match.group(1)), text) if text else None


def headings(body: str) -> list[tuple[int, int, str]]:
    """Find the headings of a body, skipping fenced code.

    A ``#`` inside a fenced code block is code, not a heading. A fence opens
    on a line starting with three backticks or three tildes, and closes only
    on a line starting with the same three, so a ``~~~`` line inside a
    backtick fence is code too.

    :param body: the engram's markdown
    :returns: the line number, counted from 0 as in ``body.splitlines()``,
        the level and the text of each heading, in order
    """
    found = []
    fence: str | None = None
    for number, line in enumerate(body.splitlines()):
        mark = _FENCE.match(line)
        if mark:
            if fence is None:
                fence = mark.group(1)
            elif mark.group(1) == fence:
                fence = None
        elif fence is None and (heading := _heading(line)) is not None:
            found.append((number, *heading))
    return found


def _blocks(body: str) -> list[tuple[tuple[str, ...], str]]:
    """Split a body at its level 1 to 3 headings.

    :param body: the engram's markdown
    :returns: the heading path and the text of each block, in engram order.
        The text does not repeat the heading. A level 1 heading starts a
        new path but is not a section of its own.
    """
    return [(where, text) for where, text, _ in _mapped_blocks(body)]


def _mapped_blocks(body: str) -> list[tuple[tuple[str, ...], str, list[int]]]:
    """Split sections while mapping normalized characters to their source.

    :param body: untrimmed Markdown source
    :returns: heading paths, normalized texts and character source positions
    """
    blocks: list[tuple[tuple[str, ...], list[str], list[int], int]] = [((), [], [], 0)]
    path: dict[int, str] = {}
    found = {number: (level, text) for number, level, text in headings(body)}
    offset = 0
    for number, source_line in enumerate(body.splitlines(keepends=True)):
        line = source_line.splitlines()[0] if source_line.splitlines() else ""
        heading = found.get(number)
        if heading is None or heading[0] > 3:
            blocks[-1][1].append(line)
            blocks[-1][2].extend(range(offset, offset + len(line)))
            blocks[-1][2].append(offset + len(line))
            offset += len(source_line)
            continue
        level, text = heading
        path = {k: v for k, v in path.items() if k < level}
        path[level] = text
        # Level 1 is the engram's own title: it scopes nothing below it.
        blocks.append((tuple(path[k] for k in sorted(path) if k > 1), [], [], offset))
        offset += len(source_line)
    result = []
    for where, lines, positions, heading_start in blocks:
        text = "\n".join(lines)
        left = len(text) - len(text.lstrip())
        result.append(
            (
                where,
                text.strip(),
                positions[left : len(text.rstrip())] or [heading_start],
            )
        )
    return result


def _parts(text: str) -> list[str]:
    """Cut a long section between paragraphs.

    :param text: a section's text
    :returns: parts of at most ``REEF_EMBEDDING_PIECE_MAX_CHARS`` characters
    """
    # Imported here, as in :func:`split`: the process that reads a file
    # imports this module for :func:`cut`, and must not load the settings.
    from reef.config import get_settings

    return cut(text, get_settings().embedding.piece_max_chars)


def cut(text: str, limit: int) -> list[str]:
    """Cut a text between paragraphs into parts.

    A paragraph ends at a blank line. Parts are filled with whole paragraphs,
    joined by the blank line between them, so joining the parts the same way
    gives back the text, unless a paragraph had to be cut. A file read as
    text is cut this way into pages.

    :param text: the text
    :param limit: the most characters in one part
    :returns: the parts, in order. A single paragraph longer than ``limit``
        is cut where it has to be. A text of only whitespace gives none.
    """
    parts: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        while len(paragraph) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(paragraph[:limit])
            paragraph = paragraph[limit:]
        if current and len(current) + len(paragraph) + 2 > limit:
            parts.append(current)
            current = ""
        current = f"{current}\n\n{paragraph}" if current else paragraph
    if current.strip():
        parts.append(current)
    return parts


def piece(
    anchor: str | None,
    heading_path: tuple[str, ...],
    body: str,
    title: str,
    description: str,
    source_start: int = 0,
) -> Section:
    """Build one piece, with the context in front of its text.

    Public: file chunks are built the same way, see :mod:`reef.filechunks`.

    :param anchor: the piece's anchor
    :param heading_path: the headings above it
    :param body: its own text
    :param title: the engram's title
    :param description: the engram's one-line description
    :param source_start: first literal source character of this piece
    :returns: the piece
    """
    context = [title]
    # A piece that opens with the description already says it.
    if description and not body.lstrip().startswith(description):
        context.append(description)
    if heading_path:
        context.append(" > ".join(heading_path))
    text = "\n".join(line for line in context if line) + "\n\n" + body
    return Section(
        anchor=anchor,
        heading_path=heading_path,
        body=body,
        text=text,
        content_hash=hashlib.sha256(text.encode()).hexdigest(),
        source_start=source_start,
    )


def split(title: str, description: str, body: str) -> list[Section]:
    """Cut an engram into the pieces that get embedded.

    :param title: the engram's title
    :param description: the engram's one-line description, as the index shows it
    :param body: the engram's markdown
    :returns: the whole-engram piece first, then the sections in engram order.
        An engram that fits in one piece gives one piece. An empty engram gives
        none.
    """
    from reef.config import get_settings

    leading = len(body) - len(body.lstrip())
    body = body.strip()
    if not body:
        return []
    sizes = get_settings().embedding
    whole = piece(None, (), body[: sizes.engram_chars], title, description, leading)
    if len(body) <= sizes.piece_max_chars:
        return [whole]

    # Join each short block to the one before it. A short opening block
    # has nothing before it and joins the one after.
    merged: list[tuple[tuple[str, ...], str, list[int]]] = []
    carry = ""
    carry_positions: list[int] = []
    for where, text, positions in _mapped_blocks(body):
        label = f"{where[-1]}\n\n" if where else ""
        if not text and not label:
            continue
        if len(text) < sizes.piece_min_chars:
            if merged:
                head, before, previous = merged[-1]
                joined = f"{before}\n\n{label}{text}"
                added = [positions[0] if positions else previous[-1]] * (
                    2 + len(label)
                ) + positions
                merged[-1] = (
                    head,
                    joined.strip(),
                    (previous + added)[: len(joined.rstrip())],
                )
            else:
                joined = f"{carry}\n\n{label}{text}"
                added = [positions[0] if positions else 0] * (
                    2 + len(label)
                ) + positions
                left = len(joined) - len(joined.lstrip())
                carry_positions = (carry_positions + added)[left : len(joined.rstrip())]
                carry = joined.strip()
            continue
        merged.append(
            (
                where,
                f"{carry}\n\n{text}" if carry else text,
                carry_positions + [positions[0]] * 2 + positions
                if carry
                else positions,
            )
        )
        carry = ""
        carry_positions = []
    if carry:
        merged.append(((), carry, carry_positions))

    pieces = [whole]
    seen: dict[str, int] = {}
    for where, text, positions in merged:
        base = "/".join(_slug(heading) for heading in where) or INTRO
        seen[base] = seen.get(base, 0) + 1
        if seen[base] > 1:
            base = f"{base}-{seen[base]}"
        cursor = 0
        for number, part in enumerate(_parts(text), 1):
            anchor = base if number == 1 else f"{base}~{number}"
            at = text.index(part, cursor)
            cursor = at + len(part)
            pieces.append(
                piece(anchor, where, part, title, description, leading + positions[at])
            )
    return pieces
