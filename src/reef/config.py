import os
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    AliasChoices,
    BaseModel,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

#: What the names of settings start with.
PREFIX = "REEF_"


def _group(prefix: str) -> SettingsConfigDict:
    """Return the configuration of one group of settings.

    :param prefix: what the group's variable names start with
    :returns: the pydantic-settings configuration
    """
    return SettingsConfigDict(env_prefix=prefix)


class DatabaseSettings(BaseSettings):
    """Where the data is."""

    model_config = _group(f"{PREFIX}DATABASE_")

    url: str = Field(
        "postgresql://reef:reef@localhost:5433/reef",
        description="The database, when Railway's DATABASE_URL is not set.",
    )
    test_url: str = Field(
        "postgresql://reef:reef@localhost:5433/reef_test",
        validation_alias=f"{PREFIX}TEST_DATABASE_URL",
        description="The database the test suite empties and fills.",
    )
    migration_url: str = Field(
        "",
        validation_alias=f"{PREFIX}MIGRATION_DATABASE_URL",
        description=(
            "A role that may change the schema. Empty: the app's own role. "
            "See Settings.migration_dsn."
        ),
    )


class EngramSettings(BaseSettings):
    """How big an engram may be."""

    model_config = _group(PREFIX)

    max_chars: int = Field(
        200_000,
        ge=1_000,
        # The first choice is the name; the second is what it was called
        # before engrams, still set on deployments. The first wins.
        validation_alias=AliasChoices(
            f"{PREFIX}ENGRAM_MAX_CHARS", f"{PREFIX}PAGE_MAX_CHARS"
        ),
        description="The longest engram, in characters.",
    )


class IndexSettings(BaseSettings):
    """How much of the index an assistant receives at once."""

    model_config = _group(f"{PREFIX}INDEX_")

    # Leave room for the protocol and persona below clients' tool-result limits.
    budget_chars: int = Field(
        16_000,
        ge=256,
        description="The index character budget, excluding protocol and persona.",
    )


class FileSettings(BaseSettings):
    """Stored files and the bucket that holds them."""

    model_config = _group(f"{PREFIX}S3_")

    endpoint: str = Field("", description="The S3-compatible bucket's address.")
    bucket: str = Field("", description="The bucket's name.")
    access_key: str = Field("", description="The bucket's access key. Secret.")
    secret_key: str = Field("", description="The bucket's secret key. Secret.")
    max_bytes: int = Field(
        100_000_000,
        ge=1,
        validation_alias=f"{PREFIX}FILE_MAX_BYTES",
        description="The largest file that may be stored.",
    )
    signed_url_ttl_seconds: int = Field(
        300,
        ge=1,
        le=86_400,
        validation_alias=f"{PREFIX}SIGNED_URL_TTL_SECONDS",
        description="How long a link to a stored file works.",
    )


class WebSettings(BaseSettings):
    """The site and the web app."""

    model_config = _group(PREFIX)

    base_url: str = Field(
        "", description="Where this reef is reached, without a trailing slash."
    )
    view_origin: str = Field(
        "",
        description="The separate artifact viewer origin, such as https://view.reefwith.me. Empty: show source only.",
    )
    session_secret: str = Field(
        "", description="Seals the web app's session cookie. Secret."
    )
    static_dir: str = Field("frontend/dist", description="The built web app.")
    site_dir: str = Field("site", description="The public pages.")
    glama_maintainer_email: str = Field(
        "",
        description=(
            "Claims this deployment's Glama listing at "
            "/.well-known/glama.json. Unset: the route answers 404, the "
            "honest answer for a deployment nobody has claimed."
        ),
    )

    @field_validator("view_origin")
    @classmethod
    def _bare_origin(cls, value: str, info: ValidationInfo) -> str:
        """Accept an origin only, because the app compares messages with it.

        :param value: the configured value
        :param info: the settings read before it, among them the main address
        :returns: the origin without a trailing slash, or empty
        :raises ValueError: when it lacks a scheme or host, holds a path, or
            names the main site, which would then answer 404 to everything
        """
        origin = value.strip().rstrip("/")
        url = urlsplit(origin)
        if origin and origin != f"{url.scheme}://{url.netloc}":
            raise ValueError("use only a scheme and a host, as in https://view.example")
        if origin and url.hostname == urlsplit(info.data.get("base_url", "")).hostname:
            raise ValueError("use another host than REEF_BASE_URL")
        return origin


