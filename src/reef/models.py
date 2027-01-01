"""Piccolo table definitions for the reef store.

Three schema facts Piccolo cannot express in a table definition, and which
``reef.rls.constraint_statements`` therefore emits as raw DDL: the composite
key on ``memberships`` (Piccolo gives every table one surrogate primary key),
the ``(space_id, path)`` uniqueness of an engram, and the one-personal-space-per
-person invariant (a *partial* unique index on ``spaces.owner_person_id``,
which Piccolo has no syntax for). All three are constraints the database must
hold whatever the ORM believes, so they live next to the RLS policy DDL
rather than being dropped.
"""

from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from piccolo.columns import (
    JSONB,
    UUID,
    Array,
    BigInt,
    Boolean,
    Bytea,
    Column,
    Date,
    ForeignKey,
    Integer,
    OnDelete,
    Real,
    Timestamp,
    Timestamptz,
    Varchar,
)
from piccolo.columns.defaults.timestamp import TimestampNow
from piccolo.columns.defaults.timestamptz import TimestamptzNow
from piccolo.columns.reference import LazyTableReference
from piccolo.table import Table

from reef.db import DB
from reef.limits import (
    ARTIFACT_DESCRIPTION_CHARS,
    ARTIFACT_TITLE_CHARS,
    FILENAME_CHARS,
    FOLDER_NAME_CHARS,
    MIME_CHARS,
)


def utc_now() -> datetime:
    """Return the current instant as a naive UTC ``datetime``.

    Every ``Timestamp`` column in this schema is ``TIMESTAMP WITHOUT TIME
    ZONE``. Columns defaulted by the Postgres server take their value from
    the server's ``TimeZone`` setting, not from UTC -- correct only
    incidentally, when the server happens to run UTC. Columns whose value is
    later compared against client-computed time
    (:attr:`Promotion.created_at`, for nonce-expiry checks) use this
    client-side default instead, so the comparison is correct regardless of
    server locale.

    :returns: the current UTC instant, without tzinfo
    """
    return datetime.now(UTC).replace(tzinfo=None)


class SpaceKind(StrEnum):
    """The two kinds of space: one private per person, any number shared."""

    PERSONAL = "personal"
    SHARED = "shared"


class MemberRole(StrEnum):
    """What a membership grants. Invites choose; writes require MEMBER."""

    MEMBER = "member"
    VIEWER = "viewer"


class AttachmentStatus(StrEnum):
    """Upload lifecycle of an attachment's bytes."""

    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class TextStatus(StrEnum):
    """How far Reef got reading the text inside a file.

    Null on the row, not a member here, means the file was never looked at.
    The database holds the same list: ``attachments_text_status_known`` in
    :func:`reef.rls.file_text_statements`.
    """

    WAITING = "waiting"
    READ = "read"
    PARTLY_READ = "partly_read"
    UNREADABLE = "unreadable"
    NOT_READ = "not_read"


class Person(Table, tablename="persons", db=DB):
    """A human principal. Provider subject is durable identity; email binds it.

    The avatar lives in the row rather than the object store. It is capped at
    a size where that is cheap (see ``reef.web.routes_api.AVATAR_MAX_BYTES``),
    it is read on nearly every screen so a signed-URL round trip per face
    would be the dominant cost, and keeping it here means it travels with
    ``pg_dump`` — the same "leave with everything" property the engrams have.
    Attachments, which are unbounded and rarely read, stay in S3.
    """

    id = UUID(primary_key=True, default=uuid4)
    email = Varchar(unique=True)
    subject = Varchar(null=True, unique=True, default=None)
    display_name = Varchar()
    avatar_mime = Varchar(null=True, default=None)
    avatar_bytes = Bytea(null=True, default=None)
    invited_by_person_id = ForeignKey(
        "self", null=True, default=None, on_delete=OnDelete.set_null
    )
    created_at = Timestamp(default=TimestampNow())
    # Bumped to end all browser sessions, including legacy cookies which
    # have not yet been adopted into browser_sessions. See reef.web.session.
    session_epoch = Integer(default=0)
    # Set only by the launch exception in reef.opendoor. A row admitted that
    # way has no inviter, which on its own is indistinguishable from the
    # founding person's row -- this flag is the difference, and it is what
    # the seat ceiling is counted over.
    joined_open_door = Boolean(default=False)
    #: Version whose "what's new" this person has already read, or ``None``
    #: for somebody who has never opened the panel -- including everybody
    #: who predates it, who should see the dot exactly once. A column on
    #: ``persons`` rather than a table of its own: ``persons_self_select``
    #: and ``persons_self_update`` already say "yours and only yours", so
    #: this inherits the rule instead of restating it, and nothing has to
    #: be added to ``enable_statements``.
    last_seen_release = Varchar(null=True, default=None)
    # Null inherits the deployment default; explicit choices belong to the
    # searching person, including when searching a shared space.
    search_priming = Boolean(null=True, default=None)
    search_spreading = Boolean(null=True, default=None)
    search_semantic = Boolean(null=True, default=None)
    search_rerank = Boolean(null=True, default=None)
    search_file_text = Boolean(null=True, default=None)
    search_codes_first = Boolean(null=True, default=None)
    jumpstart_first_batch = UUID(null=True, default=None)


