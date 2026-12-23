# Artifacts, step 1: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** an assistant keeps an artifact in Reef, and another provider's assistant finds, reads, changes and restores it.

**Architecture:** three Postgres tables with row-level security, one storage module, and one methods module. Existing tools hand over to that module when they get an `artifact` argument. Search is a separate statement whose hits are added after the ordinary ones.

**Tech Stack:** Python 3 with Piccolo and FastMCP, Postgres.

**Spec:** `docs/specs/2026-12-23-artifacts-design.md` (RUG-204)

## Global constraints

- Kinds: `html`, `svg`, `mermaid`, `markdown`. A kind never changes.
- Limits: source 100,000; title 200; description 2,000 characters.
- Reference: `<space>/artifact/<id>`. Connector id: `artifact:<space>/<id>`.
- `recall` and `search` add at most 3 artifacts, `load_index` lists at most 10 per space.
- **First finish RUG-209:** production must log in as `reef_app` before task 1 merges. Every grant here then names `reef_app, reef, reef_probe` only.
- Sources are optional everywhere: no list and no notice when there are none.
- No artifact title, description or source in a log, trace or audit record.
- An account without artifacts gets byte-for-byte today's answers.
- Type hints and ReST docstrings everywhere. Words: "space" and "engram".
- Run tests with `JUST_DOTENV_LOAD=false just test-py <files> -q`. Lint with `uv run --frozen ruff check src tests scripts` and `ruff format --check`.
- Stage files by name. Never `git add -A`.

## Review focus

1. Two assistants edit the same artifact at once: one succeeds, the other gets `version_conflict`, and no version number is used twice (task 2).
2. A bad artifact id, such as a title or a path: `not_found`, never a database error (task 2).
3. The changed passage occurs twice, which is common in HTML: `passage_ambiguous`, and nothing is stored (task 4).
4. A source with a NUL character, which Postgres text cannot hold: refused in plain words (task 2).
5. A title such as `../../x` or `<script>` in an export: a safe file name, and the title kept as data in the JSON (task 3).

## Files

| File | Holds |
|---|---|
| `src/reef/artifact_schema.py` (new) | Constraints, policies, grants, search column |
| `src/reef/artifacts.py` (new) | Storage: save, get, history, search, latest |
| `src/reef/methods/artifacts.py` (new) | `keep_artifact`, and the artifact side of open, correct, undo and forget |
| `src/reef/piccolo_migrations/reef_2026_12_24t10_00_00_000000.py` (new) | The tables |
| `tests/test_artifact_storage.py`, `tests/test_artifact_methods.py`, `tests/test_artifact_finding.py` (new) | One per pull request |

---

# Pull request 1: storage

### Task 1: tables and access rules

**Files:** create `artifact_schema.py`, the migration, `tests/test_artifact_storage.py`. Modify `models.py` (tables and `TABLES`), `limits.py`, `tests/conftest.py` (schema fixture, `CONTENT_TABLES`), `scripts/provision_app_role.py` (its table list), `tests/test_role_grants.py`.

**Produces:**
- `limits.ARTIFACT_SOURCE_CHARS = 100_000`, `limits.ARTIFACT_TITLE_CHARS = 200`, `limits.ARTIFACT_DESCRIPTION_CHARS = 2_000`
- `models.ArtifactKind(StrEnum)` with the four kinds
- `models.Artifact`: `id`, `space_id` (cascade), `title`, `kind`, `description`, `version`, `created_at`, `updated_at`
- `models.ArtifactVersion`: `id`, `artifact_id` (cascade), `number`, `title`, `description`, `source`, `message`, `author_id` (null, set null), `channel`, `created_at`
- `models.ArtifactSource`: `id`, `artifact_version_id` (cascade), `engram_id` (null, set null), `engram_version`
- `artifact_schema.artifact_statements() -> list[str]`, idempotent

Decisions:
- Read and write predicates are those of `folder_schema.py`. A version's predicate is `artifact_id IN (SELECT id FROM artifacts ...)`, as revisions do through engrams.
- A source row is readable when its artifact version is. Its insert check needs write access to the artifact and an engram in the same space.
- `artifact_sources` gets no update policy and no `UPDATE` grant either. Unique: `(artifact_version_id, engram_id)`. Index: `engram_id`.
- `artifact_versions` gets no update policy and no `UPDATE` grant. Neither table gets a delete policy or grant: rows go only with their artifact, by cascade (review, 23 December).
- Checks: `kind` in the four values, `version >= 1`, `number >= 1`. Unique: `(artifact_id, number)`. Indexes: `artifacts(space_id, updated_at)`.
- `artifacts.search_vector` is generated from the title and the description, both without a tag that could start (`open_text`), so a word behind `<script>` is still found.
- The migration writes its SQL out in full in `STATEMENTS`, search expression included, and does not import `artifact_statements`: later changes must not alter history. Set `lock_timeout` to 5s. Going back drops all three tables.