class DoorSettings(BaseSettings):
    """The launch exception: sign-up without an invitation, for a while.

    An explicit cohort, seat ceiling, hourly ceiling and closing date are
    required. Every default keeps the door closed.
    """

    model_config = _group(f"{PREFIX}OPEN_")

    seats: int = Field(0, ge=0, description="How many people may still come in.")
    until: str = Field("", description="When the door closes, as an ISO date.")
    cohort: str = Field(
        "",
        description="Exact verified emails, comma-separated; * explicitly allows all.",
    )
    per_hour: int = Field(
        0,
        ge=0,
        description="Maximum new personal accounts in a rolling hour; 0 closes.",
    )


class WorkloadSettings(BaseSettings):
    """Optional shared budgets for database-identified public accounts."""

    model_config = SettingsConfigDict(env_prefix="REEF_WORKLOAD_")
    enabled: bool = Field(
        default=False,
        description="Enable shared foreground budgets for existing public-account principals; defaults off.",
    )
    person_minute: int = Field(
        default=20,
        ge=1,
        le=10000,
        description="Public requests per person per rolling minute.",
    )
    total_minute: int = Field(
        default=120,
        ge=1,
        le=10000,
        description="Public requests across all principals per rolling minute.",
    )
    person_day: int = Field(
        default=500,
        ge=1,
        le=100000,
        description="Public requests per person per UTC day.",
    )
    total_day: int = Field(
        default=3000,
        ge=1,
        le=100000,
        description="Public requests across all principals per UTC day.",
    )
    person_active: int = Field(
        default=2,
        ge=1,
        le=100,
        description="Active foreground operations per public principal.",
    )
    total_active: int = Field(
        default=8,
        ge=1,
        le=100,
        description="Active foreground operations across public principals.",
    )
    person_uploads: int = Field(
        default=1,
        ge=1,
        le=100,
        description="Active raw upload operations per public principal.",
    )
    total_uploads: int = Field(
        default=2,
        ge=1,
        le=100,
        description="Active raw upload operations across public principals.",
    )
    person_bytes: int = Field(
        default=5000000000,
        ge=1,
        le=1000000000000,
        description="Raw upload bytes per public principal per rolling 14 days; deletion does not refund.",
    )
    total_bytes: int = Field(
        default=60000000000,
        ge=1,
        le=1000000000000,
        description="Raw upload bytes across public principals per rolling 14 days, including deleted accounts.",
    )
    total_day_bytes: int = Field(
        default=10000000000,
        ge=1,
        le=1000000000000,
        description="Raw upload bytes across public principals per UTC day.",
    )
    seconds: int = Field(
        default=120,
        ge=1,
        le=600,
        description="Foreground deadline in seconds; lease expiry adds 30 seconds for cleanup.",
    )

    person_exports: int = Field(
        default=2,
        ge=1,
        le=100,
        description="Public export starts per person per UTC day, independent of ordinary work.",
    )
    total_exports: int = Field(
        default=12,
        ge=1,
        le=1000,
        description="Public aggregate export starts per UTC day.",
    )
    person_export_active: int = Field(
        default=1, ge=1, le=10, description="Active exports per public principal."
    )
    total_export_active: int = Field(
        default=2, ge=1, le=10, description="Active exports across public principals."
    )

    person_status_minute: int = Field(
        default=120,
        ge=1,
        le=10000,
        description="Bounded authenticated status/bootstrap requests per person per rolling minute.",
    )
    total_status_minute: int = Field(
        default=600,
        ge=1,
        le=10000,
        description="Bounded public status/bootstrap requests per rolling minute; no daily status counter.",
    )
    person_status_active: int = Field(
        default=8,
        ge=1,
        le=100,
        description="Active bounded status/bootstrap requests per public principal.",
    )
    total_status_active: int = Field(
        default=32,
        ge=1,
        le=100,
        description="Active bounded status/bootstrap requests across public principals.",
    )