class AccountStorage(Table, tablename="account_storage", db=DB):
    """Owner-only usage; counters and allowance are writable only by the database."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, unique=True, on_delete=OnDelete.cascade)
    used_bytes = BigInt(default=0)
    limit_bytes = BigInt(default=5_000_000_000)


class BrowserSession(Table, tablename="browser_sessions", db=DB):
    """One revocable browser or native sign-in; the table name stays compatible."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    epoch = Integer(default=0)
    label = Varchar(length=100)
    remembered = Boolean(default=False)
    created_at = Timestamp(default=TimestampNow())
    last_seen_at = Timestamp(default=TimestampNow())
    revoked_at = Timestamp(null=True, default=None)


class Space(Table, tablename="spaces", db=DB):
    """A group of people. Every space has one accountable owner.

    ``slug`` is the name its creator chose, kept for provenance and as the
    alias offered to each new member. It is deliberately **not** unique: a
    globally unique space name is a cross-tenant namespace, which let anyone
    squat ``family`` or ``home`` for everybody and turned a collision into an
    existence oracle. What a person actually addresses a space by lives on
    their own membership row, unique per person -- see :class:`Membership`.
    """

    id = UUID(primary_key=True, default=uuid4)
    slug = Varchar()
    kind = Varchar(choices=SpaceKind)
    # null=False because the migrations made this column NOT NULL and
    # Piccolo's ForeignKey defaults to nullable. Unstated, the schema the
    # tests build is *laxer* than the one production runs, and this repo has
    # already paid once for tests proving a shape production does not have.
    # tests/test_migration_chain.py compares the two and fails on any new
    # instance of it.
    owner_person_id = ForeignKey(Person, null=False, on_delete=OnDelete.no_action)
    storage_bytes = BigInt(default=0)
    allow_outside_model = Boolean(default=False)
    version = Integer(default=0)


class Membership(Table, tablename="memberships", db=DB):
    """Who may see which space, what it grants, and what they call it.

    The real key is ``(person_id, space_id)``; Piccolo's surrogate ``id`` is
    an artefact, and the composite uniqueness is enforced by a raw
    constraint rather than by this definition.

    ``alias`` is the name this person addresses this space by, and it is the
    only name the tool surface accepts. It lives here rather than on
    ``spaces`` because the constraint that actually has to hold is "the
    aliases *one person* can reach are unique" -- which is
    ``UNIQUE (person_id, alias)``, an ordinary index, and is not expressible
    as a property of the space. Two people may each have a space called
    ``family`` without either knowing the other exists.
    """

    person_id = ForeignKey(Person)
    space_id = ForeignKey(Space)
    role = Varchar(choices=MemberRole, default=MemberRole.MEMBER.value)
    alias = Varchar()


class Engram(Table, tablename="engrams", db=DB):
    """A markdown engram within a space, optimistically versioned."""

    id = UUID(primary_key=True, default=uuid4)
    space_id = ForeignKey(Space, index=True)
    path = Varchar()
    title = Varchar()
    tags = Array(base_column=Varchar(), default=list)
    body = Varchar(length=None)
    version = Integer(default=0)
    created_at = Timestamp(default=TimestampNow())
    updated_at = Timestamp(default=TimestampNow())
    # What the index shows for this engram, derived from ``body`` when the engram
    # is saved -- see ``reef.context.index_fields``. They exist so that
    # building the index does not have to read every body.
    #
    # ``indexed_version`` is what makes them trustworthy. They describe the
    # body as it was at that version, and are used only while it equals
    # ``version``. A row written before these columns existed, or by any
    # future writer that forgets them, simply does not match, and the index
    # falls back to deriving the values from the body. Stale is impossible;
    # the worst case is slow.
    description = Varchar(length=None, null=True, default=None)
    size = Integer(null=True, default=None)
    reference_targets = Array(base_column=Varchar(length=None), null=True, default=None)
    indexed_version = Integer(null=True, default=None)
    # The version whose wiki links are in ``links``. Null on an engram saved
    # before links were stored; see reef.links.
    linked_version = Integer(null=True, default=None)


class Revision(Table, tablename="revisions", db=DB):
    """Append-only history: full engram state per write, not just the body."""

    id = UUID(primary_key=True, default=uuid4)
    engram_id = ForeignKey(Engram, index=True)
    path = Varchar()
    title = Varchar()
    tags = Array(base_column=Varchar(), default=list)
    body = Varchar(length=None)
    message = Varchar()
    author_id = ForeignKey(Person, null=True, default=None, on_delete=OnDelete.set_null)
    # Who made the change: assistant, person or system. Null on history that
    # predates the column.
    channel = Varchar(null=True, default=None)
    created_at = Timestamp(default=TimestampNow())


