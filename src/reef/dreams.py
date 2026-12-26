"""Checked dream changes and their journal; no scheduling or model calls.

Plans contain text only in memory. Journal rows contain ids, versions and
closed reason codes. Every public operation runs as one authenticated person.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from uuid import UUID

from reef import embedding, jobs, sections
from reef.access import Principal, alias_map, arm, resolve_writable_space
from reef.config import get_settings
from reef.db import transaction_scope
from reef.engrams import get_engram, save_engram
from reef.gather_provenance import attach, revision_proof
from reef.gather_provenance import record as record_gather
from reef.indexfields import index_fields, summary
from reef.links import lock_typed_links
from reef.models import (
    Dream,
    DreamAction,
    Engram,
    EngramEmbedding,
    GatherProvenance,
    Link,
    Membership,
    Revision,
    Space,
)
from reef.tags import TagsRefused, clean_tag, clean_tags

KINDS = frozenset({"create", "rewrite", "link", "unlink"})
# A deliberately conservative lexical check, not an entity recogniser. Keep
# all content words, including lowercase names, plus complete numeric/code
# tokens. Only these unambiguous grammatical/time inflections may disappear.
_GRAMMAR = frozenset(
    [
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "has",
        "have",
        "had",
        "will",
        "would",
        "shall",
        "should",
        "to",
        "of",
        "on",
        "in",
        "at",
        "for",
        "from",
        "with",
        "and",
        "or",
        "but",
        "this",
        "that",
        "it",
        "its",
        "as",
        "by",
        "comes",
        "come",
        "coming",
        "goes",
        "go",
        "going",
        "de",
        "het",
        "een",
        "is",
        "zijn",
        "was",
        "waren",
        "wordt",
        "worden",
        "werd",
        "werden",
        "zal",
        "zullen",
        "zou",
        "zouden",
        "te",
        "van",
        "op",
        "in",
        "aan",
        "voor",
        "uit",
        "met",
        "en",
        "of",
        "maar",
        "dit",
        "dat",
        "er",
        "als",
        "bij",
        "komt",
        "komen",
        "gaat",
        "gaan",
    ]
)
_TOKEN = re.compile(
    r"(?:[+−-]?[.,]\d+|(?:[+−-](?=\d))?[^\W_]+(?:[.,:/@+_'’−-][^\W_]+)*)(?:%)?",
    re.UNICODE,
)


def missing_facts(old: str, new: str, merged: str = "") -> frozenset[str]:
    """Return old fact tokens absent from the rewrite and its merge destination.

    Dutch and English grammar can change, while content words, names, dates,
    numbers and codes must remain. Every number retains its preceding word,
    even when no month or date appears. This errs on the side of refusing a valid
    paraphrase; it does not prove that a sentence still means the same thing.

    :param old: original text
    :param new: proposed text
    :param merged: text introduced by this dream at the same-space destination
    :returns: missing normalised tokens; never log this value
    """

    def words(text: str) -> list[str]:
        """Split without changing numeric values or separators."""
        return _TOKEN.findall(unicodedata.normalize("NFC", text))

    def labelled(text: str) -> set[tuple[str, str]]:
        """Bind numeric facts to the preceding word, including date components."""
        parts = [word.casefold() for word in words(text)]
        facts = {
            (parts[i - 1] if i else "", word)
            for i, word in enumerate(parts)
            if any(c.isdigit() for c in word)
        }
        months = {
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
            "januari",
            "februari",
            "maart",
            "mei",
            "juni",
            "juli",
            "augustus",
            "oktober",
            "jan",
            "feb",
            "mar",
            "mrt",
            "apr",
            "jun",
            "jul",
            "aug",
            "sep",
            "sept",
            "oct",
            "okt",
            "nov",
            "dec",
        }
        for i in range(len(parts) - 1):
            if (parts[i].isdigit() and parts[i + 1] in months) or (
                parts[i] in months and parts[i + 1].isdigit()
            ):
                end = i + 2
                if end < len(parts) and parts[end].isdigit():
                    end += 1
                facts.add((parts[i - 1] if i else "", " ".join(parts[i:end])))
        return facts

    required = {word.casefold() for word in words(old) if word not in _GRAMMAR}
    available = {word.casefold() for word in words(new + "\n" + merged)}
    missing = required - available
    # Return the value itself, preserving the public diagnostic format.
    missing.update(
        value for _, value in labelled(old) - (labelled(new) | labelled(merged))
    )
    return frozenset(missing)


class DreamRefused(Exception):
    """A closed reason code, never text read from a person's engram."""

    def __init__(
        self,
        code: str,
        *,
        retry_after: float | None = None,
        clause: int | None = None,
        check: str | None = None,
        exception_class: str | None = None,
    ) -> None:
        """Keep the safe reason code and where it failed, never any text.

        :param code: the failed structural check
        :param retry_after: seconds the model service asked us to wait, if any
        :param clause: index of the clause that failed, if one did
        :param check: closed name of the sub-check that failed, if known
        :param exception_class: underlying error class only, never its message
        """
        self.code = code
        self.retry_after = retry_after
        self.clause = clause
        self.check = check
        self.exception_class = exception_class
        super().__init__(code)