class AuthSettings(BaseSettings):
    """Sign-in, and reef as an OAuth server for assistants.

    See docs/runbook.md, "reef as authorization server". The OAuth proxy
    settings are read only when the WorkOS MCP client id and secret select
    the proxy in :func:`reef.server._build_auth`.
    """

    model_config = _group(PREFIX)

    workos_client_id: str = Field(
        "", validation_alias="WORKOS_CLIENT_ID", description="WorkOS sign-in."
    )
    workos_authkit_domain: str = Field(
        "",
        validation_alias="WORKOS_AUTHKIT_DOMAIN",
        description="The WorkOS AuthKit domain.",
    )
    workos_mcp_client_id: str = Field(
        "",
        validation_alias="WORKOS_MCP_CLIENT_ID",
        description="The WorkOS client assistants sign in through.",
    )
    workos_mcp_client_secret: str = Field(
        "",
        validation_alias="WORKOS_MCP_CLIENT_SECRET",
        description="Its secret. Secret.",
    )
    jwt_signing_key: str = Field(
        "",
        description=(
            "Signs reef-issued tokens and keys the OAuth store's encryption. "
            "Secret. Explicit, never derived from the WorkOS client secret: "
            "a rotation of that would silently invalidate every token."
        ),
    )
    oauth_store_dir: str = Field(
        "", description="Where OAuth state lives. Production: the volume."
    )
    allowed_client_redirects: str = Field(
        "",
        description=(
            "Comma-separated redirect patterns assistants may register. "
            "Empty: the default allowlist in reef.server."
        ),
    )


class DevSettings(BaseSettings):
    """Escape hatches for local development. Never set in production.

    Read as strictly as before they were settings: the exact upper-case name
    and, for the switch, the exact value ``1``. Other groups match names in
    any case, as pydantic-settings does; this one opens an authentication
    bypass, so ``reef_dev_insecure`` or `` 1`` must not.
    """

    model_config = SettingsConfigDict(case_sensitive=True)

    insecure: bool = Field(
        False,
        validation_alias=f"{PREFIX}DEV_INSECURE",
        description=(
            "Admit an HTTP connection without a token, as the dev person. "
            "On only when set to exactly 1."
        ),
    )

    @field_validator("insecure", mode="before")
    @classmethod
    def _exactly_one(cls, value: object) -> bool:
        """Switch the escape hatch on for ``1`` and nothing else.

        It was read that way before it became a setting. ``true`` or ``yes``
        must not open it now where they did not before.

        :param value: the raw value
        :returns: whether the hatch is open
        """
        return value is True or value == "1"

    principal_email: str = Field(
        "",
        validation_alias=f"{PREFIX}DEV_PRINCIPAL_EMAIL",
        description="Who a connection without a token is, in development.",
    )


class WorkerSettings(BaseSettings):
    """The background worker."""

    model_config = _group(f"{PREFIX}WORKER_")

    poll_seconds: float = Field(
        5.0, gt=0, description="How long it waits before looking again when idle."
    )