class JumpstartBatch(Table, tablename="jumpstart_batches", db=DB):
    """An immutable personal drop manifest and its durable reading spend."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    label = Varchar()
    manifest = Varchar(length=None)
    bonus_pages = Integer(default=0)
    uploaded_items = Array(base_column=Integer(), default=list)
    created_at = Timestamp(default=TimestampNow())
    removed_at = Timestamp(null=True, default=None)


class JumpstartEmbeddingSlot(Table, tablename="jumpstart_embedding_slots", db=DB):
    """A batch slot whose free embedding attempt survives file deletion."""

    id = UUID(primary_key=True, default=uuid4)
    batch_id = ForeignKey(JumpstartBatch, null=False, on_delete=OnDelete.cascade)
    item = Integer()


class Folder(Table, tablename="folders", db=DB):
    """A named folder for organizing files and artifacts inside one space.

    Database metadata only: filing, moving or renaming never changes an
    attachment's storage key or the address of a file or an artifact. Sibling names are unique
    within a parent without regard to case, and parent folders belong to
    the same space: see :func:`reef.folder_schema.statements`.
    """

    id = UUID(primary_key=True, default=uuid4)
    space_id = ForeignKey(Space, null=False, on_delete=OnDelete.cascade, index=True)
    parent_id = ForeignKey(
        "self", null=True, default=None, on_delete=OnDelete.cascade, index=True
    )
    name = Varchar(length=FOLDER_NAME_CHARS)
    created_at = Timestamp(default=TimestampNow())


class Attachment(Table, tablename="attachments", db=DB):
    """A file in object storage, described in text for context loading.

    ``text_status``, ``pages`` and ``text_error`` say how reading its text
    went: see :class:`TextStatus` and :class:`FilePage`. ``text_error`` is
    the name of an error class and nothing an error said, as on
    :class:`Job`.
    """

    id = UUID(primary_key=True, default=uuid4)
    space_id = ForeignKey(Space, index=True)
    engram_id = ForeignKey(Engram, null=True, default=None, on_delete=OnDelete.set_null)
    folder_id = ForeignKey(
        Folder, null=True, default=None, on_delete=OnDelete.set_null, index=True
    )
    object_key = Varchar(unique=True)
    filename = Varchar(length=FILENAME_CHARS, default="")
    mime = Varchar(length=MIME_CHARS)
    byte_size = Integer()
    description = Varchar(length=None)
    status = Varchar(choices=AttachmentStatus, default=AttachmentStatus.PENDING)
    created_at = Timestamp(default=TimestampNow())
    text_status = Varchar(choices=TextStatus, null=True, default=None)
    pages = Integer(null=True, default=None)
    text_error = Varchar(length=255, null=True, default=None)
    #: ``ready`` when a small picture of the file is stored, ``none`` when
    #: none can be made; NULL when nobody has tried yet.
    thumbnail_status = Varchar(length=255, null=True, default=None)
    jumpstart_batch = ForeignKey(JumpstartBatch, null=True, default=None)
    jumpstart_item = Integer(null=True, default=None)
    jumpstart_embedding_spent = Boolean(default=False)
    jumpstart_embedding_pieces = Integer(default=0)


class Promotion(Table, tablename="promotions", db=DB):
    """A prepared or completed share. The row is nonce and audit trail.

    ``section_text`` is None for a whole-engram share; for a section share it
    holds the exact extracted span, so confirm can verify the disclosure the
    user approved is the text that actually moves.
    """

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person)
    source_engram_id = ForeignKey(Engram)
    source_version = Integer()
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    dest_space_id = ForeignKey(Space, null=False)
    dest_path = Varchar()
    section_text = Varchar(length=None, null=True, default=None)
    created_at = Timestamp(default=utc_now)
    consumed_at = Timestamp(null=True, default=None)


class SpaceAppearance(Table, tablename="space_appearances", db=DB):
    """How one person has chosen to see one space.

    A space's colour and creature are derived from its alias, and this
    overrides that derivation *for one viewer only* -- two members of the
    same space can see it differently, and neither can restyle it for the
    other. That is why this is its own table rather than columns on
    ``spaces`` or ``memberships``.

    On ``spaces`` it would be shared, so changing it would be an act of
    administration and would mean widening the deliberately narrow
    column grant that today lets a member update nothing but ``version``.
    On ``memberships`` it would need a self-update policy on a table that
    also carries ``role`` -- and row security cannot say *which column*, so
    a viewer could promote themselves to member. Here there is simply
    nothing worth escalating to: every column is a preference, so a blanket
    "your own rows" policy is safe.

    Null means "not chosen": the alias-derived value stands. The composite
    uniqueness of ``(person_id, space_id)`` is a raw constraint, as on
    ``memberships``.
    """

    id = UUID(primary_key=True, default=uuid4)
    # Both NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    space_id = ForeignKey(Space, null=False)
    color = Varchar(null=True, default=None)
    glyph = Varchar(null=True, default=None)


class JobStatus(StrEnum):
    """Where a job is in its life."""

    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Job(Table, tablename="jobs", db=DB):
    """One piece of background work, done on behalf of one person.

    A row says *what* to do and for *whom*, by id only. It never carries
    content: no titles, no text, no paths. ``error`` holds the name of an
    exception class and nothing an exception might have said, because a
    message can quote the thing that failed.

    Under row security like every other table: a person sees and changes
    their own jobs and nobody else's. The worker finds the next job through
    ``reef_claim_job``, the one function allowed to look across people, and
    then does everything else armed as the job's person. See
    :func:`reef.rls.job_statements`.

    ``subject_ids`` names what the job is about. Empty means "everything of
    this person's", and a raw partial unique index keeps at most one such
    job queued per person and kind.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    kind = Varchar()
    subject_ids = Array(base_column=UUID(), default=list)
    status = Varchar(choices=JobStatus, default=JobStatus.QUEUED)
    attempts = Integer(default=0)
    run_after = Timestamp(default=TimestampNow())
    locked_by = Varchar(null=True, default=None)
    locked_at = Timestamp(null=True, default=None)
    error = Varchar(null=True, default=None)
    created_at = Timestamp(default=TimestampNow())
    finished_at = Timestamp(null=True, default=None)