@dataclass(frozen=True)
class PlannedAction:
    """One proposed primitive; compose these for merging, splitting and organising."""

    kind: str
    space: str
    engram_id: UUID | None = None
    expected_version: int | None = None
    path: str = ""
    body: str = ""
    title: str | None = None
    tags: list[str] | None = None
    source_ids: tuple[UUID, ...] = ()
    merged_into: UUID | None = None
    target_id: UUID | None = None
    link_id: UUID | None = None
    link_version: int | None = None
    link_kind: str = "references"
    gather: dict | None = None
    gather_output: dict | None = None


async def _revision(engram_id: UUID) -> Revision | None:
    """Read the newest revision of one visible engram.

    :param engram_id: the subject
    :returns: its latest revision, or None
    """
    return (
        await Revision.objects()
        .where(Revision.engram_id == engram_id)
        .order_by(Revision.created_at, Revision.id, ascending=False)
        .first()
    )


async def _pairs() -> int:
    """Count distinct search/read pairs in the person's row-secured logs.

    :returns: pairs where a returned engram was read in the same session within an hour
    """
    rows = await Dream.raw(
        "SELECT count(*) AS n FROM (SELECT DISTINCT s.id, a.engram_id "
        "FROM search_log s JOIN engram_access a ON a.person_id = s.person_id "
        "AND a.session_id = s.session_id AND a.via = 'read' "
        "AND a.accessed_at >= s.searched_at "
        "AND a.accessed_at < s.searched_at + interval '1 hour' "
        "WHERE a.engram_id = ANY(s.engram_ids)) pairs"
    )
    return rows[0]["n"]


class DreamReader:
    """The planner's only memory input, bound to one owned target space.

    Every returned engram is recorded, including its version. Plans cannot
    substitute a caller-declared source list for these reads. Keep this
    reader with the plan and pass it to :func:`apply`.

    A planner must read memory only through DreamReader. The database cannot
    tie a plan's text to what was read, so any other route of reading breaks
    the source rule. Recorded reads and row security enforce scope; they do
    not prove where the planner obtained its text.
    """

    def __init__(
        self, principal: Principal, space: str, *, gather: bool = False
    ) -> None:
        """Bind identity and target before reading.

        :param principal: the dream's person
        :param space: the one target alias
        :param gather: only gather may read its historical generated subjects
        """
        self.principal = principal
        self.gather = gather
        self.space = space
        self.space_id: UUID | None = None
        self._versions: dict[UUID, int] = {}

    async def read(self, ids: list[UUID] | None = None) -> list[Engram]:
        """Read only the target space and record every returned row.

        :param ids: selected subjects, or all engrams of this space
        :returns: the planner's scoped memory input
        :raises DreamRefused: if the target is not owned by the person
        """
        async with transaction_scope():
            await arm(self.principal)
            space = await resolve_writable_space(self.principal, self.space)
            if space.owner_person_id != self.principal.person_id:
                raise DreamRefused("space_not_owned")
            self.space_id = space.id
            query = Engram.objects().where(Engram.space_id == space.id)
            if ids is not None:
                if not ids:
                    return []
                query = query.where(Engram.id.is_in(ids))
            if not self.gather:
                excluded = {
                    r["engram_id"]
                    for r in await GatherProvenance.select(
                        GatherProvenance.engram_id
                    ).where(GatherProvenance.space_id == space.id)
                }
                if excluded:
                    selected = await Engram.select(Engram.id).where(
                        Engram.space_id == space.id
                    )
                    allowed = [r["id"] for r in selected if r["id"] not in excluded]
                    if not allowed:
                        return []
                    query = query.where(Engram.id.is_in(allowed))
            rows = await query
            if self.gather:
                await attach(rows)
            self._versions.update({row.id: row.version for row in rows})
            return rows

    async def replaced_ids(self) -> set[UUID]:
        """Read active replacements inside this reader's one space.

        :returns: historical note ids that a newer note replaced
        """
        async with transaction_scope():
            await arm(self.principal)
            rows = (
                await Link.select(Link.to_engram_id).where(
                    Link.kind == "supersedes",
                    Link.status == "active",
                    Link.to_engram_id.is_in(list(self._versions)),
                    Link.from_engram_id.is_in(list(self._versions)),
                )
                if self._versions
                else []
            )
            return {row["to_engram_id"] for row in rows}