class SearchSettings(BaseSettings):
    """How search ranks. See :mod:`reef.search`.

    The numbers marked measured were chosen with the benchmark in
    ``scripts/eval``. Change one only with a new measurement.
    """

    model_config = _group(f"{PREFIX}SEARCH_")

    priming: bool = Field(
        False,
        description="Default for session priming; each account can override it in Memory settings.",
    )
    spreading: bool = Field(
        False,
        description="Default for linked-match spreading; each account can override it in Memory settings.",
    )
    activation: bool = Field(
        False,
        description=(
            "Let the reader's own recent and frequent use of an engram, file or artifact lift it "
            "a little in their searches. A server switch, with no choice per "
            "account. Not measured (RUG-155)."
        ),
    )
    parts: bool = Field(
        False,
        description="Enable bounded engram part refs in recall and open; a server-only switch, off by default (RUG-158).",
    )
    codes_first: bool = Field(
        True,
        description=(
            "Default for typed codes first; each account can override it in "
            "Memory settings. A word hit that holds a code typed in the question "
            "keeps its word place in the merge. On since 2 December 2026 (RUG-104)."
        ),
    )
    priming_lift: float = Field(
        0.3,
        ge=0,
        description="The largest lift from earlier results, starting at 0.3 until the test sets decide.",
    )
    spreading_lift: float = Field(
        0.3,
        ge=0,
        description="The largest lift from links, starting at 0.3 until the test sets decide.",
    )
    activation_lift: float = Field(
        0.3,
        ge=0,
        description="The largest lift from the reader's own use. Not measured.",
    )
    log: bool = Field(
        False,
        description=(
            "Log searches for 90 days. Off unless switched on: the privacy "
            "page promises that people are told first."
        ),
    )
    max_results: int = Field(
        50, ge=1, le=200, description="The most results one search returns."
    )
    fusion_depth: int = Field(
        50,
        ge=1,
        le=500,
        description="How many results of each ranking take part in the fusion.",
    )
    # A result scores 1 / (k + place) in each ranking. With 60, place 1 is
    # worth 1.8 times place 50, so standing in both rankings counts most.
    # Measured on 1 December 2026, first five results:
    #
    #   k     eval world (284)  cross-language (26)  benchmark (100)  private (40)
    #   60    244               10                   69%              100%
    #   20    253               16                   70%              100%
    #   10    261               23                   69%              100%
    #   5     259               23                   74%              100%
    #
    # With the code family added (21 questions that type a code), measured on
    # 2 December 2026: k 20 finds 274 of 305, k 10 282 and k 5 280; typed
    # codes are 18 of 21 first at every k.
    #
    # 10 since 2 December 2026, together with "typed codes first" on by
    # default: below 20 a typed identifier can otherwise fall behind
    # (test_the_engram_with_the_exact_words_is_not_pushed_out). See
    # docs/eval/2026-12-01-fusion-eval-world.md and 2026-12-02-typed-codes.md.
    rrf_k: int = Field(
        10,
        ge=1,
        description=(
            "Measured. The constant of reciprocal rank fusion: the smaller, the "
            "more a high place in one ranking counts against standing in both."
        ),
    )
    # Measured through the product code on 19 November 2026, on the benchmark
    # in scripts/eval and on a private set of real engrams. Share of questions
    # with a right engram in the first five results:
    #
    #   weight     benchmark  private
    #   keywords   37.5%      80.0%
    #   1          47.0%      92.5%
    #   2          46.8%      100%
    #   3          46.0%      100%
    semantic_weight: float = Field(
        2.0,
        ge=0,
        description=(
            "Measured. How much a place in the meaning ranking counts, against "
            "1 for a place in the keyword ranking."
        ),
    )
    files_in_five: int = Field(
        3,
        ge=0,
        le=5,
        description=(
            "With reading on, the most files among every five results. 5 is no limit."
        ),
    )
    # Somebody who types an identifier or a name wants the engram that has
    # it. In a whole question, holding every word says little: treating
    # those engrams as sure as well found 44.0% of benchmark questions, against
    # 46.0% without (19 November 2026).
    sure_words: int = Field(
        3,
        ge=0,
        description=(
            "Measured. The longest query in which an engram holding every word "
            "keeps its keyword place in the fusion."
        ),
    )


class EmbeddingSettings(BaseSettings):
    """Vectors of engram pieces, for search by meaning. See :mod:`reef.embedding`."""

    model_config = _group(f"{PREFIX}EMBEDDING_")

    url: str = Field(
        "",
        description=(
            "Where the embedding service is. Empty: none, nothing is embedded "
            "or queued. Engram text goes there, so it must be a service this "
            "deployment runs itself, on a private network."
        ),
    )
    model: str = Field(
        "embeddinggemma:300m",
        description=(
            "Which model it serves. Stored with every vector: a change of "
            "model re-embeds everything. Must match on app and worker."
        ),
    )
    daily_cap: int = Field(
        2000, ge=0, description="The most pieces embedded for one person in one day."
    )
    delay_seconds: float = Field(
        120.0,
        ge=0,
        description="How long after a save an engram is embedded, so five edits embed once.",
    )
    seconds: float = Field(
        2.0,
        gt=0,
        description="How long a search waits for its query's vector, then uses keywords.",
    )
    batch: int = Field(
        16, ge=1, le=256, description="How many pieces go in one request."
    )
    engram_seconds: float = Field(
        300.0,
        gt=0,
        validation_alias=AliasChoices(
            f"{PREFIX}EMBEDDING_ENGRAM_SECONDS", f"{PREFIX}EMBEDDING_PAGE_SECONDS"
        ),
        description="The longest one engram's embedding may take. The job holds a connection.",
    )
    cap_retry_seconds: float = Field(
        6 * 3600.0,
        gt=0,
        description="How long an engram waits when the cap is reached.",
    )
    failure_retry_seconds: float = Field(
        30 * 60.0, gt=0, description="How long an engram waits after a failure."
    )
    question_chars: int = Field(
        500, ge=1, description="How much of a query is embedded, in characters."
    )
    rest_after_failures: int = Field(
        3,
        ge=1,
        description="Failures in a row before searches leave the service alone.",
    )
    rest_seconds: float = Field(60.0, ge=0, description="How long they leave it alone.")
    piece_min_chars: int = Field(
        200,
        ge=0,
        description="Measured. A section shorter than this joins the one before it. "
        "A change reaches an engram when it is next saved. Same value on app and worker.",
    )
    piece_max_chars: int = Field(
        2000,
        ge=100,
        description="Measured. A section longer than this is cut. "
        "A change reaches an engram when it is next saved. Same value on app and worker.",
    )
    engram_chars: int = Field(
        8000,
        ge=100,
        validation_alias=AliasChoices(
            f"{PREFIX}EMBEDDING_ENGRAM_CHARS", f"{PREFIX}EMBEDDING_PAGE_CHARS"
        ),
        description="How much of a long engram the whole-engram piece holds. "
        "A change reaches an engram when it is next saved. Same value on app and worker.",
    )