class LinkKind(StrEnum):
    """What a link says about its two ends. A closed set."""

    REFERENCES = "references"
    SUPERSEDES = "supersedes"
    CONTRADICTS = "contradicts"
    DERIVED_FROM = "derived_from"
    ABOUT = "about"
    PART_OF = "part_of"


class LinkSource(StrEnum):
    """How a link came to exist."""

    AUTHOR = "author"
    WIKILINK = "wikilink"
    DREAM = "dream"
    IMPORT = "import"


class LinkStatus(StrEnum):
    """Whether a link counts. Only ``active`` links are shown or followed."""

    ACTIVE = "active"
    PROPOSED = "proposed"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class Link(Table, tablename="links", db=DB):
    """A connection somebody wrote from one engram to another.

    Every ``[[wiki link]]`` in an engram body becomes one row when the engram is
    saved. A link that leaves the body is marked ``superseded`` and kept, so
    the table also says what used to be connected and until when.

    A link is visible only to a reader who can read **both** ends. To anyone
    else it does not exist: not as a link, not as a backlink, not in a
    count. Row security enforces that, and it also refuses a link from a
    shared space into a personal one. See :func:`reef.rls.link_statements`.

    ``target_text`` is the target exactly as written, for a wiki link. It is
    what decides when the link is retired: by whether those words are still
    in the body, never by who happens to be saving.

    ``author_id`` is the person whose save made the link exist. That is
    usually whoever wrote the words. It is the creator of the *target*
    instead when the words were written first and the engram they name came
    later. Treat it as "who caused this row", not "who wrote this link",
    before showing it to anyone.

    ``from_anchor`` and ``to_anchor`` are unused today. They leave room for
    a link that points at a section rather than a whole engram.
    """

    id = UUID(primary_key=True, default=uuid4)
    version = Integer(default=1)
    # Both NOT NULL in the migrated schema; see Space.owner_person_id.
    from_engram_id = ForeignKey(Engram, null=False)
    to_engram_id = ForeignKey(Engram, null=False)
    from_anchor = Varchar(null=True, default=None)
    to_anchor = Varchar(null=True, default=None)
    kind = Varchar(choices=LinkKind, default=LinkKind.REFERENCES)
    source = Varchar(choices=LinkSource, default=LinkSource.WIKILINK)
    status = Varchar(choices=LinkStatus, default=LinkStatus.ACTIVE)
    target_text = Varchar(length=None, null=True, default=None)
    confidence = Real(null=True, default=None)
    valid_from = Timestamp(null=True, default=None)
    valid_to = Timestamp(null=True, default=None)
    recorded_at = Timestamp(default=TimestampNow())
    superseded_at = Timestamp(null=True, default=None)
    author_id = ForeignKey(Person, null=True, default=None, on_delete=OnDelete.set_null)


class AccessKind(StrEnum):
    """How a person used an engram. Only real use is recorded."""

    READ = "read"
    WRITE = "write"
    CORRECT = "correct"
    REMEMBER = "remember"
    WEB = "web"


class EngramAccess(Table, tablename="engram_access", db=DB):
    """One use of one engram by one person: the usage log.

    Recorded when a person, or an assistant acting for them, opens or
    writes an engram. Appearing in a search result or in the index is not use
    and is not recorded.

    A row names exactly one of an engram, a file or an artifact, by a raw
    constraint. The table keeps the name it had when it held engrams only.

    Strictly per person. One member's reading habits in a shared space are
    not another member's business, so a person sees their own rows and
    nobody else's. See :func:`reef.rls.usage_statements`.

    ``session_id`` groups the uses of one conversation. It is a digest of the
    app's id for the chat, or of the transport's session id, never the id
    itself, and is null where there is no session. ``client`` is the assistant,
    where Reef knows it. ``weight`` is how much the use counts toward
    activation.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    engram_id = ForeignKey(Engram, null=True, default=None)
    attachment_id = ForeignKey(
        Attachment, null=True, default=None, on_delete=OnDelete.cascade
    )
    artifact_id = ForeignKey(
        LazyTableReference("Artifact", module_path="reef.models"),
        null=True,
        default=None,
        on_delete=OnDelete.cascade,
    )
    via = Varchar(choices=AccessKind, default=AccessKind.READ)
    weight = Real(default=1.0)
    session_id = Varchar(null=True, default=None)
    client = Varchar(length=20, null=True, default=None)
    accessed_at = Timestamp(default=TimestampNow())


class SearchLog(Table, tablename="search_log", db=DB):
    """One search by one person: what they asked and which engrams came back.

    Kept to measure search on real questions. Together with the usage log
    it shows a miss: an engram the person opened in the same session that the
    search before it did not return.

    Strictly per person, like the usage log. The query text is what a person
    asked their own memory, so a person sees their own rows and nobody
    else's. See :func:`reef.rls.search_log_statements`.

    ``engram_ids`` holds the engrams returned, best first. It is a plain array,
    not a set of foreign keys: a deleted engram leaves its id behind, which
    names nothing. Rows older than :data:`reef.searchlog.RETENTION_DAYS`
    days are deleted.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    query = Varchar(length=None)
    engram_ids = Array(base_column=UUID())
    session_id = Varchar(null=True, default=None)
    searched_at = Timestamp(default=TimestampNow())


