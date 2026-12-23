"""The two calls of ``forget``, shared by everything it can delete."""

from reef.methods import Caller, MethodError, staged
from reef.models import SpaceKind

#: The action staged tokens for ``forget`` are bound to.
FORGET = "forget"

#: The keys that name what a token was staged for.
TARGETS = ("space", "engram", "file", "artifact")


def shared(effect: str, space: str, kind: str) -> str:
    """Add to an effect that, in a shared space, every member loses it.

    :param effect: what goes
    :param space: the caller's name for the space
    :param kind: the space's kind
    :returns: the effect, with the sentence about members when shared
    """
    if kind != SpaceKind.SHARED.value:
        return effect
    return f"{effect} Every member of the space {space} loses it."


def stage(caller: Caller, subject: dict) -> dict:
    """Issue the token for a forget.

    :param caller: who is staging
    :param subject: the target
    :returns: ``token``, ``expires_in`` and ``next``, how to confirm
    """
    return staged.stage(caller, FORGET, subject)


async def take(caller: Caller, token: str, accepted: list[dict]) -> dict:
    """Take a token, and require what it was staged for to be this call's target.

    :param caller: who is confirming
    :param token: the token from the first call
    :param accepted: the subjects that name this call's own target
    :returns: the subject staged
    :raises MethodError: ``stale_token`` when it is staged for another target
    """
    subject = await staged.take(caller, FORGET, token)
    own = {k: subject.get(k) for k in TARGETS if k in subject}
    if own not in accepted:
        raise MethodError("stale_token")
    return subject