async def _record_links(
    dream: Dream,
    space_id: UUID,
    changes: list[tuple[Link | None, Link]],
    sources: list[UUID],
) -> None:
    """Journal every link created or retired by a save.

    :param dream: the owning pass
    :param space_id: the affected space
    :param changes: only rows returned by this save's link mutations
    :param sources: same-space evidence ids
    """
    for old, link in changes:
        source_revision = await _revision(link.from_engram_id)
        await DreamAction(
            dream_id=dream.id,
            position=await DreamAction.count().where(DreamAction.dream_id == dream.id),
            kind="link" if old is None else "unlink",
            space_id=space_id,
            engram_id=link.from_engram_id,
            link_id=link.id,
            version_before=old.version if old else None,
            version_after=link.version,
            revision_after=source_revision.id if source_revision else None,
            source_ids=list(set(sources + [link.from_engram_id, link.to_engram_id])),
            link_status_before=old.status if old else None,
            link_status_after=link.status,
        ).save()


async def _apply_one(
    principal: Principal, dream: Dream, plan: PlannedAction, reader: DreamReader
) -> bool:
    """Apply one version-checked action and journal its automatic link changes.

    :param principal: the dream's person
    :param dream: the journal header
    :param plan: the proposed action
    :param reader: recorded planning reads
    :returns: False when a later edit won
    :raises DreamRefused: for an invalid plan or source
    """
    if plan.kind not in dream.allowed_kinds:
        raise DreamRefused("kind_not_allowed")
    space = await resolve_writable_space(principal, plan.space)
    if space.owner_person_id != principal.person_id:
        raise DreamRefused("space_not_owned")
    current = None
    if plan.kind != "create":
        current = (
            await Engram.objects()
            .where(Engram.id == plan.engram_id)
            .lock_rows()
            .first()
        )
        if current is None or current.space_id != space.id:
            raise DreamRefused("subject_missing")
        if current.version != plan.expected_version:
            return False
    elif await get_engram(principal, plan.space, plan.path):
        return False
    checked_ids = (
        set(reader._versions)
        | set(plan.source_ids)
        | ({current.id} if current else set())
    )
    if (
        not plan.gather
        and checked_ids
        and await GatherProvenance.exists().where(
            GatherProvenance.engram_id.is_in(list(checked_ids))
        )
    ):
        raise DreamRefused("gather_owned")
    sources = set(plan.source_ids) if plan.gather else set(reader._versions)
    if not set(plan.source_ids).issubset(reader._versions):
        raise DreamRefused("source_space")
    if current:
        sources.add(current.id)
    if plan.merged_into:
        sources.add(plan.merged_into)
    if plan.target_id:
        sources.add(plan.target_id)
    found = (
        await Engram.select(Engram.id, Engram.space_id).where(
            Engram.id.is_in(list(sources))
        )
        if sources
        else []
    )
    if len(found) != len(sources) or any(row["space_id"] != space.id for row in found):
        raise DreamRefused("source_space")
    changes: list[tuple[Link | None, Link]] = []
    if plan.kind in {"create", "rewrite"}:
        if current and reader._versions.get(current.id) != plan.expected_version:
            raise DreamRefused("unread_subject")
        before = await _revision(current.id) if current else None
        if current and before is None:
            raise DreamRefused("history_missing")
        if plan.gather:
            from reef.dream_gather_checks import check_plan

            await check_plan(plan, current, reader, dream)
        try:
            tags = clean_tags(plan.tags) if plan.tags is not None else None
        except TagsRefused:
            raise DreamRefused("invalid_tags") from None
        saved = await save_engram(
            principal,
            plan.space,
            current.path if current else plan.path,
            plan.body,
            message="Dream",
            title=plan.title,
            tags=tags,
            expected_version=current.version if current else 0,
            channel="dream",
            via=None,
            new_id=plan.engram_id if plan.kind == "create" else None,
            link_changes=changes,
            dream_provenance=plan.gather,
        )
        after = await _revision(saved.id)
        await DreamAction(
            dream_id=dream.id,
            position=await DreamAction.count().where(DreamAction.dream_id == dream.id),
            kind=plan.kind,
            space_id=space.id,
            engram_id=saved.id,
            revision_before=before.id if before else None,
            revision_after=after.id,
            version_before=current.version if current else None,
            version_after=saved.version,
            source_ids=list(sources),
            merged_into=plan.merged_into,
        ).save()
        await _record_links(dream, space.id, changes, list(sources))
    elif plan.kind == "link":
        if plan.target_id is None or plan.target_id == current.id:
            raise DreamRefused("invalid_link")
        if plan.link_kind not in {
            "references",
            "supersedes",
            "contradicts",
            "derived_from",
            "about",
            "part_of",
        }:
            raise DreamRefused("invalid_link")
        if plan.link_kind == "supersedes":
            cycle = await Link.raw(
                "WITH RECURSIVE chain(id) AS (SELECT {}::uuid UNION "
                "SELECT l.to_engram_id FROM links l JOIN chain c ON l.from_engram_id = c.id "
                "WHERE l.kind = 'supersedes' AND l.status = 'active') SELECT id FROM chain WHERE id = {}",
                plan.target_id,
                current.id,
            )
            if cycle:
                raise DreamRefused("link_cycle")
        exists = await Link.exists().where(
            Link.from_engram_id == current.id,
            Link.to_engram_id == plan.target_id,
            Link.kind == plan.link_kind,
            Link.status == "active",
        )
        if exists:
            return False
        link = Link(
            from_engram_id=current.id,
            to_engram_id=plan.target_id,
            kind=plan.link_kind,
            source="dream",
            author_id=principal.person_id,
        )
        await link.save()
        changes.append((None, link))
        await _record_links(dream, space.id, changes, list(sources))
    else:
        link = await Link.objects().where(Link.id == plan.link_id).first()
        if link is None or link.from_engram_id != current.id or link.status != "active":
            return False
        # A link plan carries the link version separately from its source
        # engram version so a later independent link edit cannot be lost.
        if plan.link_version is None or plan.link_version != link.version:
            return False
        action = DreamAction(
            dream_id=dream.id,
            position=await DreamAction.count().where(DreamAction.dream_id == dream.id),
            kind="unlink",
            space_id=space.id,
            engram_id=current.id,
            link_id=link.id,
            version_before=link.version,
            version_after=link.version + 1,
            source_ids=list(sources | {link.to_engram_id}),
            link_status_before="active",
            link_status_after="superseded",
            revision_after=(await _revision(current.id)).id,
        )
        await action.save()
        result = await Link.raw(
            "SELECT reef_dream_link({}, false) AS changed", action.id
        )
        if not result[0]["changed"]:
            raise DreamRefused("link_changed")
    return True