class Onboarding(Table, tablename="onboarding", db=DB):
    """One anonymous browser start, linked only on first account verification."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=True, default=None, unique=True)
    started = Timestamp(default=utc_now)
    entry = Varchar(default="unknown")
    verified = Timestamp(null=True, default=None)
    connected = Timestamp(null=True, default=None)
    saved = Timestamp(null=True, default=None)
    recalled = Timestamp(null=True, default=None)
    declined = Timestamp(null=True, default=None)
    confirmed = Timestamp(null=True, default=None)
    returned = Timestamp(null=True, default=None)
    returned_recall = Timestamp(null=True, default=None)
    second_client = Timestamp(null=True, default=None)
    first_client = Varchar(null=True, default=None)


class CallLog(Table, tablename="call_log", db=DB):
    """One call to one method by one person's assistant, or by the person.

    Kept to learn which tools assistants use and what they ask for that no
    tool serves, so Reef can be improved. Strictly per person, like the
    search log: a person sees their own rows and nobody
    else's, operators included. See :func:`reef.rls.call_log_statements`.

    ``reason`` is the assistant's own words for why it called, cut to
    :data:`reef.rls.CALL_LOG_MAX_REASON` characters. It never reaches Logfire
    or the app logs. ``writer`` is ``assistant``, ``person`` or ``system``.
    Rows older than :data:`reef.rls.CALL_LOG_DAYS` days are deleted.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    session_id = Varchar(null=True, default=None)
    method = Varchar()
    reason = Varchar(length=None, default="")
    writer = Varchar()
    duration_ms = Integer(default=0)
    returned = Integer(default=0)
    outcome = Varchar()
    called_at = Timestamp(default=TimestampNow())


class Vector(Column):
    """A pgvector ``vector`` column of any length.

    Only here so that Piccolo creates the column. Values are written and
    compared in raw SQL, as text cast to ``vector``: see
    :mod:`reef.embedding`.
    """

    value_type = str


class EngramEmbedding(Table, tablename="engram_embeddings", db=DB):
    """The vector of one piece of one engram, from one model.

    An engram is cut into pieces by :func:`reef.sections.split`. Each piece is
    embedded, and the vector is stored here. Sections have no rows of their
    own: this is the only place they exist.

    ``section_anchor`` names the piece within the engram, and is null for the
    engram as a whole. ``content_hash`` is the digest of exactly the text that
    was embedded, so an unchanged piece is never embedded again. ``model_id``
    and ``dims`` say which model made the vector: vectors of two models
    cannot be compared, and a query only ever reads its own model's rows.

    Derived data. It is rebuilt from the engrams and never restored. A piece
    is visible exactly when its engram is: see
    :func:`reef.rls.embedding_statements`.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    engram_id = ForeignKey(Engram, null=False)
    section_anchor = Varchar(length=None, null=True, default=None)
    model_id = Varchar()
    dims = Integer()
    content_hash = Varchar()
    embedding = Vector()
    created_at = Timestamp(default=TimestampNow())


class EmbeddingSpend(Table, tablename="embedding_spend", db=DB):
    """How many pieces were embedded for one person on one day.

    What the daily cap counts. It cannot be counted from
    ``engram_embeddings``: an engram rewritten a thousand times leaves a handful
    of rows there, and that rewriting is exactly what the cap is for.

    ``(person_id, day)`` is unique, by a raw constraint. Private to the
    person, like their jobs.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    day = Date()
    pieces = Integer(default=0)


class FilePage(Table, tablename="file_pages", db=DB):
    """The text of one page of one stored file.

    A page is a PDF page, an image or one frame of a TIFF, a slide or a
    sheet. A text format has no pages of its own: its text is cut between
    paragraphs into parts, and each part is a page. ``number`` counts from 1,
    and ``(attachment_id, number)`` is unique, by a raw constraint.

    ``reader`` names what read it, one of :data:`reef.rls.READERS`.
    ``model`` names the reader's model, where it has one, and ``confidence``
    is the reader's own, 0 to 100, where it gives one. A page with no words
    keeps empty ``text``: it was read and will not be read again.

    A generated ``search_vector`` column, which Piccolo cannot declare, is
    added by :func:`reef.search.search_statements`. A page is visible exactly
    when its file is: see :func:`reef.rls.file_text_statements`.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    attachment_id = ForeignKey(Attachment, null=False)
    number = Integer()
    text = Varchar(length=None, default="")
    reader = Varchar()
    model = Varchar(null=True, default=None)
    confidence = Real(null=True, default=None)
    read_at = Timestamp(default=TimestampNow())


class FileEmbedding(Table, tablename="file_embeddings", db=DB):
    """The vector of one chunk of one stored file, from one model.

    Built as :class:`EngramEmbedding` is. ``chunk_anchor`` is null for the
    whole-file chunk: filename, description and the start of the text. Every
    file has that one, so a file without text is still found by meaning.

    Derived data, rebuilt from the file and never restored. A vector is
    visible exactly when its file is: see
    :func:`reef.rls.file_text_statements`.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    attachment_id = ForeignKey(Attachment, null=False)
    chunk_anchor = Varchar(length=None, null=True, default=None)
    model_id = Varchar()
    dims = Integer()
    content_hash = Varchar()
    embedding = Vector()
    created_at = Timestamp(default=TimestampNow())


