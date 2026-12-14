"""Gather-specific apply checks, including renewal of untouched generated text."""

from uuid import UUID

from reef.dream_gather import metadata, render
from reef.dreams import DreamRefused, _revision
from reef.gather_provenance import machine
from reef.models import Engram


async def check_plan(plan, current, reader, dream) -> None:
    """Revalidate source snapshots and the rendered output inside the write lock.

    :param plan: gather create or renewal
    :param current: locked target or None on creation
    :param reader: recorded single-space input
    :param dream: journal header
    :raises DreamRefused: a changed source, mixed authors or invalid output
    """
    proof = plan.gather
    if current and (
        not machine(current)
        or metadata(current.dream_provenance).get("topic") != proof.get("topic")
    ):
        raise DreamRefused("gather_human_edited")
    if proof.get("dream") != str(dream.id) or proof.get("version") != (
        current.version + 1 if current else 1
    ):
        raise DreamRefused("gather_provenance")
    ids = [UUID(s["id"]) for s in proof["sources"]]
    if len(set(ids)) < 3 or set(ids) != set(plan.source_ids):
        raise DreamRefused("gather_too_few_sources")
    rows = (
        await Engram.objects()
        .where(Engram.id.is_in(ids))
        .order_by(Engram.id)
        .lock_rows()
    )
    by_id = {str(r.id): r for r in rows}
    authors = set()
    for source in proof["sources"]:
        row = by_id.get(source["id"])
        if (
            row is None
            or row.space_id != reader.space_id
            or row.version != source["version"]
            or reader._versions.get(row.id) != row.version
        ):
            raise DreamRefused("gather_source_changed")
        revision = await _revision(row.id)
        if revision is None or str(revision.id) != source["revision"]:
            raise DreamRefused("gather_source_changed")
        authors.add(revision.author_id)
    if len(authors) != 1 or None in authors:
        raise DreamRefused("gather_multiple_authors")
    if render(plan.gather_output, rows) != (plan.title, plan.body):
        raise DreamRefused("gather_output")