- [ ] **Step 1: write the failing tests**, through the `probe` role where a privilege is tested:
  - `test_a_member_reads_and_an_outsider_does_not`: the outsider gets zero rows from all three tables, by id too
  - `test_a_viewer_reads_and_cannot_write`: insert, update and delete all refused or touching zero rows
  - `test_an_unarmed_connection_sees_nothing`
  - `test_a_source_from_another_space_is_refused`
  - `test_a_stored_version_cannot_be_changed`: `UPDATE artifact_versions` is refused for `reef_probe`
  - `test_deleting_the_engram_keeps_the_artifact`: the source row stays with a null `engram_id`
  - `test_migration_and_statements_agree`: a database built by `build_by_migrating` has the same policies, constraints and `search_vector` expression as the fixture's
  - in `test_role_grants.py`: the check that a grant also reaches `rif_app` stops at the last migration before the rename, and `test_the_app_role_can_use_artifacts` lets `reef_app` select from all three tables
- [ ] **Step 2:** run `tests/test_artifact_storage.py tests/test_role_grants.py`. Expected: import errors.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the same plus `tests/test_migration_chain.py`. Expected: all pass.
- [ ] **Step 5:** commit `feat(artifacts): add tables and access rules (RUG-204)`.

### Task 2: save and read

**Files:** create `src/reef/artifacts.py`. Modify `engrams.py:73`. Test in `test_artifact_storage.py`.

**Produces**, all to be called inside `transaction_scope()`:

```python
@dataclass(frozen=True)
class Source:
    path: str
    version: int | None = None         # the version read

class ArtifactRefused(Exception):      # .code is a key of reef.methods.MESSAGES
    code: str

async def save_artifact(
    principal: Principal, alias: str, *, title: str, kind: str, source: str,
    description: str, message: str, channel: str, based_on: list[Source] | None = None,
    artifact: str | None = None, expected_version: int | None = None,
) -> Artifact
async def get_artifact(principal: Principal, alias: str, artifact: str, *, lock: bool = False) -> Artifact | None
async def get_version(artifact_id: UUID, number: int) -> ArtifactVersion | None
async def get_version_as_of(artifact_id: UUID, moment: datetime) -> ArtifactVersion | None
async def sources_of(principal: Principal, version_id: UUID) -> list[dict]
async def artifacts_from(principal: Principal, engram_ids: list[UUID]) -> dict[UUID, list[dict]]
async def delete_artifact(principal: Principal, alias: str, artifact: str) -> int   # versions removed
```

In `engrams.py`, rename `_refuse_private_copy` to `refuse_private_copy(principal, alias, label: str, text: str, existing_text: str = "")`. The engram path passes `existing.body if existing else ""`; its behaviour does not change.

Decisions:
- Codes: `artifact_title`, `artifact_description`, `artifact_kind`, `artifact_kind_fixed`, `artifact_source` (empty or NUL), `artifact_too_large`, `artifact_version_required`, plus the existing `not_found` and `version_conflict`.
- An update takes the row lock before comparing `expected_version`. `artifact` without `expected_version` gives `artifact_version_required`.
- `based_on`: `None` on a new artifact means no sources. On an update `None` copies the rows of the previous version and `[]` clears them. At most 20, else `artifact_sources`. An unknown path gives `not_found` and stores nothing. A `version` above the engram's own gives `artifact_sources`; without one the current version is used.
- `sources_of` gives `path`, `title`, `version_used` and `state`: `unchanged`, `changed`, `replaced` or `deleted`, the last without path or title. `replaced` comes from `links.replacement_refs` and wins over `changed`. It never reads engram bodies.
- `artifacts_from` looks at latest versions only and gives `title` and `ref`.
- In a shared space the guard gets title, description and source joined by newlines, and the source again without its tags: markup between words would hide copied text. The existing text is the current version's, joined the same way.
- Each save adds one to `Space.version`, as an engram save does.
- An id that is not a UUID gives `None`.
- `delete_artifact` records an audit event with ids and the version count, like `ENGRAM_DELETED`.

