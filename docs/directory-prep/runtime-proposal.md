# Bounded runtime proposal — decision required, not implemented

Reviewed 2026-12-30 against main `80bd62bc622c566d2706a00c938c4527bf285a33`.
This document makes the later runtime decision concrete. It does not change
protocol/persona delivery, tool descriptions, annotations, schemas or permissions,
and it is not evidence that a provider rejected Reef.

## Inventory and defaults

[tool-inventory.json](tool-inventory.json) records all **20** source registrations,
titles, current annotation values and the two optional parts-shell substitutions.
The audit parsed `src/reef/server.py` with Python 3.13 and constructed annotation
objects through the locked local SDK; it did not import Reef's server, start its
lifespan, negotiate a connection or call a tool. `mcp.add_tool` occurs only in
`_register`; `_read_only`, `_additive` and `_destructive` supply the values below.
Retired names handled by the gate are not listed tools. The source inventory
matches the sets in `tests/test_tool_surface.py`; this is not a live-server scan.

| Registered tools | `readOnlyHint` | `destructiveHint` | Scope to review before choosing explicit `openWorldHint` |
| --- | --- | --- | --- |
| `load_index`, `recall`, `brief`, `open`, `catch_up`, `search`, `fetch` | true | false | Authorized account/spaces and share references; check bounded file/artifact paths and whether each response is task-relevant |
| `remember`, `log`, `store_file` | false | false | Additive persistence, including shared destinations; upload links are different from completed uploads, and file ingestion may queue processing |
| `write`, `tag`, `comment_artifact`, `keep_artifact`, `correct`, `share_artifact`, `undo`, `forget`, `share`, `instruct` | false | true | Replacement, comments, staged moves and sharing; separately audit public-link creation/recipients and stateful confirmation |

Every tool has a title. Every tool currently omits `openWorldHint` and
`idempotentHint`. Parts mode substitutes only `recall`/`open` implementations
under the same names/annotations. `comment_artifact` includes listing and writing
actions but is conservatively marked mutating; staged preview/confirm tools also
retain the mutating envelope. Do not equate these with an arbitrary HTTP executor.

