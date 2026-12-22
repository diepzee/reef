"""Gather-specific source and consent checks inside the write transaction."""

from uuid import UUID

from reef import dream_gather_faithfulness as faithfulness
from reef.access import resolve_writable_space
from reef.config import get_settings
from reef.dream_gather import render
from reef.dreams import DreamReader, DreamRefused, PlannedAction, _revision
from reef.gather_provenance import attach, machine
from reef.models import Dream, Engram, GatherProvenance, Membership


async def check_plan(
    plan: PlannedAction, current: Engram | None, reader: DreamReader, dream: Dream
) -> None:
    """Revalidate consent, ownership, source snapshots and the rendered output.

    :param plan: gather create or renewal
    :param current: locked target or None on creation
    :param reader: recorded single-space input
    :param dream: journal header
    :raises DreamRefused: a changed source, withdrawn consent or invalid proposal
    """
    proof = plan.gather
    space = await resolve_writable_space(reader.principal, reader.space)
    settings = get_settings().dream
    members = await Membership.select(Membership.person_id).where(
        Membership.space_id == space.id
    )
    if not settings.can_run or not settings.gather or not space.allow_outside_model:
        raise DreamRefused("model_consent_changed")
    if len(members) != 1 or members[0]["person_id"] != space.owner_person_id:
        raise DreamRefused("gather_shared_space")
    if current:
        await attach([current])
        if not machine(current) or machine(current).get("topic") != proof.get("topic"):
            raise DreamRefused("gather_human_edited")
    if proof.get("dream") != str(dream.id) or proof.get("version") != (
        current.version + 1 if current else 1
    ):
        raise DreamRefused("gather_provenance")
    ids = [UUID(s["id"]) for s in proof["sources"]]
    if len(set(ids)) < 3 or set(ids) != set(plan.source_ids):
        raise DreamRefused("gather_too_few_sources")
    if await GatherProvenance.exists().where(GatherProvenance.engram_id.is_in(ids)):
        raise DreamRefused("gather_owned_source")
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
    by_path = {r.path: r for r in rows}
    revisions = {s["id"]: s["revision"] for s in proof["sources"]}
    expected = [
        {
            "text": item["text"],
            "evidence": [
                {
                    "source_id": str(by_path[e["source"]].id),
                    "source_version": by_path[e["source"]].version,
                    "revision": revisions[str(by_path[e["source"]].id)],
                    "quote": e["quote"],
                }
                for e in item["evidence"]
            ],
        }
        for item in plan.gather_output["statements"]
    ]
    if proof.get("faithfulness") != faithfulness.record(plan.gather_output):
        raise DreamRefused("gather_faithfulness")
    if proof.get("statements") != expected:
        raise DreamRefused("gather_provenance")
    if render(plan.gather_output, rows) != (plan.title, plan.body):
        raise DreamRefused("gather_output")