class ReadingSpend(Table, tablename="reading_spend", db=DB):
    """How much one reader read for one person on one day.

    What the daily page allowance counts. Token counts are for readers that
    charge by the token; a local reader leaves them at 0.

    ``(person_id, day, reader)`` is unique, by a raw constraint. Private to
    the person, like :class:`EmbeddingSpend`.
    """

    id = UUID(primary_key=True, default=uuid4)
    # NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    day = Date()
    reader = Varchar()
    pages = Integer(default=0)
    input_tokens = Integer(default=0)
    output_tokens = Integer(default=0)


class EngramHeat(Table, tablename="engram_heat", db=DB):
    """How readily one engram comes to mind for one person: its activation.

    Derived from the usage log and rebuilt from it, so nothing here is a
    source of truth. Per person, like the log it is computed from: the same
    engram has a different activation for each member of a shared space.

    ``(person_id, engram_id)`` is unique, by a raw constraint.
    """

    id = UUID(primary_key=True, default=uuid4)
    # Both NOT NULL in the migrated schema; see Space.owner_person_id.
    person_id = ForeignKey(Person, null=False)
    engram_id = ForeignKey(Engram, null=False)
    activation = Real()
    accesses = Integer()
    last_access = Timestamp()
    updated_at = Timestamp(default=TimestampNow())


class TestAccount(Table, tablename="test_accounts", db=DB):
    """A made-up account the operator has flagged for scripted conversations.

    A flagged person may reset their memory to a fixed state and hurry their
    queued jobs, through two functions, and their calls are left out of the
    call log's totals. Only the operator flags: a person reads their own row
    and nothing else, and no policy lets anyone add, change or remove one. See
    :func:`reef.rls.test_account_statements`.

    ``reset_at`` is when the account was last reset, or ``None``.
    """

    __test__ = False  # Not a pytest class, whatever its name says.

    person_id = ForeignKey(Person, primary_key=True, on_delete=OnDelete.cascade)
    flagged_at = Timestamptz(default=TimestamptzNow())
    reset_at = Timestamptz(null=True, default=None)


class UsedWriteToken(Table, tablename="used_write_tokens", db=DB):
    """A committed replacement confirmation, kept for one day.

    Only the SHA-256 digest is stored. The person and digest are unique
    together, so uniqueness checks cannot disclose another person's use.
    """

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    token_digest = Varchar(length=64)
    used_at = Timestamptz(default=TimestamptzNow())


class Dream(Table, tablename="dreams", db=DB):
    """One person's checked pass; identifiers, times and numbers only."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person)
    started_at = Timestamp(default=TimestampNow())
    applied_at = Timestamp(null=True, default=None)
    checked_at = Timestamp(null=True, default=None)
    late_checked_at = Timestamp(null=True, default=None)
    status = Varchar(default="planning")
    allowed_kinds = Array(base_column=Varchar(), default=list)
    search_use_pairs = Integer(default=0)
    max_actions = Integer(default=200)
    small_cap = Integer(default=10)
    reason_code = Varchar(null=True, default=None)
    input_tokens = BigInt(default=0)
    output_tokens = BigInt(default=0)
    cost_microusd = BigInt(default=0)
    duration_ms = BigInt(default=0)
    attempted_versions = Array(base_column=Varchar(), default=list)
    paused_until = Timestamp(null=True, default=None)
    space_id = UUID(null=True, default=None)
    thought_tokens = BigInt(null=True, default=None)
    requests = Integer(null=True, default=None)
    refusals = Array(base_column=Varchar(), null=True, default=None)


class DreamAction(Table, tablename="dream_actions", db=DB):
    """An ordered change, referring to history without duplicating text.

    Subject ids deliberately survive a forgotten engram or link. Space and
    dream foreign keys still erase the journal with the account or space.
    """

    id = UUID(primary_key=True, default=uuid4)
    dream_id = ForeignKey(Dream, index=True)
    position = Integer()
    kind = Varchar()
    space_id = ForeignKey(Space, index=True)
    engram_id = UUID(null=True, default=None, index=True)
    link_id = UUID(null=True, default=None)
    revision_before = UUID(null=True, default=None)
    revision_after = UUID(null=True, default=None)
    version_before = Integer(null=True, default=None)
    version_after = Integer(null=True, default=None)
    source_ids = Array(base_column=UUID(), default=list)
    merged_into = UUID(null=True, default=None)
    link_status_before = Varchar(null=True, default=None)
    link_status_after = Varchar(null=True, default=None)
    created_at = Timestamp(default=TimestampNow())
    undone_at = Timestamp(null=True, default=None)
    undone_by = UUID(null=True, default=None)
    undo_note = Varchar(null=True, default=None)


class GatherProvenance(Table, tablename="gather_provenance", db=DB):
    """Generated versions and topic tombstones, surviving engram removal."""

    id = UUID(primary_key=True, default=uuid4)
    engram_id = UUID(index=True)
    version = Integer()
    revision_id = UUID(index=True)
    space_id = ForeignKey(Space, index=True)
    topic = Varchar()
    evidence = JSONB(default={})


class ArtifactKind(StrEnum):
    """What an artifact's source is written in. It never changes."""

    HTML = "html"
    SVG = "svg"
    MERMAID = "mermaid"
    MARKDOWN = "markdown"
    REACT = "react"
    SLIDES = "slides"
    SHEET = "sheet"