async def structural_checks(dream: Dream) -> None:
    """Check caps, provenance and preserved facts from the actual journal and history.

    :param dream: an armed person's dream
    :raises DreamRefused: a closed reason code for the failed check
    """
    actions = await DreamAction.objects().where(DreamAction.dream_id == dream.id)
    links = [a.link_id for a in actions if a.link_id]
    if len(set(links)) != len(links):
        raise DreamRefused("repeated_link")
    if any(
        n > dream.max_actions for n in Counter(a.space_id for a in actions).values()
    ):
        raise DreamRefused("action_cap")
    if (
        dream.search_use_pairs < 200
        and sum(a.kind == "rewrite" for a in actions) > dream.small_cap
    ):
        raise DreamRefused("small_cap")
    writes = {
        a.engram_id: a.position for a in actions if a.kind in {"create", "rewrite"}
    }
    if any(
        a.link_id and a.engram_id in writes and a.position < writes[a.engram_id]
        for a in actions
    ):
        raise DreamRefused("action_order")
    for action in actions:
        if action.kind not in dream.allowed_kinds:
            raise DreamRefused("kind_not_allowed")
        sources = (
            await Engram.select(Engram.id, Engram.space_id).where(
                Engram.id.is_in(action.source_ids)
            )
            if action.source_ids
            else []
        )
        if len(sources) != len(set(action.source_ids)) or any(
            s["space_id"] != action.space_id for s in sources
        ):
            raise DreamRefused("source_space")
        if action.kind == "rewrite":
            before = await Revision.objects().get(Revision.id == action.revision_before)
            after = await Revision.objects().get(Revision.id == action.revision_after)
            destination = next(
                (
                    a
                    for a in actions
                    if a.engram_id == action.merged_into
                    and a.kind in {"create", "rewrite"}
                ),
                None,
            )
            merged = (
                await Revision.objects().get(Revision.id == destination.revision_after)
                if destination
                else None
            )
            if before is None or after is None:
                raise DreamRefused("history_missing")
            if action.merged_into and (
                merged is None
                or destination.space_id != action.space_id
                or not await Link.exists().where(
                    Link.from_engram_id == action.merged_into,
                    Link.to_engram_id == action.engram_id,
                    Link.kind == "supersedes",
                    Link.status == "active",
                )
            ):
                raise DreamRefused("merge_missing")
            kept = [*after.tags, *(merged.tags if merged else [])]
            # Compared as cleaned, because a save cleans the tags it is given.
            had, has = (
                {clean_tag(tag).lower() for tag in tags} for tags in (before.tags, kept)
            )
            if not had - {""} <= has:
                raise DreamRefused("facts_lost")
            old_text = before.title + "\n" + before.body
            new_text = after.title + "\n" + after.body
            moved = ""
            if merged:
                previous = (
                    await Revision.objects().get(
                        Revision.id == destination.revision_before
                    )
                    if destination.revision_before
                    else None
                )
                original = (
                    (previous.title + "\n" + previous.body).splitlines()
                    if previous
                    else []
                )
                written = (merged.title + "\n" + merged.body).splitlines()
                moved = "\n".join(
                    line
                    for op, _, _, start, end in SequenceMatcher(
                        a=original, b=written, autojunk=False
                    ).get_opcodes()
                    if op in {"insert", "replace"}
                    for line in written[start:end]
                )
            gathering = await revision_proof(after)
            if gathering and (await revision_proof(before)).get(
                "topic"
            ) != gathering.get("topic"):
                raise DreamRefused("gather_human_edited")
            if not gathering and missing_facts(old_text, new_text, moved):
                raise DreamRefused("facts_lost")


