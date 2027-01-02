# MCP tool metadata review — 2 January 2027

Reviewed source baseline: `ab87ba4e40ab07b6b1650625e3d656e07ff66359` (main).
This review covers all 20 exposed tools. It is not a connector approval,
production deployment, or a claim that every tool was tested in Claude.
The earlier `tool-inventory.json` and `runtime-proposal.md` remain dated evidence,
not generated manifests; this review supersedes their proposed metadata work.

## Requirements and decision boundary

The current [Claude connector checklist](https://claude.com/docs/connectors/building/review-criteria)
requires descriptive titles, effect annotations, accurate focused descriptions,
and working tools. It restricts external behavioral instructions and unrequested
external-tool directions. The read/write separation rule addresses a catch-all
HTTP executor; Reef instead exposes fixed-purpose methods. `comment_artifact`
includes listing and mutations under a conservative write envelope, while staged
writes also retain their commit-level hints. No claim is made that Anthropic
has approved this grouping. Full functional and custom-Claude trials remain a
separate evidence requirement.

The [MCP ToolAnnotations specification](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations)
distinguishes additive changes from destructive updates. Its open-world example
explicitly contrasts web search with bounded memory. Idempotence means no added
effect on repeat, not merely an unchanged-looking response; that hint is relevant
only for mutating tools. Hints do not grant authorization. Claude's broader wording
about modifications is not a reason to label every additive write destructive;
provider confirmation may still be necessary.

**Unresolved product decision:** initialization still directs every conversation
to load and follow a protocol/persona. `protocol.md` still contains automatic
startup, proactive catch-up and cross-memory/write-back directions. `load_index`
and the first `search`/`fetch` result still deliver that protocol and saved persona.
This patch does not change or relocate those instructions, their responses, or
user-authorized persona editing. Removing obedience wording from descriptions
alone does not resolve that server-behavior conflict. The connector behavioral
compliance acknowledgement must remain unclaimed. The owner must choose between
keeping this experience pending provider clarification, or separately approving
a task-scoped protocol/persona design and its compatibility tests. No redesign
is smuggled into this metadata patch.

## Complete effect matrix

`R/D/I/O` = read-only / destructive / idempotent / open-world. Every tool now
explicitly supplies all four booleans. Previously I/O were absent (semantic
MCP defaults false/true). R/D are unchanged. No input or output schema changes.
Read-only hints concern the user-visible operation, not access logs or search
usage signals. I=false is a conservative absence of a retry guarantee, not a
claim that every individual invocation necessarily repeats a mutation.

| Tool | Display title | R/D/I/O | Effect and review rationale |
| --- | --- | --- | --- |
| `load_index` | Load index | T/F/F/F | Authorized space metadata, protocol/persona and optional recall; bounded memory read. |
| `recall` | Recall | T/F/F/F | Ranked memory/file passages and artifacts; partial and parts navigation retained. |
| `brief` | Brief | T/F/F/F | Topic-related notes/log excerpts within accessible spaces. |
| `open` | Open | T/F/F/F | Reads authorized notes/files/artifacts/share refs, historical versions or parts; no arbitrary URL fetch. |
| `catch_up` | Catch up | T/F/F/F | Reads changes and dream journal; no automatic write from this operation. |
| `search` | Search | T/F/F/F | Bounded memory titles/ids/URLs, including the protocol result; not web search. |
| `fetch` | Fetch | T/F/F/F | Reads the referenced authorized result or protocol/persona; no caller-supplied external endpoint. |
| `remember` | Remember | F/F/F/F | Appends a fact to an inbox, retaining old text. Single-line deduplication does not cover every accepted string. |
| `log` | Log | F/F/F/F | Appends entries, possibly new log parts and continuation links; preserves earlier content, repeats append. |
| `store_file` | Store file | F/F/F/F | Upload-link preview or new stored bytes/metadata and processing; does not replace existing files. |
| `write` | Write | F/T/F/F | Can replace complete notes and mark replacements; versions/consent remain unchanged. |
| `tag` | Tag | F/T/F/F | Can remove existing tags; repeated set-like cases may converge, but no new blanket retry guarantee. |
| `comment_artifact` | Comment on artifact | F/T/F/F | Adds/lists and resolves/reopens existing threads; list is not the whole operation envelope. |
| `keep_artifact` | Keep artifact | F/T/F/F | Creates or replaces saved source, including covered edit shares; later viewer execution is distinct from this storage operation. |
| `correct` | Correct | F/T/F/F | Replaces a passage; repeated replacements need not be harmless for every accepted old/new pair. |
| `share_artifact` | Share artifact | F/T/F/T | Creates public links or named-recipient grants and revokes existing grants; conservative open-world hint for audience expansion. |
| `undo` | Undo | F/T/F/F | Restores earlier content as another revision, including dream actions; repeats may undo additional changes. |
| `forget` | Forget | F/T/F/F | Confirmed deletion of content/history/files; preview does not make the entire tool read-only. |
| `share` | Share | F/T/F/F | Confirmed movement into an existing authorized shared space; both source and destination remain bounded Reef memory. |
| `instruct` | Update saved persona | F/T/F/F | Confirmed replacement of the caller's saved persona, not control over every assistant. |

Implementation reviewed in `src/reef/methods/{find,connector,capture,tagging,
comments,artifacts,artifact_sharing,maintain,share}.py` and `protocol.py`.
First-party database/object storage and extraction jobs are bounded infrastructure,
not arbitrary external browsing. Public-link grants are kept conservative rather
than using a closed-world hint to downplay disclosure. Existing read/version,
share, confirmation, permission and privacy protections remain in place.

## Exact description changes

| Tool | Before | After and reason |
| --- | --- | --- |
| `load_index` | Startup imperative and “protocol and persona (follow both)”. | Describes authorized browsing/search and explicitly names both returned fields; removes delegated-obedience wording while disclosing the unchanged payload. Pagination, members, role, source limitations and shared-data warning retained. |
| `remember` | Fact in passing; tell the user before conversation end; infer group destination. | Requested fact capture, personal default, member visibility and preservation of old inbox content. Avoids unrelated conversational timing and implicit audience selection. |
| `store_file` | Ordered fallback first tells caller to run `reef store-file`. | Describes actual upload-link and supplied-base64 paths, exact-byte requirement and extraction states. No external CLI prerequisite. Existing README CLI instructions remain untouched, not newly moved there. |
| `instruct` | Title Instruct; persona described as what every assistant follows. | Title Update saved persona; describes confirmed storage/retrieval of preferences/context. The same two-step user confirmation and persona functionality remain. |
| `search` | Prefer other tools and fetch protocol before any answer. | Describes search/fetch compatibility, protocol/persona result, matching records and lack of source passages. Does not tell the model to obey returned instructions. |
| `fetch` | Omits protocol variant; directs conflict handling involving other memory. | Explicitly includes protocol/persona variant and retained user-data trust boundary. Does not dictate broader memory behavior. |

Other descriptions/titles remain unchanged after review. Their navigation,
format, data-boundary and consent guidance is relevant to using those tools.
Names, argument descriptions, required fields, limits, response schemas and
method bodies stay identical. FastMCP derives `instruct`'s top-level title from
its annotation, so both visible title locations change together.

## Validation and limits

- Locked FastMCP serialization produced baseline/candidate 20-tool catalogs.
  A field comparison confirms input/output schemas are identical and only
  description/annotation/title fields differ.
- `tests/test_tool_metadata.py` checks both whole-note and bounded-parts modes,
  verifies actual mode selection, all 20 effect hints, valid JSON schemas,
  protocol disclosure, retained persona confirmation, both upload paths, and
  removal of the external CLI dependency. It invokes no memory tools.
- `pytest --noconftest -q tests/test_tool_metadata.py tests/test_tool_registration.py`:
  **12 passed**. This intentionally skips database fixtures; no auth/runtime
  functional claim follows from it. Import-time local DB version probing was
  denied by the sandbox and emitted one warning; the metadata assertions passed.
- Focused Ruff lint and format checks passed. Hosted checks and independent
  every-tool functional tests are recorded in the PR/handoff at their exact head.
- Functional worker separately observed all 20 tools over loopback HTTP on the
  baseline. Single-line remember deduplicates, while a schema-valid multiline
  fact repeated adds a revision. `share`/`instruct` confirmation replay differs
  from `forget`/`share_artifact`; no uniform replay behavior is claimed. These
  reports support conservative hints; no functional fix is included here.
- No production calls, deployment, provider submission, account changes, legal
  acknowledgements, new permissions or user persona/protocol policy edits.
