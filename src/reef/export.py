"""Portable exports and the complete per-principal data dump.

The original hand-run Markdown directory export remains available as
``python -m reef.export <alias> <target-dir>``. The web surface builds on the
same rendering with scoped Markdown/JSON downloads, plus a comprehensive ZIP
which includes revision history and stored file bytes.

``data/usage.json`` carries the stored kind and weight of each use of an
engram, a file or an artifact, including
``correct`` and ``remember`` at weight 3. It contains only the requesting
person's usage, also in shared spaces.
"""

import asyncio
import json
import sys
from dataclasses import asdict
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from typing import Protocol
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

import yaml

from reef.access import AccessDenied, Principal, accessible_spaces, alias_map
from reef.artifact_data import export_data
from reef.artifacts import sources_of
from reef.attachments import S3ObjectStore
from reef.config import get_settings
from reef.context import build_index
from reef.engrams import list_engrams
from reef.filetext import read_by, render_text, stored_pages
from reef.folders import folder_paths, item_folders
from reef.gather_provenance import STALE_NOTICE, markings, read_request
from reef.models import (
    Artifact,
    ArtifactKind,
    ArtifactVersion,
    Attachment,
    AttachmentStatus,
    CallLog,
    Engram,
    EngramAccess,
    EngramHeat,
    Link,
    Membership,
    Onboarding,
    Person,
    Promotion,
    Revision,
    SearchLog,
)
from reef.shares import export_shares, shared_export
from reef.spaces import display_names, member_names
from reef.tags import tags_of

_NO_TEXT = (None, "not_read")
"""The ``text_status`` values of a file that holds no pages: never looked at,
or not read. Any other status may keep pages, even ``waiting`` and
``unreadable``, which keep what a paged read stored before it stopped."""


_ARTIFACT_EXTENSIONS = {
    ArtifactKind.HTML.value: "html",
    ArtifactKind.SVG.value: "svg",
    ArtifactKind.MERMAID.value: "mmd",
    ArtifactKind.MARKDOWN.value: "md",
    ArtifactKind.REACT.value: "tsx",
    ArtifactKind.SLIDES.value: "md",
    ArtifactKind.SHEET.value: "txt",
}
"""What an artifact's source file is called after the dot."""


class FileReader(Protocol):
    """The object-store capability a full dump needs."""

    async def get(self, key: str) -> bytes:
        """Return bytes stored under ``key``."""


