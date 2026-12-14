"""Read-time provenance: an overview is only as current as its readable sources."""

from uuid import UUID

from reef.dream_gather import metadata
from reef.models import Engram

STALE_NOTICE = (
    "This overview is out of date because a source changed or is no longer available. "
    "Its earlier claims are withheld; open the available source engrams for current evidence."
)


def machine(engram) -> dict:
    """Return provenance only while the generated version is still untouched.

    :param engram: current row, either a mapping or an ORM object
    :returns: active provenance or an empty object
    """
    get = engram.get if isinstance(engram, dict) else lambda k: getattr(engram, k)
    proof = metadata(get("dream_provenance"))
    return proof if proof.get("version") == get("version") else {}


async def markings(rows: list, aliases: dict) -> dict:
    """Compare current source versions under the caller's row security.

    Must run in an armed transaction. No cache or mutation hook is authoritative.
    Missing and moved sources yield no path or identifier disclosure.

    :param rows: overview rows with id, space_id, version and provenance
    :param aliases: the caller's readable space ids and aliases
    :returns: visible provenance keyed by overview id
    """

    def get(row, key):
        return row.get(key) if isinstance(row, dict) else getattr(row, key)

    proofs = {get(row, "id"): machine(row) for row in rows if machine(row)}
    ids = {UUID(s["id"]) for p in proofs.values() for s in p["sources"]}
    sources = (
        {r.id: r for r in await Engram.objects().where(Engram.id.is_in(list(ids)))}
        if ids
        else {}
    )
    result = {}
    for row in rows:
        proof = proofs.get(get(row, "id"))
        if not proof:
            continue
        space = get(row, "space_id")
        available = []
        stale = False
        for recorded in proof["sources"]:
            source = sources.get(UUID(recorded["id"]))
            if source is None or source.space_id != space or space not in aliases:
                stale = True
                continue
            stale |= source.version != recorded["version"]
            available.append(
                {
                    "ref": f"{aliases[space]}/{source.path}",
                    "version": recorded["version"],
                    "current_version": source.version,
                }
            )
        result[get(row, "id")] = {
            "written_by": "dreaming",
            "date": proof["date"],
            "source_count": len(proof["sources"]),
            "sources": available,
            "out_of_date": stale,
        }
    return result