async def apply(
    principal: Principal,
    plans: list[PlannedAction],
    *,
    allowed_kinds: frozenset[str] = KINDS,
    reader: DreamReader | None = None,
    dream_id: UUID | None = None,
    refusal_code: str | None = None,
    independent_rewrites: bool = False,
    keep_planning: bool = False,
) -> dict:
    """Apply a prepared plan atomically, retaining only a reason when checks refuse it.

    :param principal: the person to run as
    :param plans: work prepared before entering this short transaction
    :param allowed_kinds: permitted primitives, including automatic link changes
    :param reader: the space-bound reader used to prepare the plan
    :param dream_id: an existing planning header with model usage already recorded
    :param refusal_code: closed planner failure code; apply no changes
    :param independent_rewrites: isolate each time rewrite and its automatic links
    :param keep_planning: apply one gather topic but leave its run header open
    :returns: dream id, status, reason code and number skipped
    """
    settings = get_settings().dream
    if not settings.enabled and dream_id is None:
        return {"status": "disabled"}
    async with transaction_scope():
        await arm(principal)
        # Acquire the typed graph lock only for plans that change typed edges,
        # before any row locks to preserve the ordinary save lock order.
        if any(p.kind in {"link", "unlink"} for p in plans):
            await lock_typed_links()
        dream = (
            await Dream.objects().where(Dream.id == dream_id).lock_rows().first()
            if dream_id
            else None
        )
        if dream_id and (dream is None or dream.status != "planning"):
            raise DreamRefused("not_planning")
        dream = dream or Dream(
            person_id=principal.person_id,
            allowed_kinds=sorted(allowed_kinds),
            max_actions=settings.max_actions,
            small_cap=settings.small_cap,
            search_use_pairs=await _pairs(),
        )
        await dream.save()
        await Dream.raw("SAVEPOINT dream_apply")
        skipped = 0
        exception_class = None
        try:
            if not settings.enabled:
                raise DreamRefused("dream_disabled")
            if refusal_code:
                raise DreamRefused(refusal_code)
            if (
                reader is None
                or reader.principal.person_id != principal.person_id
                or (plans and not reader._versions)
            ):
                raise DreamRefused("recorded_reads_required")
            if any(p.space != reader.space for p in plans):
                raise DreamRefused("source_space")
            space = await resolve_writable_space(principal, reader.space)
            if (
                space.owner_person_id != principal.person_id
                or space.id != reader.space_id
            ):
                raise DreamRefused("space_not_owned")
            await Dream.raw(
                "SELECT set_config('app.dream_space_id', {}, true)", str(space.id)
            )
            await Dream.raw(
                "SELECT set_config('app.dream_id', {}, true)", str(dream.id)
            )
            # One content write per target makes independent action undo
            # unambiguous; a planner must combine successive rewrites first.
            targets = [
                (p.space, p.engram_id or p.path)
                for p in plans
                if p.kind in {"create", "rewrite"}
            ]
            if len(set(targets)) != len(targets):
                raise DreamRefused("repeated_write")
            for plan in plans:
                if not independent_rewrites:
                    skipped += not await _apply_one(principal, dream, plan, reader)
                    continue
                if plan.kind != "rewrite":
                    raise DreamRefused("independent_rewrite_required")
                await Dream.raw("SAVEPOINT dream_note")
                try:
                    skipped += not await _apply_one(principal, dream, plan, reader)
                    await structural_checks(dream)
                except DreamRefused:
                    await Dream.raw("ROLLBACK TO SAVEPOINT dream_note")
                    skipped += 1
                finally:
                    await Dream.raw("RELEASE SAVEPOINT dream_note")
            await structural_checks(dream)
            if independent_rewrites:
                # The output version has already been assessed: unchanged
                # clauses and validated rewrites need no second paid pass.
                await Dream.raw(
                    "UPDATE dreams SET attempted_versions = ARRAY(SELECT DISTINCT unnest("
                    "attempted_versions || ARRAY(SELECT engram_id::text || ':' || version_after::text "
                    "FROM dream_actions WHERE dream_id = {} AND kind = 'rewrite'))) WHERE id = {}",
                    dream.id,
                    dream.id,
                )
            await Dream.raw(
                "SELECT set_config('app.dream_id', '', true), set_config('app.dream_space_id', '', true)"
            )
            await Dream.raw("RELEASE SAVEPOINT dream_apply")
            dream.applied_at = datetime.now().astimezone().replace(tzinfo=None)
            dream.checked_at = dream.applied_at
            dream.status = "applied"
        except Exception as error:  # noqa: BLE001 - roll back every failed batch; keep no error text
            await Dream.raw("ROLLBACK TO SAVEPOINT dream_apply")
            await Dream.raw("RELEASE SAVEPOINT dream_apply")
            dream.status = "refused"
            exception_class = (
                getattr(error, "exception_class", None) or type(error).__name__
            )
            dream.reason_code = (
                error.code
                if isinstance(error, DreamRefused)
                else "link_scope"
                if getattr(error, "sqlstate", None) == "PDR01"
                else "apply_failed"
            )
            dream.checked_at = datetime.now().astimezone().replace(tzinfo=None)
        if independent_rewrites:
            # Reload after any rollback too, so a failed apply cannot retain
            # a claim for an output version which was never committed.
            dream.attempted_versions = (
                await Dream.objects().get(Dream.id == dream.id)
            ).attempted_versions
        outcome, reason = dream.status, dream.reason_code
        if keep_planning:
            dream.status = "planning"
            dream.reason_code = None
            dream.checked_at = None
            dream.applied_at = None
        await dream.save()
    return {
        "dream": str(dream.id),
        "status": outcome,
        "reason_code": reason,
        "skipped": skipped,
        **({"exception_class": exception_class} if exception_class else {}),
    }