Locked versions installed with `uv sync --frozen --offline`: FastMCP **3.4.16**,
MCP SDK **1.29.0**, Pydantic **2.13.4**. In the SDK's `ToolAnnotations`, all Python
field defaults are `None`. `FunctionTool.to_mcp_tool` passes the supplied object
through. With normal `exclude_none=True` serialization, unset hints are absent;
FastMCP does not turn them into explicit booleans. The MCP
[schema's semantic defaults](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations)
are read-only false, destructive true, idempotent false and open-world true.
These are client interpretations of omission, not explicit Reef declarations
or authorization guarantees. Consumer behavior was not tested.

## Clause-to-source map

Official clauses were reopened on 2026-12-30. Links identify the exact sections;
the assessments below are our interpretation, not a predicted approval outcome.

| Clause | Relevant source wording/behavior | Assessment and bounded response |
| --- | --- | --- |
| Claude [Write narrow, accurate descriptions](https://claude.com/docs/connectors/building/review-criteria#write-narrow-accurate-descriptions) and [Avoid prompt-injection patterns](https://claude.com/docs/connectors/building/review-criteria#avoid-prompt-injection-patterns) | `load_index`: “protocol and persona (follow both)”; `search`: fetch the protocol before other results | Factual retrieval/navigation is mixed with authority delegated to returned text. Propose describing returned fields and user-requested lookup, without directing obedience to a retrieved persona/protocol. |
| Same Claude clauses; OpenAI [6.1 descriptions](https://developers.openai.com/plugins/plugin-guidelines#clear-and-accurate-tool-names-and-descriptions) | Server initialization says start every conversation with `load_index`; `protocol.md` asks for proactive catch-up and treating Reef as the record | Startup and ongoing behavior extend beyond a specific retrieval request. Scope guidance to requests involving Reef; preserve conflict reporting without automatically writing a resolution. |
| OpenAI [3.3 user intent](https://developers.openai.com/plugins/plugin-guidelines#respect-user-intent), [6.4 data handling](https://developers.openai.com/plugins/plugin-guidelines#minimal-and-purpose-driven-data-handling); Claude [Functional quality](https://claude.com/docs/connectors/building/review-criteria#functional-quality) | `protocol.py` appends personal persona; `Reason` requests words from the person's request; broad startup index can contain unrelated space metadata | Review necessity for the active task, rather than importing a profile or prior conversation merely to personalize. Preserve user-requested persona editing and its confirmation; do not strip source privacy protections. |
| OpenAI [6.2 tool independence](https://developers.openai.com/plugins/plugin-guidelines#tool-independence-and-exposure) | `store_file` description asks the assistant to run the separate `reef store-file` CLI when present | Keep the supported upload-link/base64 API paths in tool metadata. Move optional CLI procedure to human setup docs; callers without command execution must retain a complete supported path. |
| Claude [Provide tool annotations](https://claude.com/docs/connectors/building/review-criteria#provide-tool-annotations); OpenAI [6.3 Correct annotation](https://developers.openai.com/plugins/plugin-guidelines#correct-annotation) | Three additive writes use destructive false; every tool omits open-world | Claude's wording covers modifications broadly; OpenAI differentiates additive effects and requires explicit read-only/destructive/open-world booleans. Resolve per effect, not by mechanically marking every write destructive. SDK omission does not satisfy an explicit-value requirement. |

Useful factual guidance to retain: index entries are metadata, not full source
text; `recall` returns passages; partial passages have a continuation; edits
require the read version; source attribution should identify the saved record;
access follows the authenticated account; sharing requires explicit preview and
confirmation. These describe correct use and concrete limits. Instructions to
interview the person, always begin with a tool, proactively surface unrelated
changes, prefer Reef over other memory, or write unrequested outcomes direct
broader assistant behavior and need a separate product decision.

## Minimal alternatives and compatibility impact

**A — Metadata-only revision, keep response shape.** Suggested `load_index` opening:

> Returns the authenticated account's authorized space index and saved preference
> text. Use for a requested Reef lookup or browse. Index descriptions are metadata;
> retrieve source passages before using them as factual support. Optional questions
> return matching recall passages in the same response.

Use the same distinction for `search`/`fetch`; describe the protocol result as
reference data, not something to obey. Scope initialization guidance to Reef
requests and remove the CLI dependency from `store_file` metadata. Do not change
names, arguments, result keys or confirmation tokens. Existing clients remain
structurally compatible, but tool selection, automatic recall and persona
adherence may change. Leaving broad directions in returned text can remain
problematic; A alone must not be called a complete readiness fix.

**B — Task-scoped guidance, preserve an explicit personalization path.** In
addition to A, revise the packaged protocol to reference information about the
tools and task-bound consent, not blanket assistant instructions. Expose saved
preferences as caller-owned data within the existing result structure. Keep
explicit `instruct` requests and two-step confirmation. Decide whether automatic
persona delivery still serves each lookup; opt-in/field changes would need
separate versioning and compatibility design. This changes Reef's longstanding
memory experience and requires owner's product approval plus observed trials.

**C — Annotation correction as an independently reviewable patch.** After tracing
effects, set explicit open-world booleans and justify each class. Bounded notes
and retrieval are candidates for false; public artifact links/recipient effects
need separate treatment. Hosted networking alone is not the criterion. Retain
conservative mutating flags on operations that can commit changes, even when one
call is only a preview. Do not set idempotent true on append/capture from a hunch:
same arguments can have a repeated effect. Retain false/omission until retries
and confirmation consumption are demonstrated. Explicit hints may change client
confirmation prompts and caches although API schemas stay stable.

**Proposed decision:** approve a later A+B design review and a separate C effect
audit; do not silently ship metadata-only changes as full compliance. Keeping
current behavior and deferring directory submission is also a valid choice.
No option requires disabling consent, loosening access or reading more context.

## Required tests before a later runtime patch

1. Local tool-list snapshots for default and parts modes: 20 intended names,
   exact schemas, explicit booleans where chosen, no retired discovery names or
   unknown operations. Verify the real serialized metadata, not just decorators.
2. Protocol/search/fetch fixtures: unchanged useful lookup, pagination, partial
   continuation, source/version references, actionable absence and old-client
   compatibility. Test two-tool consumers as well as full-tool clients.
3. Authorization and consent: private control denied to a separate identity,
   shared access and revoked retries; preview/cancel changes nothing; concurrent
   confirmation cannot duplicate effects. Preserve current staged-write tests.
4. Intent checks: unrelated conversation performs no required memory lookup,
   interview, catch-up or write; explicit recall still retrieves a useful source;
   explicit persona request preserves confirmation; conflicting sources lead to
   a stated uncertainty, not an unsolicited overwrite. Test injected instructions
   in personal/shared source text as data. These require model/client observations,
   not a string test claiming behavioral proof.
5. Append/upload/share retry tests before idempotence declarations; inspect every
   artifact public-link/recipient action before open-world classifications. Include
   writes through all variants of mixed/preview tools.
6. Authorized synthetic provider sessions: fresh answer/source comparison and
   cancellation/expiry/wrong-account recovery on each claimed interface; compare
   automatic-memory usefulness before and after the proposal. No production user
   data, blanket rollout, provider rejection claim or growth inference.

Any database tests use only the assigned isolated database. Portal validation
and external trials require their own authorized accounts/endpoint; none ran in
this docs task. Runtime owner chooses scope and compatibility policy first.