class Artifact(Table, tablename="artifacts", db=DB):
    """Something an assistant made, such as a page or a chart, kept in a space.

    Not an engram, and never read as memory. The row holds what its latest
    version says of itself; the sources are in :class:`ArtifactVersion`.
    Search reads a generated ``search_vector`` made from the title and the
    description, see :func:`reef.artifact_schema.artifact_statements`.
    """

    id = UUID(primary_key=True, default=uuid4)
    space_id = ForeignKey(Space, null=False, on_delete=OnDelete.cascade)
    folder_id = ForeignKey(
        Folder, null=True, default=None, on_delete=OnDelete.set_null, index=True
    )
    title = Varchar(length=ARTIFACT_TITLE_CHARS)
    kind = Varchar(length=20, choices=ArtifactKind)
    description = Varchar(length=ARTIFACT_DESCRIPTION_CHARS)
    version = Integer(default=1)
    created_at = Timestamp(default=TimestampNow())
    updated_at = Timestamp(default=TimestampNow())
    shares_blocked_at = Timestamp(null=True, default=None)


class ItemKind(StrEnum):
    """What can be kept in a space. The kind of a thing never changes."""

    ENGRAM = "engram"
    FILE = "file"
    ARTIFACT = "artifact"


class Item(Table, tablename="items", db=DB):
    """What engrams, files and artifacts have in common: one row for each.

    The row has the id of its engram, file or artifact. The database keeps it
    by itself, see :mod:`reef.item_schema`. The application may change one
    thing: the ``tags`` of a file or an artifact. Those of an engram are changed
    on the engram, which has a history, and the database copies them here.

    A ``search_vector`` of the tags, which Piccolo does not know, is kept by a
    trigger.
    """

    id = UUID(primary_key=True, default=uuid4)
    space_id = ForeignKey(Space, null=False, on_delete=OnDelete.cascade, index=True)
    storage_bytes = BigInt(default=0)
    kind = Varchar(length=20, choices=ItemKind)
    tags = Array(base_column=Varchar(), default=list)
    folder_id = ForeignKey(
        Folder, null=True, default=None, on_delete=OnDelete.set_null, index=True
    )


class ArtifactVersion(Table, tablename="artifact_versions", db=DB):
    """One version of an artifact, complete. Never updated."""

    id = UUID(primary_key=True, default=uuid4)
    artifact_id = ForeignKey(Artifact, null=False, on_delete=OnDelete.cascade)
    number = Integer()
    title = Varchar(length=ARTIFACT_TITLE_CHARS)
    description = Varchar(length=ARTIFACT_DESCRIPTION_CHARS)
    source = Varchar(length=None)
    keeps_data = Boolean(default=False)
    message = Varchar(length=None)
    author_id = ForeignKey(Person, null=True, default=None, on_delete=OnDelete.set_null)
    channel = Varchar(null=True, default=None)
    created_at = Timestamp(default=TimestampNow())


class ArtifactSource(Table, tablename="artifact_sources", db=DB):
    """An engram the assistant says it used for one version of an artifact.

    ``engram_id`` is null once that engram is deleted.
    """

    id = UUID(primary_key=True, default=uuid4)
    artifact_version_id = ForeignKey(
        ArtifactVersion, null=False, on_delete=OnDelete.cascade
    )
    engram_id = ForeignKey(Engram, null=True, default=None, on_delete=OnDelete.set_null)
    engram_version = Integer()


class ArtifactShare(Table, tablename="artifact_shares", db=DB):
    """One revocable grant to a verified address or a bearer link."""

    id = UUID(primary_key=True, default=uuid4)
    artifact_id = ForeignKey(Artifact, null=False, on_delete=OnDelete.cascade)
    recipient_email = Varchar(length=254, null=True, default=None)
    token_hash = Varchar(length=64, null=True, default=None)
    level = Varchar(length=20, default="view")
    version = Integer(null=True, default=None)
    expires_at = Timestamp(null=True, default=None)
    created_by = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    created_at = Timestamp(default=TimestampNow())
    stopped_at = Timestamp(null=True, default=None)

    shows_data = Boolean(default=False)
    comment_from_version = Integer(default=1)