async def undo_actions(
    principal: Principal,
    dream_id: UUID,
    action_id: UUID | None = None,
    *,
    channel: str = "person",
) -> dict:
    """Undo writable actions in reverse order without overwriting later changes.

    Shared-space members act only on their visible, writable part of a dream.
    Callers presenting assistant requests must check staged consent first.

    :param principal: the person asking to undo
    :param dream_id: the dream to undo
    :param action_id: restrict undo to one action
    :param channel: the caller, assistant, person or system
    :returns: action ids with stable outcome codes
    :raises DreamRefused: when no requested action is writable
    """
    async with transaction_scope():
        await arm(principal)
        await lock_typed_links()
        writable = {
            r["space_id"]
            for r in await Membership.select(Membership.space_id).where(
                Membership.person_id == principal.person_id, Membership.role == "member"
            )
        }
        if not writable:
            raise DreamRefused("not_found")
        query = DreamAction.objects().where(
            DreamAction.dream_id == dream_id, DreamAction.space_id.is_in(list(writable))
        )
        if action_id:
            query = query.where(DreamAction.id == action_id)
        actions = await query.order_by(
            DreamAction.position, ascending=False
        ).lock_rows()
        if not actions:
            raise DreamRefused("not_found")
        results = []
        for action in actions:
            note = (
                "already_undone"
                if action.undone_at
                else await _undo_one(principal, action, channel)
            )
            if note != "already_undone":
                values = {DreamAction.undo_note: note}
                if note == "undone":
                    values.update(
                        {
                            DreamAction.undone_at: datetime.now()
                            .astimezone()
                            .replace(tzinfo=None),
                            DreamAction.undone_by: principal.person_id,
                        }
                    )
                await DreamAction.update(values).where(DreamAction.id == action.id)
            results.append({"action": str(action.id), "outcome": note})
        await Dream.raw("SELECT reef_dream_status({})", dream_id)
    return {"dream": str(dream_id), "actions": results}


async def _undo_one(principal: Principal, action: DreamAction, channel: str) -> str:
    """Restore one action's exact earlier content or link state.

    :param principal: the person making the undo
    :param action: a locked, writable action
    :param channel: who requested the undo
    :returns: a closed outcome code
    """
    if action.link_id:
        link = await Link.objects().where(Link.id == action.link_id).first()
        if link is None:
            return "subject_missing"
        source_revision = await _revision(link.from_engram_id)
        if source_revision is None or source_revision.id != action.revision_after:
            return "later_change"
        if action.link_status_before == "active" and await Link.exists().where(
            Link.from_engram_id == link.from_engram_id,
            Link.to_engram_id == link.to_engram_id,
            Link.kind == link.kind,
            Link.status == "active",
            Link.id != link.id,
        ):
            return "later_change"
        if action.link_status_before == "active" and link.kind == "supersedes":
            cycle = await Link.raw(
                "WITH RECURSIVE chain(id) AS (SELECT {}::uuid UNION "
                "SELECT l.to_engram_id FROM links l JOIN chain c ON l.from_engram_id = c.id "
                "WHERE l.kind = 'supersedes' AND l.status = 'active') SELECT id FROM chain WHERE id = {}",
                link.to_engram_id,
                link.from_engram_id,
            )
            if cycle:
                return "later_change"
        rows = await Link.raw("SELECT reef_dream_link({}, true) AS changed", action.id)
        return "undone" if rows[0]["changed"] else "later_change"
    current = (
        await Engram.objects().where(Engram.id == action.engram_id).lock_rows().first()
    )
    if current is None:
        return "subject_missing"
    revision = await _revision(current.id)
    if (
        current.version != action.version_after
        or revision is None
        or revision.id != action.revision_after
    ):
        return "later_change"
    if await DreamAction.exists().where(
        DreamAction.merged_into == current.id, DreamAction.undone_at.is_null()
    ):
        return "merge_still_uses_this"
    if action.kind == "create":
        # The bounded helper also sees links from other people's private
        # spaces. It reveals no link, and refuses removal when one exists.
        result = await DreamAction.raw(
            "SELECT reef_dream_remove({}) AS removed", action.id
        )
        return "undone" if result[0]["removed"] else "later_change"
    else:
        # Restore inferred links first, as whole-dream undo already does,
        # rather than leave active edges which no longer match the text.
        pending_links = await DreamAction.select(DreamAction.link_id).where(
            DreamAction.dream_id == action.dream_id,
            DreamAction.engram_id == action.engram_id,
            DreamAction.link_id.is_not_null(),
            DreamAction.undone_at.is_null(),
        )
        if pending_links and await Link.exists().where(
            Link.id.is_in([row["link_id"] for row in pending_links]),
            Link.source == "wikilink",
        ):
            return "links_still_use_this"
        before = (
            await Revision.objects()
            .where(Revision.id == action.revision_before)
            .first()
        )
        if before is None:
            return "history_missing"
        # Restore content without re-running link inference. Each link change
        # has its own version guard and journal action; inference here would
        # bypass those guards and could retire somebody else's later link.
        now = datetime.now().astimezone().replace(tzinfo=None)
        fields = index_fields(before.body)
        await Engram.update(
            {
                Engram.body: before.body,
                Engram.title: before.title,
                Engram.tags: before.tags,
                Engram.path: before.path,
                Engram.version: current.version + 1,
                Engram.updated_at: now,
                Engram.indexed_version: current.version + 1,
                Engram.linked_version: current.version + 1,
                **{getattr(Engram, key): value for key, value in fields.items()},
            }
        ).where(Engram.id == current.id)
        restored = Revision(
            engram_id=current.id,
            path=before.path,
            title=before.title,
            tags=before.tags,
            body=before.body,
            message="Undo dream",
            author_id=principal.person_id,
            channel=channel,
            created_at=now,
        )
        await restored.save()
        proof = await revision_proof(before)
        if proof:
            current.version += 1
            await record_gather(current, restored, proof)
        await Space.update({Space.version: Space.version + 1}).where(
            Space.id == action.space_id
        )
        await embedding.request(principal, current.id)
    return "undone"


