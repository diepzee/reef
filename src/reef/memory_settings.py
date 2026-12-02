"""Per-person choices for search, resolved afresh for each request."""

from dataclasses import dataclass

from reef.access import Principal, arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.models import Person

NAMES = ("priming", "spreading", "semantic", "rerank", "file_text", "codes_first")
COLUMNS = {name: getattr(Person, f"search_{name}") for name in NAMES}


@dataclass(frozen=True)
class MemorySettings:
    """One search's choices; never written back to process-wide settings."""

    priming: bool
    spreading: bool
    semantic: bool
    rerank: bool
    file_text: bool
    codes_first: bool


def defaults() -> dict[str, bool]:
    """Return the deployment's defaults for accounts without a choice."""
    settings = get_settings()
    return {
        "priming": settings.search.priming,
        "spreading": settings.search.spreading,
        "semantic": True,
        "rerank": settings.rerank.enabled,
        "file_text": settings.reading.enabled,
        "codes_first": settings.search.codes_first,
    }


async def choices(principal: Principal) -> dict[str, bool]:
    """Read this person's choices, inheriting defaults for null columns.

    :param principal: the authenticated reader
    :returns: resolved choices, before service availability is considered
    """
    async with transaction_scope():
        await arm(principal)
        row = (
            await Person.select(*COLUMNS.values())
            .where(Person.id == principal.person_id)
            .first()
        )
    return {
        name: row[f"search_{name}"]
        if row and row[f"search_{name}"] is not None
        else default
        for name, default in defaults().items()
    }


async def for_search(principal: Principal) -> MemorySettings:
    """Resolve an immutable snapshot for this search.

    Service switches still bound file reading and reranking. Priming and
    spreading switches are defaults, so a person may opt into either one.
    An explicit history can prime even when search logging is unavailable.

    :param principal: the authenticated reader
    :returns: choices constrained by deployment capabilities
    """
    values = await choices(principal)
    settings = get_settings()
    values["file_text"] &= settings.reading.enabled
    values["rerank"] &= settings.rerank.enabled
    return MemorySettings(**values)


async def require_defaults(principal: Principal) -> None:
    """Refuse process-flag measurements when account choices would override them.

    :param principal: the account whose retrieval is being measured
    :raises ValueError: if any choice is saved, even if it matches today's default
    """
    async with transaction_scope():
        await arm(principal)
        row = (
            await Person.select(*COLUMNS.values())
            .where(Person.id == principal.person_id)
            .first()
        )
    if row and any(value is not None for value in row.values()):
        raise ValueError(
            "Reset the evaluation account's Memory settings to Reef defaults "
            "before measuring."
        )


async def describe(principal: Principal) -> dict:
    """Describe saved choices and deployment availability for the web page.

    :param principal: the authenticated reader
    :returns: values, defaults, availability and the reranking threshold
    """
    settings = get_settings()
    return {
        "values": await choices(principal),
        "defaults": defaults(),
        "available": {
            "priming": settings.search.log,
            "spreading": True,
            "semantic": bool(settings.embedding.url),
            "rerank": settings.rerank.enabled and bool(settings.rerank.url),
            "file_text": settings.reading.enabled,
            # The rule acts where words and meaning are merged.
            "codes_first": bool(settings.embedding.url),
        },
        "rerank_min_engrams": settings.rerank.min_engrams,
    }


async def update(principal: Principal, changes: dict) -> dict:
    """Save only supplied choices, without overwriting concurrent other choices.

    :param principal: the authenticated owner; no target account is accepted
    :param changes: boolean choices, or null to inherit deployment defaults
    :raises ValueError: for unknown keys or values other than boolean or null
    :returns: the resulting description
    """
    if not changes or changes.keys() - COLUMNS.keys():
        raise ValueError("Choose a known memory setting.")
    if any(value is not None and type(value) is not bool for value in changes.values()):
        raise ValueError("Memory settings must be true, false or null.")
    async with transaction_scope():
        await arm(principal)
        await Person.update(
            {COLUMNS[name]: value for name, value in changes.items()}
        ).where(Person.id == principal.person_id)
        return await describe(principal)