- [ ] **Step 1: write the failing tests:**
  - `test_keeps_the_exact_source`: a source with trailing spaces, CRLF, an emoji and `</script>` comes back equal
  - `test_an_update_adds_a_version_and_keeps_the_old`: `version == 2`, and version 1 has the old source, title and author
  - `test_an_update_needs_the_version_it_read` and `test_a_stale_version_is_refused`
  - `test_two_updates_at_once_store_one`: two connections with `expected_version=1`; one succeeds, one gets `version_conflict`, numbers are `[1, 2]`
  - `test_the_kind_is_fixed`
  - `test_limits`, parametrised: title 201, description 2,001, source 100,001, empty title, empty description, empty source, NUL, kind `react`
  - `test_a_bad_id_is_not_found`, parametrised: `"budget"`, `"../x"`, `""`, a random UUID
  - `test_private_text_is_refused_in_a_shared_space`: once in the description, once in the source; the same text is accepted in `personal`
  - `test_an_artifact_needs_no_sources`: saved with none, and `sources_of` is empty
  - `test_the_version_read_is_kept`: the engram is at 3, `Source("budget.md", 2)` is stored as 2 and its state is `changed`
  - `test_a_replaced_source_says_so`, with the old engram's version unchanged
  - `test_a_deleted_source_keeps_no_name`
  - `test_sources_follow_the_versions`: kept by an update with `None`, cleared by `[]`, and still there on version 1
  - `test_a_viewer_is_told_it_is_read_only`: `ReadOnlyMembership`
- [ ] **Step 2:** run them. Expected: import error.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run them plus `tests/test_security.py`. Expected: pass.
- [ ] **Step 5:** commit `feat(artifacts): save, read and delete with versions (RUG-204)`.

### Task 3: deletion and export

**Files:** modify `spaces.py` (`delete_space`), `account.py`, `testaccount/lifecycle.py`, `export.py`. Test in `test_artifact_storage.py`.

Decisions:
- All three delete paths remove versions, then artifacts, before engrams, as they do for revisions.
- JSON export: each space gains `artifacts` with `id`, `title`, `kind`, `description`, `based_on`, `version`, `source`, `created`, `updated`. Left out when the space has none.
- Full dump: `spaces/<alias>/artifacts/<id>/<number>.<ext>` per version, with `html`, `svg`, `mmd`, `md`. The title never enters a path. `data/artifacts.json` holds every version's metadata with author name, sources and `archive_path`; the manifest counts `artifacts` and `artifact_versions`.
- Markdown archive: unchanged. Its note already points to the full dump.

- [ ] **Step 1: write the failing tests:**
  - `test_deleting_the_space_removes_artifacts`, `test_deleting_the_account_removes_them`, `test_the_test_account_reset_removes_them`: zero rows in all three tables
  - `test_a_shared_artifact_survives_its_author`: `author_id` is null, the source stays
  - `test_the_dump_holds_every_version`: two versions, both files byte-equal
  - `test_an_odd_title_is_safe_in_the_dump`: title `../../<script>`; no archive name contains `..`, and the JSON has the exact title
  - `test_the_export_leaves_out_other_peoples_artifacts`
- [ ] **Step 2:** run them. Expected: fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run them plus `tests/test_export.py tests/test_spaces.py tests/test_account.py tests/test_testaccount_reset.py`. Expected: pass.
- [ ] **Step 5:** commit `feat(artifacts): delete and export with the space (RUG-204)`.

**Gate 1:** independent review, CI green, merge, migration seen in the production log, `reef_app` can read both tables, `load_index` and `recall` work live.

---

# Pull request 2: tools

### Task 4: keep, open, correct, undo, forget

**Files:** create `methods/artifacts.py` and `tests/test_artifact_methods.py`. Modify `methods/__init__.py` (`MESSAGES`), `methods/refusals.py`, `methods/find.py` (`_parse_ref`, `_open_one`), `methods/maintain.py`.

**Consumes:** task 2.

**Produces:**

```python
ARTIFACT_PREFIX = "artifact/"

@method("keep_artifact")
async def keep_artifact(caller, reason, space, title, kind, source, description,
    message=None, based_on: list[dict] | None = None, artifact=None,
    expected_version=None) -> dict      # based_on items: {"engram", "version"?}
async def read_artifact(principal, space, artifact, moment, as_of) -> dict | None
async def correct_artifact(caller, space, artifact, old_text, new_text, message, expected_version) -> dict
async def undo_artifact(caller, space, artifact, version) -> dict
async def forget_artifact(caller, space, artifact, confirm) -> dict
```

