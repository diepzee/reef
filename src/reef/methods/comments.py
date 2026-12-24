"""One explicit assistant tool for discussion, outside memory and discovery."""

from reef.comments import (
    MESSAGES,
    CommentRefused,
    add_comment,
    change_thread,
    list_comments,
)
from reef.methods import Caller, MethodError, method


@method("comment_artifact", private_reason=True)
async def comment_artifact(
    caller: Caller,
    reason: str,
    *,
    artifact: str,
    space: str | None = None,
    action: str = "add",
    version: int | None = None,
    text: str | None = None,
    quote: str | None = None,
    reply_to: str | None = None,
    comment: str | None = None,
    after: str | None = None,
) -> dict:
    """Read or change discussion only through its authenticated narrow service.

    :param caller: the authenticated assistant caller
    :param reason: the reason, excluded from this tool's call log
    :param artifact: the member artifact id or share ref
    :param space: the member space alias
    :param action: add, resolve, reopen or list
    :param version: the version read for a new thread
    :param text: the person's comment
    :param quote: an optional exact source passage
    :param reply_to: a comment to answer
    :param comment: a comment in the thread whose state changes
    :param after: a continuation from list
    :returns: the artifact ref and comment or bounded list
    """
    ref = artifact if artifact.startswith("share:") else f"{space}/artifact/{artifact}"
    try:
        if action == "add" and comment is None and after is None:
            row = await add_comment(
                caller.principal,
                artifact,
                space=space,
                version=version,
                text=text,
                quote=quote,
                reply_to=reply_to,
            )
            return {"ref": ref, "comment": row}
        if (
            action in {"resolve", "reopen"}
            and comment
            and all(value is None for value in (text, quote, reply_to, version, after))
        ):
            row = await change_thread(
                caller.principal, artifact, comment, action, space=space
            )
            return {"ref": ref, "comment": row}
        if action == "list" and all(
            value is None for value in (text, quote, reply_to, version, comment)
        ):
            return {
                "ref": ref,
                **await list_comments(
                    caller.principal, artifact, space=space, after=after
                ),
            }
        raise CommentRefused("comment_action")
    except CommentRefused as error:
        raise MethodError(error.code, MESSAGES[error.code]) from None
