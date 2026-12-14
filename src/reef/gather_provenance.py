"""Small, space-scoped provenance reads; freshness never reads source bodies."""

import json
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Any
from uuid import UUID

from reef.models import Engram, GatherProvenance, Revision

Row = Mapping[str, Any] | Engram | Revision
_PROBES: ContextVar[dict[frozenset[UUID], bool] | None] = ContextVar(
    "gather_probes", default=None
)
STALE_NOTICE = (
    "This overview is out of date because a source changed or is no longer available. "
    "Its earlier claims are withheld; open the available source engrams for current evidence."
)


def get(row: Row, key: str, default: Any = None) -> Any:
    """Read an ORM or selected row without selecting extra columns.

    :param row: record already read under row security
    :param key: field name
    :param default: absent-field value
    :returns: the field or default
    """
    return (
        row.get(key, default)
        if isinstance(row, Mapping)
        else getattr(row, key, default)
    )


def metadata(value: str | dict | None) -> dict:
    """Decode the ORM's JSON representation.

    :param value: JSON object, serialized object or absent value
    :returns: decoded provenance
    """
    return json.loads(value) if isinstance(value, str) else value or {}


@asynccontextmanager
async def read_scope() -> AsyncIterator[None]:
    """Share only existence probes within one authenticated request.

    :yields: no value; freshness itself is never cached
    """
    if _PROBES.get() is not None:
        yield
        return
    token = _PROBES.set({})
    try:
        yield
    finally:
        _PROBES.reset(token)


def read_request[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Share an existence probe across nested reads of one authenticated request.

    :param fn: asynchronous public read entry point
    :returns: wrapped entry point with a request-local scope
    """

    @wraps(fn)
    async def scoped(*args: P.args, **kwargs: P.kwargs) -> R:
        async with read_scope():
            return await fn(*args, **kwargs)

    return scoped


async def exists(spaces: Sequence[UUID]) -> bool:
    """Probe current overviews by indexed space and generated version.

    :param spaces: already resolved searched spaces
    :returns: whether any untouched generated version exists
    """
    ids = frozenset(spaces)
    if not ids:
        return False
    cached = _PROBES.get()
    if cached is not None:
        for checked, result in cached.items():
            if ids <= checked:
                return result
    rows = await GatherProvenance.raw(
        "SELECT EXISTS (SELECT 1 FROM gather_provenance p JOIN engrams e "
        "ON e.id = p.engram_id AND e.version = p.version AND e.space_id = p.space_id "
        "WHERE p.space_id = ANY({}::uuid[])) AS present",
        list(ids),
    )
    present = rows[0]["present"]
    if cached is not None:
        cached[ids] = present
    return present


async def attach(rows: Sequence[Row]) -> None:
    """Attach current provenance to in-memory rows, never to the engram schema.

    :param rows: current engram rows, with id, space_id and version
    """
    if not rows or not await exists([get(r, "space_id") for r in rows]):
        return
    records = await GatherProvenance.raw(
        "SELECT p.engram_id, p.version, p.space_id, p.evidence FROM gather_provenance p "
        "JOIN unnest({}::uuid[], {}::integer[], {}::uuid[]) AS wanted(id, version, space_id) "
        "ON p.engram_id = wanted.id AND p.version = wanted.version AND p.space_id = wanted.space_id",
        [get(r, "id") for r in rows],
        [get(r, "version") for r in rows],
        [get(r, "space_id") for r in rows],
    )
    by_version = {
        (r["engram_id"], r["version"], r["space_id"]): metadata(r["evidence"])
        for r in records
    }
    for row in rows:
        proof = by_version.get(
            (get(row, "id"), get(row, "version"), get(row, "space_id")), {}
        )
        if isinstance(row, dict):
            row["_gather_provenance"] = proof
        else:
            row._gather_provenance = proof


def machine(engram: Row) -> dict:
    """Return an attached claim only for the untouched generated version.

    :param engram: current row, after :func:`attach`
    :returns: active provenance or an empty object
    """
    proof = metadata(get(engram, "_gather_provenance"))
    return proof if proof.get("version") == get(engram, "version") else {}


async def record(engram: Engram, revision: Revision, proof: dict) -> None:
    """Save exact generated evidence in the same transaction as its text.

    :param engram: saved current text
    :param revision: saved revision
    :param proof: checked source and statement evidence
    """
    evidence = {**proof, "version": engram.version}
    await GatherProvenance(
        engram_id=engram.id,
        version=engram.version,
        revision_id=revision.id,
        space_id=engram.space_id,
        topic=proof["topic"],
        evidence=evidence,
    ).save()
    engram._gather_provenance = evidence


async def revision_proof(revision: Revision) -> dict:
    """Find historical evidence without depending on current engram existence.

    :param revision: revision being checked or restored
    :returns: recorded evidence or an empty object
    """
    row = await GatherProvenance.objects().get(
        GatherProvenance.revision_id == revision.id
    )
    return metadata(row.evidence) if row else {}


async def markings(
    rows: Sequence[Row], aliases: Mapping[UUID, str]
) -> dict[UUID, dict]:
    """Compare current source versions under row security, without body reads.

    :param rows: current engrams already read by the caller
    :param aliases: caller-readable space ids and aliases
    :returns: visible provenance keyed by overview id
    """
    await attach(rows)
    proofs = {get(row, "id"): machine(row) for row in rows if machine(row)}
    ids = {UUID(s["id"]) for p in proofs.values() for s in p["sources"]}
    sources = (
        {
            r["id"]: r
            for r in await Engram.select(
                Engram.id, Engram.space_id, Engram.path, Engram.version
            ).where(Engram.id.is_in(list(ids)))
        }
        if ids
        else {}
    )
    result = {}
    for row in rows:
        proof = proofs.get(get(row, "id"))
        if not proof:
            continue
        space = get(row, "space_id")
        available, stale = [], False
        for recorded in proof["sources"]:
            source = sources.get(UUID(recorded["id"]))
            if source is None or source["space_id"] != space or space not in aliases:
                stale = True
                continue
            stale |= source["version"] != recorded["version"]
            available.append(
                {
                    "ref": f"{aliases[space]}/{source['path']}",
                    "version": recorded["version"],
                    "current_version": source["version"],
                }
            )
        result[get(row, "id")] = {
            "written_by": "dreaming",
            "date": proof["date"],
            "source_count": len(proof["sources"]),
            "sources": available,
            "out_of_date": stale,
            **({"notice": STALE_NOTICE} if stale else {}),
        }
    return result
