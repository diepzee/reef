"""Test-only planner using the same scoped reader as future dream jobs."""

from reef.dreams import DreamReader
from reef.dreams import apply as checked_apply


async def apply(principal, plans, **kwargs):
    """Record real space reads before passing the prepared test plan to apply.

    :param principal: the test dream's person
    :param plans: synthetic actions
    :param kwargs: apply options
    :returns: the checked apply result
    """
    reader = DreamReader(principal, plans[0].space)
    await reader.read()
    return await checked_apply(principal, plans, reader=reader, **kwargs)