class ArtifactComment(Table, tablename="artifact_comments", db=DB):
    """One immutable comment; state changes live on the thread's root."""

    id = UUID(primary_key=True, default=uuid4)
    artifact_id = ForeignKey(Artifact, null=False, on_delete=OnDelete.cascade)
    version = Integer()
    author_id = ForeignKey(Person, null=True, default=None, on_delete=OnDelete.set_null)
    author_email = Varchar(length=254, null=True, default=None)
    text = Varchar(length=None)
    quote = Varchar(length=None, null=True, default=None)
    root_id = UUID(null=True, default=None)
    reply_to = UUID(null=True, default=None)
    created_at = Timestamp(default=TimestampNow())
    resolved_at = Timestamp(null=True, default=None)
    state_changed_at = Timestamp(null=True, default=None)
    state_changed_by = ForeignKey(
        Person, null=True, default=None, on_delete=OnDelete.set_null
    )
    state_changed_email = Varchar(length=254, null=True, default=None)


class ArtifactData(Table, tablename="artifact_data", db=DB):
    """One private or shared value, accessible only through storage functions."""

    id = UUID(primary_key=True, default=uuid4)
    artifact_id = ForeignKey(Artifact, null=False, on_delete=OnDelete.cascade)
    person_id = ForeignKey(Person, null=True, default=None, on_delete=OnDelete.cascade)
    key = Varchar(length=200)
    value = Varchar(length=None)
    updated_at = Timestamp(default=TimestampNow())
    written_by = ForeignKey(
        Person, null=True, default=None, on_delete=OnDelete.set_null
    )


class ArtifactDataConsent(Table, tablename="artifact_data_consents", db=DB):
    """Permission for one version author, or one version whose author left."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    artifact_id = ForeignKey(Artifact, null=False, on_delete=OnDelete.cascade)
    author_id = ForeignKey(Person, null=True, default=None, on_delete=OnDelete.cascade)
    version = Integer(null=True, default=None)


class ArtifactDataRate(Table, tablename="artifact_data_rates", db=DB):
    """A bounded request counter per existing person, shared by every artifact."""

    person_id = ForeignKey(
        Person, primary_key=True, null=False, on_delete=OnDelete.cascade
    )
    started_at = Timestamp(default=TimestampNow())
    calls = Integer(default=0)


class SharedInvitation(Table, tablename="shared_invitations", db=DB):
    """Private recipient milestones; not a delivery or teammate-read receipt."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    inviter_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    contributor_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    space_id = ForeignKey(Space, null=False, on_delete=OnDelete.cascade)
    note_id = ForeignKey(Engram, null=False, on_delete=OnDelete.cascade)
    offered = Timestamp(default=utc_now)
    accepted = Timestamp(null=True, default=None)
    first_reuse = Timestamp(null=True, default=None)
    returned = Timestamp(null=True, default=None)


class SharedNoteWeek(Table, tablename="shared_note_weeks", db=DB):
    """One deliberate reader-note-week, not a browsing event stream."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    contributor_id = ForeignKey(Person, null=False, on_delete=OnDelete.cascade)
    space_id = ForeignKey(Space, null=False, on_delete=OnDelete.cascade)
    note_id = ForeignKey(Engram, null=False, on_delete=OnDelete.cascade)
    week = Timestamp(default=utc_now)
    opened = Timestamp(default=utc_now)
    version = Integer()
    confirmed = Timestamp(null=True, default=None)
    declined = Timestamp(null=True, default=None)


class WorkloadEvent(Table, tablename="workload_events", db=DB):
    """Bounded operational counters; deleting a person keeps anonymous totals."""

    id = UUID(primary_key=True, default=uuid4)
    person_id = ForeignKey(Person, null=True, on_delete=OnDelete.set_null)
    kind = Varchar(length=16, default="work")
    created_at = Timestamp(default=TimestampNow())
    upload_at = Timestamp(null=True, default=None)
    upload_bytes = BigInt(default=0)


class WorkloadLease(Table, tablename="workload_leases", db=DB):
    """Short operation leases, never a transport connection lifetime."""

    id = UUID(primary_key=True, default=uuid4)
    event_id = ForeignKey(WorkloadEvent, null=False, on_delete=OnDelete.cascade)
    expires_at = Timestamp()
    uploading = Boolean(default=False)


TABLES = [
    Person,
    WorkloadEvent,
    WorkloadLease,
    BrowserSession,
    AccountStorage,
    Space,
    Membership,
    Engram,
    Revision,
    JumpstartBatch,
    JumpstartEmbeddingSlot,
    Folder,
    Attachment,
    Promotion,
    SpaceAppearance,
    Job,
    Link,
    EngramHeat,
    SearchLog,
    Onboarding,
    CallLog,
    EngramEmbedding,
    EmbeddingSpend,
    FilePage,
    FileEmbedding,
    ReadingSpend,
    TestAccount,
    UsedWriteToken,
    Dream,
    DreamAction,
    GatherProvenance,
    Artifact,
    Item,
    # After what it refers to.
    EngramAccess,
    ArtifactVersion,
    ArtifactSource,
    ArtifactShare,
    ArtifactComment,
    ArtifactData,
    ArtifactDataConsent,
    ArtifactDataRate,
    SharedInvitation,
    SharedNoteWeek,
]