class RerankSettings(BaseSettings):
    """Reading the first results again. See :mod:`reef.rerank`."""

    model_config = _group(f"{PREFIX}RERANK_")

    url: str = Field(
        "",
        description=(
            "Where the reranker is. Empty: none. The query and passages of "
            "engrams the person can read go there, so it must be a service "
            "this deployment runs itself."
        ),
    )
    model: str = Field("BAAI/bge-reranker-v2-m3", description="Which model it serves.")
    enabled: bool = Field(
        True, description="The off switch. On: the reranker runs when there is one."
    )
    candidates: int = Field(
        15,
        ge=2,
        le=50,
        description="Measured. How many of the first results are read again.",
    )
    passages: int = Field(
        2, ge=1, le=10, description="Measured. How many pieces of each engram are read."
    )
    seconds: float = Field(
        3.0, gt=0, description="How long a search waits for it, then keeps its order."
    )
    query_chars: int = Field(500, ge=1, description="How much of the query is sent.")
    passage_chars: int = Field(
        2000, ge=1, description="How much of one passage is sent, in characters."
    )
    rest_after_failures: int = Field(
        3,
        ge=1,
        description="Failures in a row before searches leave the service alone.",
    )
    rest_seconds: float = Field(60.0, ge=0, description="How long they leave it alone.")
    # A judgement, not a measurement (19 November 2026): hybrid search found
    # a right engram in the first five for 95% of real questions over 37
    # engrams, and for 47% of benchmark questions over 18,000. Nothing was
    # measured in between. Adjust it when the search log shows misses rising.
    min_engrams: int = Field(
        1000,
        ge=0,
        validation_alias=AliasChoices(
            f"{PREFIX}RERANK_MIN_ENGRAMS", f"{PREFIX}RERANK_MIN_PAGES"
        ),
        description=(
            "Rerank only a search over at least this many engrams. A small memory "
            "is found well without it and skips its wait. 0 reranks every search."
        ),
    )


class UsageSettings(BaseSettings):
    """How use makes an engram stand out. See :mod:`reef.usage`."""

    model_config = _group(f"{PREFIX}USAGE_")

    decay: float = Field(
        0.5, gt=0, description="How fast a use fades. 0.5 is the value ACT-R has used."
    )
    window: int = Field(
        50, ge=1, description="How many of an engram's most recent uses count."
    )
    min_age_hours: float = Field(
        1 / 60, gt=0, description="The youngest a use is treated as, so none dominates."
    )
    refresh_delay_seconds: float = Field(
        5 * 60.0,
        ge=0,
        description="How long after a use the refresh runs, once per busy session.",
    )


class CallSettings(BaseSettings):
    """The call log. See :mod:`reef.calllog`."""

    model_config = _group(f"{PREFIX}CALL_")

    shared_reuse: bool = Field(
        False,
        description="Measure explicit shared-note reuse when call log and onboarding measurement are enabled.",
    )

    onboarding: bool = Field(
        False, description="Measure signup milestones when the call log is enabled."
    )

    log: bool = Field(
        False,
        description=(
            "Log each call and the reason the assistant gave, for 90 days. "
            "Off unless switched on: the privacy page promises that people "
            "are told first."
        ),
    )