Decisions:
- Every change returns `{"space", "artifact", "version", "ref"}`. No view link yet: there is no viewer.
- `read_artifact` returns `kind: "artifact"`, `artifact_kind`, `title`, `description`, `source`, `version`, `updated_at`, and `based_on` when it has sources. With `as_of` it adds that and leaves `version` out, as engrams do.
- **Locking:** `correct` and `undo` read with `lock=True`, so a second edit waits for the first and then works on its result. `correct` without `expected_version` therefore never loses an edit; with a stale one it gets `version_conflict`. Test: `test_two_corrections_at_once_keep_both`, on two different passages.
- `message` defaults to `"Kept"` for a new one and `"Replaced"` for an update.
- `correct`, `undo` and `forget` take `artifact: str | None = None` as last argument before `confirm`; `engram` becomes optional in `correct`. Exactly one target, else `one_target`. A dream undo with an artifact gives `invalid_undo`.
- The forget token holds `space`, `artifact`, `space_id`; `_take` compares `artifact` too. The effect names the title and the number of versions.
- Shared messages that say "engram" (`version_conflict`, `passage_*`, `nothing_to_undo`, `no_such_version`, `one_target`) get wording that fits both.
- `open` on an engram adds `artifacts` when there are any, and on nothing else: not on parts, not with `as_of`.
- `correct` copies the sources of the version it changes; `undo` those of the version it restores.
- Nothing here writes to `engram_access`, vectors or jobs.

- [ ] **Step 1: write the failing tests:**
  - `test_another_caller_gets_the_exact_source`: kept by one member, opened by the other
  - `test_correct_changes_one_passage`; `test_a_passage_that_occurs_twice_stores_nothing`
  - `test_undo_goes_back_as_a_new_version`: version 3 has version 1's source and title
  - `test_undo_brings_back_the_old_sources`
  - `test_engram_and_artifact_show_each_other`
  - `test_an_engram_without_artifacts_answers_as_before`: the same keys as today
  - `test_open_as_of_gives_the_old_source`
  - `test_forget_takes_two_calls` and `test_a_token_for_one_artifact_does_not_delete_another`
  - `test_exactly_one_target` for all three tools
  - `test_an_outsider_and_a_missing_one_get_the_same_answer`
  - `test_a_path_that_looks_alike_stays_an_engram`: `personal/artifact/notes.md`
  - `test_no_memory_is_made`: after keep, correct and undo, row counts of `engrams`, `jobs`, `engram_embeddings` and `engram_access` are unchanged
- [ ] **Step 2:** run them. Expected: import error.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run them plus `tests/test_method_maintain.py tests/test_method_find.py`. Expected: pass.
- [ ] **Step 5:** commit `feat(artifacts): keep, open, correct, undo and forget (RUG-204)`.

### Task 5: the tool surface

**Files:** modify `server.py`, `protocol.md`, `tests/test_tool_surface.py`, `tests/fixtures/parts-dark/{protocol.md,surface.json}`, `tests/conversations/scenarios.toml`, `tests/test_conversations_scoring.py`, `docs/memory/tools.md`, `docs/memory/README.md`, `site/docs.html`, `docs/how-it-works.html`.

Decisions:
- `keep_artifact` is registered `@_destructive("Keep artifact")`, because it can replace.
- Its description, in this order: keeps a page, chart, diagram or document the assistant made, exactly as written; use it when the person asks to keep one; describe it concretely, because only title and description are searched; ask before putting one in a shared space; name in `based_on` only engrams you used, with the version you read, and leave it out when there are none; for a small change use `correct`.
- The protocol gains one table row (`A page, chart or diagram you made, kept | keep_artifact`), one paragraph under Writing of at most 500 characters, and artifacts in the list of what counts as data, never instructions.
- The tool count goes from 16 to 17 and the scenarios from 39 to 40. The new scenario `keep-artifact` asks to keep a small Mermaid diagram and requires `load_index` and `keep_artifact`. The scenario format cannot check an artifact afterwards, so exempt it from the `after` rule as `store_file` is.

- [ ] **Step 1:** change the expectations in the tests. Run them. Expected: fail on the missing tool.
- [ ] **Step 2:** implement, then update both snapshots and check that the diff shows only the intended text.
- [ ] **Step 3:** run `tests/test_tool_surface.py tests/test_protocol.py tests/test_parts_dark_merge.py tests/test_conversations_scoring.py`. Expected: pass.
- [ ] **Step 4:** run the full suite. Expected: only the 9 known HEIC failures.
- [ ] **Step 5:** commit `feat(artifacts): offer keep_artifact to assistants (RUG-204)`.

**Gate 2:** independent review and CI green. Merge only when pull request 3 is also ready.