def _json_default(value: object) -> str:
    """Serialize timestamps, dates, and UUID-like values for export JSON."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _json_bytes(payload: object) -> bytes:
    """Render stable, readable UTF-8 JSON."""
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            default=_json_default,
        )
        + "\n"
    ).encode()


def _safe_archive_path(value: str, *, fallback: str) -> str:
    """Turn an untrusted engram path or filename into a ZIP-safe relative path.

    Engram paths predate web export and are not syntactically constrained. ZIP
    entries must therefore remove absolute roots, traversal segments, control
    characters, and Windows separators before a user extracts the archive.

    :param value: stored path or filename
    :param fallback: used when no safe segment remains
    :returns: slash-separated relative archive path
    """
    parts = []
    for part in value.replace("\\", "/").split("/"):
        cleaned = "".join(char for char in part if ord(char) >= 32).strip()
        if cleaned in {"", ".", ".."}:
            continue
        parts.append(cleaned)
    return "/".join(parts) or fallback


async def _export_rows(
    principal: Principal, alias: str | None = None
) -> tuple[Person, list, list[Engram], list[Attachment], dict]:
    """Load the current rows for one space or every accessible space.

    Returns the alias map too: space names live on memberships now, so a
    caller rendering one needs this reader's own names rather than a
    property of the row.
    """
    # accessible_spaces arms the principal, so it must precede the person
    # lookup: read first and that query runs unarmed, returning nothing once
    # persons carries a policy, and the export would name nobody.
    spaces = await accessible_spaces(principal)
    aliases = await alias_map(principal)
    person = await Person.objects().where(Person.id == principal.person_id).first()
    if alias is not None:
        spaces = [space for space in spaces if aliases.get(space.id) == alias]
        if not spaces:
            raise AccessDenied(f"no space {alias!r} for {principal.email}")
    space_ids = [space.id for space in spaces]
    engrams = (
        await Engram.objects()
        .where(Engram.space_id.is_in(space_ids))
        .order_by(Engram.path)
    )
    files = await Attachment.objects().where(
        Attachment.space_id.is_in(space_ids),
        Attachment.status == AttachmentStatus.READY.value,
    )
    marked = await markings(engrams, aliases)
    for engram in engrams:
        engram._dreaming_mark = marked.get(engram.id)
    return person, spaces, engrams, files, aliases


def _file_metadata(
    file: Attachment,
    engram_paths: dict[object, str],
    folders: dict[object, dict],
    tags: dict[UUID, list[str]],
) -> dict:
    """Render portable metadata for one stored file.

    :param file: the file
    :param engram_paths: the path of each engram, by id
    :param folders: what :func:`reef.folders.folder_paths` returns
    :param tags: what :func:`reef.tags.tags_of` returns
    :returns: its metadata; ``folder`` is None for Unsorted
    """
    return {
        "key": file.object_key,
        "filename": file.filename or file.object_key.rsplit("/", 1)[-1],
        "mime": file.mime,
        "size": file.byte_size,
        "description": file.description,
        "engram_path": engram_paths.get(file.engram_id),
        "folder": folders.get(file.folder_id, {}).get("path"),
        "tags": tags.get(file.id, []),
        "status": file.status,
        "text_status": file.text_status,
        "created": file.created_at.isoformat(),
    }


def _engram_payload(engram: Engram, folder: str | None = None) -> dict:
    """Render one complete current engram for JSON export."""
    return {
        **(
            {"dreaming": engram._dreaming_mark}
            if getattr(engram, "_dreaming_mark", None)
            else {}
        ),
        "path": engram.path,
        "folder": folder,
        "title": engram.title,
        "tags": list(engram.tags),
        "body": engram.body,
        "version": engram.version,
        "created": engram.created_at.isoformat(),
        "updated": engram.updated_at.isoformat(),
    }


async def _current_artifacts(
    principal: Principal, space_ids: list
) -> dict[object, list[dict]]:
    """Render every artifact with its latest source, for JSON export.

    :param principal: the person, armed
    :param space_ids: the spaces to read
    :returns: per space that has any, its artifacts by title
    """
    # One statement, so a change made meanwhile cannot mix two versions.
    rows = (
        await Artifact.raw(
            "SELECT a.id, a.space_id, a.folder_id, a.title, a.kind, a.description, a.version, "
            "a.created_at, a.updated_at, v.id AS version_id, v.source, v.keeps_data "
            "FROM artifacts a JOIN artifact_versions v "
            "ON v.artifact_id = a.id AND v.number = a.version "
            "WHERE a.space_id = ANY({}) ORDER BY a.title, a.id",
            space_ids,
        )
        if space_ids
        else []
    )
    sources = await sources_of(principal, [row["version_id"] for row in rows])
    folders = await folder_paths(space_ids)
    tags = await tags_of([row["id"] for row in rows])
    found: dict[object, list[dict]] = {}
    for row in rows:
        found.setdefault(row["space_id"], []).append(
            {
                "id": str(row["id"]),
                "title": row["title"],
                "kind": row["kind"],
                "folder": folders.get(row["folder_id"], {}).get("path"),
                "description": row["description"],
                "tags": tags.get(row["id"], []),
                "based_on": sources.get(row["version_id"], []),
                "version": row["version"],
                "source": row["source"],
                "keeps_data": row["keeps_data"],
                "created": row["created_at"].isoformat(),
                "updated": row["updated_at"].isoformat(),
            }
        )
    return found


async def _dump_artifacts(
    principal: Principal, aliases: dict, archive: ZipFile
) -> list[dict]:
    """Write every version of every artifact as a file of its own.

    One artifact's sources are held at a time. The file name is made of ids
    and numbers only: a title is somebody's text.

    :param principal: the person, armed
    :param aliases: the person's name for each space they can read
    :param archive: the dump being written
    :returns: what is known of each version, with its place in the archive
    """
    entries = []
    if not aliases:
        return entries
    folders = await folder_paths(list(aliases))
    for artifact in (
        await Artifact.objects()
        .where(Artifact.space_id.is_in(list(aliases)))
        .order_by(Artifact.created_at, Artifact.id)
    ):
        versions = (
            await ArtifactVersion.objects()
            .where(ArtifactVersion.artifact_id == artifact.id)
            .order_by(ArtifactVersion.number)
        )
        sources = await sources_of(principal, [version.id for version in versions])
        authors = await display_names(
            [version.author_id for version in versions if version.author_id]
        )
        space = aliases[artifact.space_id]
        tags = (await tags_of([artifact.id])).get(artifact.id, [])
        for version in versions:
            path = (
                f"spaces/{space}/artifacts/{artifact.id}/{version.number}."
                f"{_ARTIFACT_EXTENSIONS[artifact.kind]}"
            )
            archive.writestr(path, version.source)
            entries.append(
                {
                    "space": space,
                    "id": str(artifact.id),
                    "version": version.number,
                    "keeps_data": version.keeps_data,
                    "title": version.title,
                    "kind": artifact.kind,
                    "folder": folders.get(artifact.folder_id, {}).get("path"),
                    "description": version.description,
                    "tags": tags,
                    "message": version.message,
                    "author": authors.get(version.author_id),
                    "channel": version.channel,
                    "based_on": sources.get(version.id, []),
                    "created": version.created_at.isoformat(),
                    "archive_path": path,
                }
            )
    return entries


def render_engram(engram: Engram) -> str:
    """Render an engram as markdown with YAML frontmatter, import-compatible.

    :param engram: the engram to render
    :returns: markdown text
    """
    meta = {
        "title": engram.title,
        "tags": list(engram.tags),
        "updated": engram.updated_at.date().isoformat(),
    }
    mark = getattr(engram, "_dreaming_mark", None)
    if mark:
        meta["dreaming"] = mark
    front = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    notice = STALE_NOTICE + "\n\n" if mark and mark["out_of_date"] else ""
    return f"---\n{front}\n---\n\n{notice}{engram.body}\n"


@read_request
async def export_space(principal: Principal, alias: str, target: Path) -> int:
    """Write every engram in a space to a directory as markdown.

    :param principal: the authenticated person
    :param alias: ``personal`` or a shared-space slug
    :param target: directory to write into
    :returns: number of files written
    """
    target.mkdir(parents=True, exist_ok=True)
    engrams = await list_engrams(principal, alias)
    marked = await markings(engrams, await alias_map(principal))
    for engram in engrams:
        engram._dreaming_mark = marked.get(engram.id)
        destination = target / _safe_archive_path(engram.path, fallback="untitled.md")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(render_engram(engram))
    return len(engrams)


async def _comment_export(principal: Principal, aliases: dict) -> list[dict]:
    """Export all member-readable comments without changing artifact source files.

    :param principal: the authenticated exporter
    :param aliases: the member spaces and their aliases
    :returns: comment lists grouped by artifact
    """
    from reef.comments import all_comments

    result = []
    if not aliases:
        return result
    for item in (
        await Artifact.objects()
        .where(Artifact.space_id.is_in(list(aliases)))
        .order_by(Artifact.id)
    ):
        rows = await all_comments(principal, str(item.id), space=aliases[item.space_id])
        if rows:
            result.append(
                {
                    "space": aliases[item.space_id],
                    "artifact": str(item.id),
                    "comments": rows,
                }
            )
    return result


@read_request
async def build_json_export(principal: Principal, alias: str | None = None) -> bytes:
    """Build a current-content JSON export for one space or all spaces.

    File metadata is included, while actual file bytes live in the full dump.

    :param principal: authenticated person
    :param alias: one space alias, or ``None`` for every accessible space
    :returns: UTF-8 JSON bytes
    """
    person, spaces, engrams, files, aliases = await _export_rows(principal, alias)
    engrams_by_space: dict[object, list[Engram]] = {space.id: [] for space in spaces}
    files_by_space: dict[object, list[Attachment]] = {space.id: [] for space in spaces}
    for engram in engrams:
        engrams_by_space[engram.space_id].append(engram)
    for file in files:
        files_by_space[file.space_id].append(file)
    engram_paths = {engram.id: engram.path for engram in engrams}
    folders = await folder_paths([space.id for space in spaces])
    filed = await item_folders([engram.id for engram in engrams])
    tags = await tags_of([file.id for file in files])
    artifacts = await _current_artifacts(principal, [space.id for space in spaces])
    grants = await export_shares(principal, [space.id for space in spaces])
    received = await shared_export(principal) if alias is None else []
    comments = await _comment_export(principal, aliases)
    data = await export_data(principal, list(aliases), personal=alias is None)

    return _json_bytes(
        {
            "schema_version": 2,
            **({"artifact_data": data} if data else {}),
            **({"artifact_comments": comments} if comments else {}),
            **({"artifact_shares": grants} if grants else {}),
            **({"shared_artifacts": received} if received else {}),
            "exported_at": datetime.now(UTC).isoformat(),
            "profile": {
                "email": person.email,
                "display_name": person.display_name,
            },
            "spaces": [
                {
                    "alias": aliases[space.id],
                    "version": space.version,
                    "engrams": [
                        _engram_payload(
                            engram, folders.get(filed.get(engram.id), {}).get("path")
                        )
                        for engram in engrams_by_space[space.id]
                    ],
                    "files": [
                        _file_metadata(file, engram_paths, folders, tags)
                        for file in files_by_space[space.id]
                    ],
                    **(
                        {"artifacts": artifacts[space.id]}
                        if space.id in artifacts
                        else {}
                    ),
                }
                for space in spaces
            ],
        }
    )


@read_request
async def build_markdown_archive(
    principal: Principal, alias: str | None = None
) -> bytes:
    """Build a ZIP of current engrams as import-compatible Markdown.

    :param principal: authenticated person
    :param alias: one space alias, or ``None`` for every accessible space
    :returns: ZIP bytes
    """
    person, spaces, engrams, files, aliases = await _export_rows(principal, alias)
    alias_by_space = aliases
    engram_paths = {engram.id: engram.path for engram in engrams}
    folders = await folder_paths([space.id for space in spaces])
    tags = await tags_of([file.id for file in files])
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(
            "manifest.json",
            _json_bytes(
                {
                    "schema_version": 2,
                    "format": "reef-markdown-export",
                    "exported_at": datetime.now(UTC).isoformat(),
                    "profile": {
                        "email": person.email,
                        "display_name": person.display_name,
                    },
                    "spaces": [aliases[space.id] for space in spaces],
                    "note": "Current engrams only. Use Dump my data for history and file bytes.",
                }
            ),
        )
        for engram in engrams:
            engram_path = _safe_archive_path(engram.path, fallback="untitled.md")
            archive.writestr(
                f"spaces/{alias_by_space[engram.space_id]}/engrams/{engram_path}",
                render_engram(engram),
            )
        if files:
            archive.writestr(
                "files.json",
                _json_bytes(
                    [
                        {
                            "space": alias_by_space[file.space_id],
                            **_file_metadata(file, engram_paths, folders, tags),
                        }
                        for file in files
                    ]
                ),
            )
    return output.getvalue()


@read_request
async def build_full_dump(
    principal: Principal, *, store: FileReader | None = None
) -> bytes:
    """Build the complete data-portability ZIP visible to a principal.

    Includes current Markdown engrams, the exact index, revision bodies and
    authors, stored file metadata and bytes, every version of every artifact,
    space membership display names,
    the principal's sharing audit rows, the links between the engrams they can
    read, and their own usage log, activation and search log. Other members' usage
    and searches are never part of it: row security does not return them. Missing object-store bytes are
    recorded explicitly in ``data/file-errors.json`` rather than omitted
    silently. Each file with text read from it also gets that text, whole and
    with its pages marked, as ``<filename>.txt`` beside it. Vectors are
    derived data and stay out. Used write-token digests also stay out: like
    job and quota bookkeeping, they are temporary service state, with no
    memory content or account history to carry to another service.

    :param principal: authenticated person
    :param store: injectable object reader; defaults to R2 when files exist
    :returns: complete ZIP bytes
    """
    person, spaces, engrams, files, aliases = await _export_rows(principal)
    alias_by_space = aliases
    space_by_id = {space.id: space for space in spaces}
    engram_by_id = {engram.id: engram for engram in engrams}
    engram_paths = {engram.id: engram.path for engram in engrams}
    folders = await folder_paths([space.id for space in spaces])
    tags = await tags_of([file.id for file in files])

    revisions = (
        await Revision.select(
            Revision.engram_id,
            Revision.path,
            Revision.title,
            Revision.tags,
            Revision.body,
            Revision.message,
            Revision.author_id,
            Revision.channel,
            Revision.created_at,
        )
        .where(Revision.engram_id.is_in(list(engram_by_id)))
        .order_by(Revision.created_at)
        if engram_by_id
        else []
    )
    memberships = await Membership.objects().where(
        Membership.person_id == principal.person_id,
        Membership.space_id.is_in(list(space_by_id)),
    )
    role_by_space = {membership.space_id: membership.role for membership in memberships}
    shares = await Promotion.objects().where(Promotion.person_id == principal.person_id)
    index = await build_index(principal)

    space_manifest = []
    for space in spaces:
        space_manifest.append(
            {
                "alias": aliases[space.id],
                "version": space.version,
                "you_are_owner": space.owner_person_id == principal.person_id,
                "your_role": role_by_space.get(space.id),
                "members": await member_names(space.id),
                "engram_count": sum(engram.space_id == space.id for engram in engrams),
                "file_count": sum(file.space_id == space.id for file in files),
            }
        )

    # Author names come from ``display_names`` rather than a join through
    # ``author_id.display_name``: that join reads ``persons`` directly, and a
    # co-author's row stops being readable once that table carries a policy,
    # which would quietly drop every other member's name from the archive.
    author_names = await display_names(
        [r["author_id"] for r in revisions if r["author_id"] is not None]
    )

    revision_payload = []
    for revision in revisions:
        engram = engram_by_id.get(revision["engram_id"])
        if engram is None:
            continue
        revision_payload.append(
            {
                "space": alias_by_space[engram.space_id],
                "path": revision["path"],
                "title": revision["title"],
                "tags": list(revision["tags"]),
                "body": revision["body"],
                "message": revision["message"],
                "author": author_names.get(revision["author_id"]),
                "channel": revision["channel"],
                **(
                    {
                        "notice": "Historical text written by dreaming; not current evidence."
                    }
                    if revision["channel"] == "dream"
                    else {}
                ),
                "created": revision["created_at"].isoformat(),
            }
        )

    share_payload = []
    for share in shares:
        source = engram_by_id.get(share.source_engram_id)
        destination = space_by_id.get(share.dest_space_id)
        share_payload.append(
            {
                "source_space": alias_by_space.get(source.space_id) if source else None,
                "source_path": source.path if source else None,
                "source_version": share.source_version,
                "destination_space": (
                    aliases.get(destination.id) if destination else None
                ),
                "destination_path": share.dest_path,
                "section_text": share.section_text,
                "created": share.created_at.isoformat(),
                "consumed": share.consumed_at.isoformat()
                if share.consumed_at
                else None,
            }
        )

    output = BytesIO()
    file_metadata = []
    file_errors = []
    if files and store is None:
        store = S3ObjectStore()

    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for engram in engrams:
            path = _safe_archive_path(engram.path, fallback="untitled.md")
            archive.writestr(
                f"spaces/{alias_by_space[engram.space_id]}/engrams/{path}",
                render_engram(engram),
            )

        for file in files:
            metadata = {
                "space": alias_by_space[file.space_id],
                **_file_metadata(file, engram_paths, folders, tags),
            }
            # One file's pages at a time, so the text of every file is never
            # held at once. The principal is armed, so only pages of a
            # readable file come back.
            pages = (
                (await stored_pages([file.id]))[file.id]
                if file.pages or file.text_status not in _NO_TEXT
                else []
            )
            metadata["pages"] = file.pages
            metadata["readers"] = read_by(pages)
            metadata["text_path"] = None
            token = _safe_archive_path(
                file.object_key.rsplit("/", 1)[-1], fallback="stored-file"
            )
            filename = _safe_archive_path(
                metadata["filename"], fallback="download.bin"
            ).replace("/", "-")
            archive_path = f"spaces/{metadata['space']}/files/{token}/{filename}"
            metadata["archive_path"] = archive_path
            if pages:
                # The whole text, no cap: it is the person's own data. The
                # name is the file's already-sanitised one plus a suffix.
                text_path = f"{archive_path}.txt"
                archive.writestr(text_path, render_text(pages)[0])
                metadata["text_path"] = text_path
            del pages
            try:
                archive.writestr(archive_path, await store.get(file.object_key))
                metadata["included"] = True
            # A data dump should still download if R2 has one damaged object,
            # but the omission must be explicit in both metadata files.
            except Exception as error:  # noqa: BLE001
                metadata["included"] = False
                file_errors.append(
                    {
                        "space": metadata["space"],
                        "key": file.object_key,
                        "filename": metadata["filename"],
                        "error": type(error).__name__,
                    }
                )
            file_metadata.append(metadata)

        def named(engram_id: object) -> dict | None:
            """Name an engram the way the rest of the dump does, if it is in it."""
            engram = engram_by_id.get(engram_id)
            if engram is None:
                return None
            return {"space": alias_by_space[engram.space_id], "path": engram.path}

        link_payload = [
            {
                "from": named(row["from_engram_id"]),
                "to": named(row["to_engram_id"]),
                "kind": row["kind"],
                "source": row["source"],
                "status": row["status"],
                "written_as": row["target_text"],
                "recorded_at": row["recorded_at"],
                "superseded_at": row["superseded_at"],
            }
            for row in await Link.select().order_by(Link.recorded_at)
        ]
        file_by_id = {file.id: file for file in files}
        artifact_by_id = {row.id: row for row in await Artifact.objects()}

        def subject(row: dict) -> dict:
            """Name what a use was of, the way the rest of the dump does.

            :param row: a row of the usage log
            :returns: one of ``engram``, ``file`` and ``artifact``, as its key
            """
            if row["attachment_id"]:
                file = file_by_id.get(row["attachment_id"])
                return {
                    "file": file
                    and {"space": alias_by_space[file.space_id], "key": file.object_key}
                }
            if row["artifact_id"]:
                kept = artifact_by_id.get(row["artifact_id"])
                return {
                    "artifact": kept
                    and {"space": alias_by_space[kept.space_id], "artifact": kept.id}
                }
            return {"engram": named(row["engram_id"])}

        usage_payload = [
            {
                **subject(row),
                "via": row["via"],
                "weight": row["weight"],
                "session": row["session_id"],
                "assistant": row["client"],
                "at": row["accessed_at"],
            }
            for row in await EngramAccess.select()
            .where(EngramAccess.person_id == principal.person_id)
            .order_by(EngramAccess.accessed_at)
        ]
        activation_payload = [
            {
                "engram": named(row["engram_id"]),
                "activation": row["activation"],
                "uses": row["accesses"],
                "last_use": row["last_access"],
                "computed_at": row["updated_at"],
            }
            for row in await EngramHeat.select()
            .where(EngramHeat.person_id == principal.person_id)
            .order_by(EngramHeat.activation, ascending=False)
        ]

        search_payload = [
            {
                "query": row["query"],
                "returned": [named(engram_id) for engram_id in row["engram_ids"]],
                "session": row["session_id"],
                "at": row["searched_at"],
            }
            for row in await SearchLog.select()
            .where(SearchLog.person_id == principal.person_id)
            .order_by(SearchLog.searched_at)
        ]

        call_payload = [
            {
                "method": row["method"],
                "reason": row["reason"],
                "writer": row["writer"],
                "outcome": row["outcome"],
                "returned": row["returned"],
                "duration_ms": row["duration_ms"],
                "session": row["session_id"],
                "at": row["called_at"],
            }
            for row in await CallLog.select()
            .where(CallLog.person_id == principal.person_id)
            .order_by(CallLog.called_at)
        ]

        data = await export_data(principal, list(aliases))
        if data:
            archive.writestr("data/artifact-data.json", _json_bytes(data))
        artifact_payload = await _dump_artifacts(principal, aliases, archive)
        grants = await export_shares(principal, list(space_by_id))
        received = await shared_export(principal)
        comments = await _comment_export(principal, aliases)
        if comments:
            archive.writestr("data/artifact-comments.json", _json_bytes(comments))
        if grants:
            archive.writestr("data/artifact-shares.json", _json_bytes(grants))
        if received:
            archive.writestr("data/shared-artifacts.json", _json_bytes(received))
        archive.writestr("data/artifacts.json", _json_bytes(artifact_payload))
        archive.writestr("index.json", _json_bytes(asdict(index)))
        archive.writestr("data/links.json", _json_bytes(link_payload))
        archive.writestr("data/usage.json", _json_bytes(usage_payload))
        archive.writestr("data/activation.json", _json_bytes(activation_payload))
        archive.writestr("data/searches.json", _json_bytes(search_payload))
        archive.writestr("data/calls.json", _json_bytes(call_payload))
        milestones = (
            await Onboarding.select(
                Onboarding.started,
                Onboarding.entry,
                Onboarding.verified,
                Onboarding.connected,
                Onboarding.saved,
                Onboarding.recalled,
                Onboarding.confirmed,
                Onboarding.declined,
                Onboarding.first_client,
                Onboarding.second_client,
                Onboarding.returned,
                Onboarding.returned_recall,
            )
            .where(Onboarding.person_id == principal.person_id)
            .first()
        )
        if milestones:
            archive.writestr("data/onboarding.json", _json_bytes(milestones))
        from reef import shared_reuse

        shared = await shared_reuse.export(principal)
        if shared["invitations"] or shared["note_weeks"]:
            archive.writestr("data/shared-reuse.json", _json_bytes(shared))
        archive.writestr("data/current.json", await build_json_export(principal))
        archive.writestr("data/revisions.json", _json_bytes(revision_payload))
        archive.writestr("data/files.json", _json_bytes(file_metadata))
        archive.writestr("data/shares.json", _json_bytes(share_payload))
        archive.writestr("data/file-errors.json", _json_bytes(file_errors))
        archive.writestr(
            "manifest.json",
            _json_bytes(
                {
                    "schema_version": 2,
                    "format": "reef-full-data-dump",
                    "exported_at": datetime.now(UTC).isoformat(),
                    "profile": {
                        "email": person.email,
                        "display_name": person.display_name,
                    },
                    "spaces": space_manifest,
                    "contents": {
                        "current_engrams": len(engrams),
                        "revisions": len(revision_payload),
                        "files": len(file_metadata),
                        "artifacts": len({entry["id"] for entry in artifact_payload}),
                        "artifact_versions": len(artifact_payload),
                        **({"artifact_shares": len(grants)} if grants else {}),
                        **({"shared_artifacts": len(received)} if received else {}),
                        "file_errors": len(file_errors),
                        "sharing_audits": len(share_payload),
                        "links": len(link_payload),
                        "usage_log": len(usage_payload),
                        "activation": len(activation_payload),
                        "search_log": len(search_payload),
                        "call_log": len(call_payload),
                    },
                }
            ),
        )
    return output.getvalue()


async def _main(alias: str, target: str) -> None:
    """CLI entrypoint: export one space as the dev principal.

    :param alias: ``personal`` or a shared-space slug
    :param target: output directory
    """

    from reef.db import DB, transaction_scope
    from reef.identity import person_by_email

    await DB.start_connection_pool()
    async with transaction_scope():
        # Pre-auth: no principal exists yet, so this goes through the narrow
        # definer lookup like every other identity-binding path.
        identity = await person_by_email(get_settings().dev.principal_email or None)
        if identity is None:
            raise SystemExit("REEF_DEV_PRINCIPAL_EMAIL names no known person")
        principal = Principal(person_id=identity.person_id, email=identity.email)
        count = await export_space(principal, alias, Path(target))
    print(f"exported {count} engram(s) to {target}")


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1], sys.argv[2]))