class ReadingSettings(BaseSettings):
    """Reading the text inside stored files, on Reef's own servers.

    Off until switched on. See ``docs/specs/2026-11-21-file-text-design.md``.
    Only the worker reads files; the app queues them and searches the text.
    """

    model_config = _group(f"{PREFIX}FILE_TEXT_")

    enabled: bool = Field(
        False,
        validation_alias=f"{PREFIX}FILE_TEXT",
        description=(
            "Read the text inside stored files and search it. Off unless "
            "switched on: with it off, files are found by name and "
            "description only. Same value on app and worker."
        ),
    )
    dpi: int = Field(
        200,
        ge=72,
        le=600,
        description="How finely a scanned page is rendered before it is read.",
    )
    languages: str = Field(
        "nld+fra+eng",
        description="The languages Tesseract reads a scan in, joined by +.",
    )
    parallel_pages: int = Field(
        4, ge=1, description="How many pages the worker reads at the same time."
    )
    pages_per_file: int = Field(
        200,
        ge=1,
        description="The most pages read of one file. The rest is not read.",
    )
    pages_per_job: int = Field(
        10,
        ge=1,
        description="How many pages one job reads. A text format is read whole.",
    )
    page_seconds: float = Field(
        60.0,
        gt=0,
        description=(
            "The longest one page may take to read. A text format gets this "
            "time for the whole file."
        ),
    )
    page_chars: int = Field(
        20_000,
        ge=1_000,
        le=200_000,
        description=(
            "The most text kept of one page, in characters. A text format is "
            "cut into pages no longer than this."
        ),
    )
    daily_pages: int = Field(
        2_000, ge=0, description="The most pages read for one person in one day."
    )
    retry_seconds: float = Field(
        21_600.0,
        gt=0,
        description="How long a file waits when its person's daily pages are spent.",
    )
    memory_mb: int = Field(
        1_024,
        ge=64,
        description="The most memory the process reading one file may use, in MB.",
    )


class DreamSettings(BaseSettings):
    """Switches and limits for checked background memory updates."""

    model_config = _group(f"{PREFIX}DREAM_")
    enabled: bool = Field(
        False, description="Allow checked dream changes. Off by default."
    )
    time: bool = Field(False, description="Bring expired plans up to date.")
    gather: bool = Field(False, description="Add source-linked topic overviews.")
    outside_model: bool = Field(
        False,
        description="Allow dreaming to use an outside AI provider, with the space owner's consent too.",
    )
    model: str = Field(
        "gemini-4-hydrogen",
        pattern=r"^[a-zA-Z0-9._-]+$",
        description="Gemini model used for dream rewrites.",
    )
    thinking: Literal["LOW", "HIGH"] = Field(
        "LOW", description="Gemini thinking level for dream decisions: LOW or HIGH."
    )
    timeout_seconds: float = Field(
        30, gt=0, description="Timeout for one outside model request."
    )
    retries: int = Field(
        2, ge=0, le=5, description="Retries after a temporary model failure."
    )
    max_output_tokens: int = Field(
        4096, ge=1, description="Most output tokens per rewrite."
    )
    cost_cap_usd: float = Field(
        1,
        gt=0,
        description="Maximum estimated cost in dollars per space dream, including uncertain requests.",
    )
    input_usd_per_million: float = Field(
        1.50,
        gt=0,
        description="Input token price used for the dream cost ceiling; set at or above the chosen model's price.",
    )
    output_usd_per_million: float = Field(
        7.50,
        gt=0,
        description="Output token price used for the dream cost ceiling; set at or above the chosen model's price.",
    )
    daily_cost_cap_usd: float = Field(
        1,
        gt=0,
        description="Maximum estimated dream spend per person per UTC day, across all spaces and retries.",
    )
    eval_today: str = Field(
        "",
        description="Frozen YYYY-MM-DD date read only by the measuring runner. Workers always use the real date.",
    )
    delay_seconds: int = Field(
        3600, ge=0, description="Wait after activity before a queued time dream runs."
    )
    max_actions: int = Field(200, ge=1, description="Most changes per space per dream.")
    max_requests: int = Field(
        60,
        ge=1,
        description="Most notes sent to the outside model per space dream; the rest wait for the next dream.",
    )
    gather_small_cap: int = Field(
        21, ge=0, description="Most gather actions below 200 search and use pairs."
    )
    small_cap: int = Field(
        10, ge=0, description="Most rewrites below 200 search and use pairs."
    )

    @property
    def can_run(self) -> bool:
        """Tell whether this server queues and runs dreams at all.

        The space owner's consent is still needed per space.

        :returns: whether every server switch for dreaming is on
        """
        return self.enabled and (self.time or self.gather) and self.outside_model