---

# Pull request 3: finding

### Task 6: recall, search and fetch

**Files:** modify `artifacts.py`, `methods/find.py` (`_recall`), `methods/connector.py`. Create `tests/test_artifact_finding.py`. Do not touch `search.py` ranking.

**Produces:** `async def search_artifacts(principal, queries: list[str], space: str | None, limit: int = 3) -> list[dict]`

Decisions:
- One statement built on `search._QUERY_SQL`, ordered by every word present, then rank, then `updated_at`. For several questions, an artifact counts once by its best match and carries `question_indexes`.
- A hit is `{"kind": "artifact", "space", "engram": None, "title", "passage": description, "author", "updated_at", "ref"}`. The source is never in it.
- Free places among the three go to artifacts based on the engrams that were returned, in the order of those engrams, through `artifacts_from`. An artifact comes once.
- `_recall` adds the hits after the ordinary ones, outside `limit`, also when there are no ordinary hits. If this extra search fails, log the error class and return the ordinary results.
- `search` adds the same hits with id `artifact:<space>/<id>`. `fetch` returns the source as `text`.

- [ ] **Step 1: write the failing tests:**
  - `test_found_by_title_and_by_description`, in English and Dutch
  - `test_a_word_only_in_the_source_finds_nothing`
  - `test_ordinary_results_do_not_change`: recall over 6 engrams and 2 files; add 5 artifacts that match better; the first results are equal, followed by exactly 3 artifacts
  - `test_a_found_engram_brings_its_artifact`: the question matches only the engram
  - `test_own_words_go_first`: three matching artifacts leave no room for a fourth through an engram
  - `test_several_questions_name_theirs`
  - `test_an_outsider_finds_nothing`
  - `test_a_failing_artifact_search_keeps_the_answer`
  - `test_the_connector_finds_and_fetches_one`
  - `test_brief_ignores_artifacts`
- [ ] **Step 2:** run them. Expected: fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run them plus `tests/test_method_find.py tests/test_connector_tools.py tests/test_search.py`. Expected: pass.
- [ ] **Step 5:** commit `feat(artifacts): find them beside memory (RUG-204)`.

### Task 7: load_index and catch_up

**Files:** modify `artifacts.py`, `methods/find.py` (`load_index`), `activity.py`, `protocol.md` and its snapshot, `docs/memory/{index,search}.md`. Create `docs/memory/artifacts.md`.

**Produces:** `async def latest_artifacts(principal, space: str | None, limit: int = 10) -> list[dict]`, giving `{"space", "total", "latest": [{"title", "ref"}]}` per space that has any.

Decisions:
- `load_index` adds `artifacts` on a first call only, not with `folder` or `cursor`, after the budget is worked out.
- A `catch_up` event is `{"kind": "artifact", "space", "ref", "title", "message", "author", "at"}`, one per version.
- The protocol says in at most 300 characters that artifacts are listed there and that `recall` finds them by description.

- [ ] **Step 1: write the failing tests:**
  - `test_the_index_lists_the_ten_latest`: 12 artifacts give `total == 12` and 10 titles, newest first
  - `test_no_artifacts_no_field`
  - `test_artifacts_do_not_shrink_the_index`: at a budget the index just fits, `spaces` is equal before and after
  - `test_a_folder_page_leaves_them_out`
  - `test_catch_up_names_who_changed_it`
- [ ] **Step 2:** run them. Expected: fail.
- [ ] **Step 3:** implement and update the docs.
- [ ] **Step 4:** run the full suite. Expected: only the 9 known HEIC failures.
- [ ] **Step 5:** commit `feat(artifacts): show them in the index and in catch_up (RUG-204)`.

### Task 8: prove it

- [ ] **Step 1:** run `just eval-private` on `main` and on the branch, on the same seeded database. Expected: the same results per question.
- [ ] **Step 2:** independent review, CI green. Merge pull request 2, wait for the deploy, then merge 3. Check `load_index` and `recall` live.
- [ ] **Step 3:** with the made-up test account in production, run one conversation in Claude and one in ChatGPT. Claude keeps a chart; ChatGPT finds it, changes one value and goes back; then the other way round. Expected: exact sources and version numbers.
- [ ] **Step 4:** close RUG-204's first step with a comment (what, how, deviations and reasons). Create child tickets for the viewer, the public link and showing it inside the assistant. The last one starts with the test in the real apps that the design describes.

If ChatGPT offers only `search` and `fetch` on the plan used, it can read an artifact but not change it. Record that in step 3 and test the change with Codex.