async def late_check(principal: Principal, dream_id: UUID) -> dict:
    """Run structural checks after embedding, undoing the dream if a check fails.

    Search replay belongs to the next gate implementation. Embedding queues
    a separate check job through :func:`after_embedding`, so a gate failure
    cannot roll back vectors or their charge. There is no planning job.

    :param principal: the dream's person
    :param dream_id: an applied dream
    :returns: checked, or a reason and the outcomes of journal undo
    """
    async with transaction_scope():
        await arm(principal)
        await lock_typed_links()
        dream = await Dream.objects().where(Dream.id == dream_id).lock_rows().first()
        if dream is None:
            raise DreamRefused("not_found")
        if dream.status not in {"applied", "checked"}:
            return {"dream": str(dream_id), "status": dream.status}
        try:
            await structural_checks(dream)
        except DreamRefused as error:
            result = await undo_actions(principal, dream_id, channel="system")
            await Dream.update(
                {
                    Dream.reason_code: error.code,
                    Dream.late_checked_at: datetime.now()
                    .astimezone()
                    .replace(tzinfo=None),
                }
            ).where(Dream.id == dream_id)
            return {**result, "reason_code": error.code}
        dream.status = "checked"
        dream.late_checked_at = datetime.now().astimezone().replace(tzinfo=None)
        await dream.save()
        return {"dream": str(dream_id), "status": "checked"}


async def after_embedding(principal: Principal, engram_id: UUID, model_id: str) -> None:
    """Queue checks once all a dream's changed engrams have current vectors.

    Compare every section hash, not merely the existence of an old vector.
    Failed or capped embedding therefore cannot mark a dream checked. A
    later person's revision is left to that person's ordinary embedding job.

    :param principal: the embedding job's person
    :param engram_id: the engram the worker just embedded
    :param model_id: the model whose vectors were written
    """
    if not get_settings().dream.enabled:
        return
    await arm(principal)
    related = await DreamAction.select(DreamAction.dream_id).where(
        DreamAction.engram_id == engram_id,
        DreamAction.kind.is_in(["create", "rewrite"]),
    )
    if not related:
        return
    pending = await Dream.objects().where(
        Dream.id.is_in([row["dream_id"] for row in related]), Dream.status == "applied"
    )
    for dream in pending:
        actions = await DreamAction.objects().where(
            DreamAction.dream_id == dream.id,
            DreamAction.kind.is_in(["create", "rewrite"]),
        )
        for action in actions:
            engram = await Engram.objects().where(Engram.id == action.engram_id).first()
            if engram is None or engram.version != action.version_after:
                continue
            wanted = {
                piece.anchor: piece.content_hash
                for piece in sections.split(
                    engram.title or "",
                    engram.description or summary(engram.body),
                    engram.body,
                )
            }
            vectors = await EngramEmbedding.select(
                EngramEmbedding.section_anchor, EngramEmbedding.content_hash
            ).where(
                EngramEmbedding.engram_id == engram.id,
                EngramEmbedding.model_id == model_id,
            )
            if {
                row["section_anchor"]: row["content_hash"] for row in vectors
            } != wanted:
                break
        else:
            await jobs.enqueue(principal, jobs.CHECK_DREAM, (dream.id,))