class JumpstartSettings(BaseSettings):
    """Optional personal file drops and their admission limit."""

    model_config = _group(f"{PREFIX}JUMPSTART_")

    enabled: bool = Field(
        False,
        validation_alias=f"{PREFIX}JUMPSTART",
        description="Show personal Jumpstart drops and enable their one-time allowances.",
    )
    max_files: int = Field(
        50, ge=1, le=1000, description="Maximum files declared in one Jumpstart drop."
    )


class Settings(BaseModel):
    """Every setting of reef, grouped by what it is for.

    Each group reads its own environment variables, named as before the
    grouping, so nothing set on a deployment had to be renamed. This class
    reads none itself: a stray variable named like a group cannot stop the
    app from starting.

    A setting may change behaviour or cost. What would weaken a guarantee,
    or needs a migration to change, stays a constant in its module: the
    search log's 90 days and how often they are enforced, the invitation
    budget, the job lease, the longest vector a table takes.
    """

    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    engrams: EngramSettings = Field(default_factory=EngramSettings)
    index: IndexSettings = Field(default_factory=IndexSettings)
    files: FileSettings = Field(default_factory=FileSettings)
    jumpstart: JumpstartSettings = Field(default_factory=JumpstartSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    door: DoorSettings = Field(default_factory=DoorSettings)
    workload: WorkloadSettings = Field(default_factory=WorkloadSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    dev: DevSettings = Field(default_factory=DevSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
    search: SearchSettings = Field(default_factory=SearchSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    rerank: RerankSettings = Field(default_factory=RerankSettings)
    usage: UsageSettings = Field(default_factory=UsageSettings)
    calls: CallSettings = Field(default_factory=CallSettings)
    reading: ReadingSettings = Field(default_factory=ReadingSettings)
    dream: DreamSettings = Field(default_factory=DreamSettings)

    @model_validator(mode="after")
    def _a_page_fits_an_engram(self) -> "Settings":
        """Refuse a page longer than the longest engram, with reading on.

        ``open`` cuts a file's text at the engram cap, at a page. A page
        longer than the cap could never be shown whole. With reading off no
        page is read, so a deployment with a small engram cap still starts.

        :returns: the settings
        :raises ValueError: when reading is on and ``reading.page_chars`` is
            above ``engrams.max_chars``
        """
        if self.reading.enabled and self.reading.page_chars > self.engrams.max_chars:
            raise ValueError(
                "REEF_FILE_TEXT_PAGE_CHARS must not be above REEF_ENGRAM_MAX_CHARS"
            )
        return self

    @property
    def dsn(self) -> str:
        """Return the connection DSN, preferring Railway's injected value.

        Railway injects ``DATABASE_URL`` as ``postgresql://``, which is what
        asyncpg -- and therefore Piccolo -- wants unmodified.

        :returns: a DSN usable by asyncpg
        """
        return os.environ.get("DATABASE_URL", self.database.url)

    @property
    def migration_dsn(self) -> str:
        """Return the DSN schema migrations should run under.

        The app's own role must not be able to run DDL: it is the
        RLS-constrained principal, and a role that can ``ALTER TABLE`` can
        also ``DROP POLICY``. Migrations therefore need a separate, more
        privileged credential, supplied as ``REEF_MIGRATION_DATABASE_URL``.

        Falls back to :attr:`dsn` when unset, which keeps local development
        and the test suite working unchanged -- there the app role owns its
        own database and no split is needed.

        :returns: a DSN usable by asyncpg for DDL
        """
        return self.database.migration_url or self.dsn


def variables() -> list[tuple[str, str, object, str]]:
    """List every environment variable reef reads, by group.

    :returns: group name, variable name, default, description
    """
    found = []
    for group, field in Settings.model_fields.items():
        model = field.default_factory
        prefix = model.model_config["env_prefix"]
        for name, info in model.model_fields.items():
            alias = info.validation_alias
            if isinstance(alias, AliasChoices):
                # The first choice is the name; the rest are older spellings.
                alias = alias.choices[0]
            variable = alias if isinstance(alias, str) else f"{prefix}{name}".upper()
            found.append((group, variable, info.default, info.description or ""))
    return found


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton.

    :returns: cached settings instance
    """
    return Settings()