async def availability(principal: Principal) -> dict:
    """Say whether a dream can run for this person, for the empty journal.

    A dream runs only when the server's switches are on and a space's owner
    allows outside AI there. Only the person's own spaces are read, by the
    names they use for them.

    :param principal: the reader
    :returns: whether this server dreams at all, how many of the person's
        spaces allow outside AI, and the spaces they own that do not
    """
    aliases = await alias_map(principal)
    rows = (
        await Space.select(
            Space.id, Space.owner_person_id, Space.allow_outside_model
        ).where(Space.id.is_in(list(aliases)))
        if aliases
        else []
    )
    return {
        "available": get_settings().dream.can_run,
        "allowed_spaces": sum(row["allow_outside_model"] for row in rows),
        "owned_spaces": sorted(
            aliases[row["id"]]
            for row in rows
            if row["owner_person_id"] == principal.person_id
            and not row["allow_outside_model"]
        ),
    }


async def journal(
    principal: Principal,
    since: datetime | None = None,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """List visible dreams and per-space counts, with ids and no engram text.

    Only the owner sees a header. A shared-space member gets a group made
    solely from the action rows visible in that space, never private totals.

    :param principal: the reader
    :param since: include dreams with activity since this moment
    :param limit: at most 100 dream groups per page
    :param offset: number of groups already read
    :returns: JSON-ready journal groups with action-level undo information
    """
    aliases = await alias_map(principal)
    cutoff = (
        since.astimezone().replace(tzinfo=None) if since and since.tzinfo else since
    )
    page = await Dream.raw(
        "WITH visible AS (SELECT id AS dream_id, started_at AS at FROM dreams "
        "UNION ALL SELECT dream_id, min(created_at) AS at FROM dream_actions GROUP BY dream_id), "
        "groups AS (SELECT dream_id, min(at) AS at FROM visible GROUP BY dream_id) "
        "SELECT dream_id, at FROM groups WHERE ({}::timestamp IS NULL OR at > {}::timestamp) "
        "ORDER BY at DESC, dream_id DESC LIMIT {} OFFSET {}",
        cutoff,
        cutoff,
        max(1, min(limit, 100)),
        max(0, offset),
    )
    if not page:
        return []
    ids = [row["dream_id"] for row in page]
    headers = await Dream.objects().where(Dream.id.is_in(ids))
    actions = (
        await DreamAction.objects()
        .where(DreamAction.dream_id.is_in(ids))
        .order_by(DreamAction.created_at, DreamAction.position, ascending=False)
    )
    subject_ids = list({action.engram_id for action in actions if action.engram_id})
    paths = (
        {
            row["id"]: row["path"]
            for row in await Engram.select(Engram.id, Engram.path).where(
                Engram.id.is_in(subject_ids)
            )
        }
        if subject_ids
        else {}
    )
    writable = {
        r["space_id"]
        for r in await Membership.select(Membership.space_id).where(
            Membership.person_id == principal.person_id, Membership.role == "member"
        )
    }
    groups = {
        d.id: {
            "dream": str(d.id),
            "at": d.started_at.isoformat(),
            "status": d.status,
            "reason_code": d.reason_code,
            "spaces": {},
            "actions": [],
        }
        for d in headers
    }
    for header in headers:
        skipped = {}
        for entry in header.refusals or []:
            parts = entry.split(":")
            if len(parts) == 3 and parts[0] == "gather" and parts[2].isdigit():
                skipped[parts[1]] = int(parts[2])
        if skipped:
            groups[header.id]["candidate_skips"] = skipped
    for action in actions:
        group = groups.setdefault(
            action.dream_id,
            {
                "dream": str(action.dream_id),
                "at": action.created_at.isoformat(),
                "status": "shared",
                "spaces": {},
                "actions": [],
            },
        )
        alias = aliases[action.space_id]
        counts = group["spaces"].setdefault(alias, {})
        counts[action.kind] = counts.get(action.kind, 0) + 1
        group["actions"].append(
            {
                "action": str(action.id),
                "kind": action.kind,
                "space": alias,
                "path": paths.get(action.engram_id),
                "engram_id": str(action.engram_id) if action.engram_id else None,
                "undone": action.undone_at is not None,
                "undo_note": action.undo_note,
                "can_undo": action.space_id in writable and action.undone_at is None,
            }
        )
    results = []
    for group in groups.values():
        group["can_undo"] = any(a["can_undo"] for a in group["actions"])
        group["undo"] = {
            "dream": group["dream"],
            "next": "Call undo with this dream, then confirm after the person says yes.",
        }
        results.append(group)
    by_id = {group["dream"]: group for group in results}
    return [by_id[str(row["dream_id"])] for row in page]
