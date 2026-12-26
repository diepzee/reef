# The workflow tool set

**Status:** live since 20 November 2026 (RUG-40, PR #148, release 2.0.0).

## What it does for a person

An assistant gets a small set of tools, each matching something a person asks
for: "what do I know about…", "remember this", "add to my training log",
"undo that". Before 20 November there were 31 tools that mirrored the
database (read, write, edit, delete, list, for each kind of thing). Weaker
models chose worse as that list grew.

## How it works

Each tool is a thin MCP shell in `src/reef/server.py` over a method in
`src/reef/methods/`. The method layer is shared, so a future HTTP
interface can reuse it.

| Tool | Method module | What it is for |
|---|---|---|
| `load_index` | `find.py` | Start of every conversation: protocol, persona, the index and the latest artifacts. See [index.md](index.md) |
| `recall` | `find.py` | Answer a question from the best passages, with at most three artifacts after them |
| `brief` | `find.py` | Everything that bears on a topic, for advice or preparation |
| `open` | `find.py` | Read a whole engram, a versioned part, a stored file or an artifact |
| `catch_up` | `find.py` | What changed since the person was last here, including artifacts and dreams |
| `remember` | `capture.py` | A short fact in the space's inbox, for later filing |
| `log` | `capture.py` | Add one entry to a journal or log |
| `write` | `capture.py` | Create or rewrite engrams; may carry typed links |
| `store_file` | `capture.py` | Keep a document or image |
| `keep_artifact` | `artifacts.py` | Keep a chart, diagram, web page or document the assistant made, or replace a kept one. Not memory: only its title, description and tags are for search |
| `tag` | `tagging.py` | Add tags to engrams, files and artifacts, or take them off. All or nothing |
| `correct` | `maintain.py` | Replace one exact passage of an engram or artifact |
| `undo` | `maintain.py` | Restore an earlier version of an engram or artifact, or undo a dream |
| `forget` | `maintain.py` | Delete an engram, artifact or file for good. Staged |
| `share` | `share.py` | Move a personal engram, or one section, into a shared space. Staged |
| `share_artifact` | `artifact_sharing.py` | Share one artifact with a link or an address, or stop that. Staged. See [artifacts.md](artifacts.md) |
| `instruct` | `share.py` | Replace the persona (`meta/persona.md`). Staged |
| `search`, `fetch` | `connector.py` | The fixed pair that ChatGPT-style connectors expect |

**Staged tools** (`share`, `share_artifact`, `forget`, `instruct`, and `write` with
"replaces", and `undo` of a dream) take two calls. The first changes
nothing and returns the effect in plain words and a token. The assistant
shows the person, waits for a yes, then calls again with the token as
`confirm`. A token works for ten minutes, for one person and one action,
and once (`used_write_tokens`, RUG-97). See `methods/staged.py`.

**The reason.** Every tool except `search` and `fetch` takes a `reason`:
the assistant's own words for why it called. It is kept only in the call
log (see [usage-and-logs.md](usage-and-logs.md)). `share_artifact` leaves it
out, so that a link repeated there is never kept.

**Parts of long engrams.** `REEF_SEARCH_PARTS` is off by default. When enabled,
copy `recall.read_more` to open a positional window around a passage, possibly
starting or ending mid-sentence. The engram continues outside it. A missing
answer may still be elsewhere: follow a read-on ref or open the plain ref
before concluding absence. `body` is literal; `table_header` is separate context.
Request `outline=true` for a capped outline: at most 32 entries and 4,096
JSON characters, falling back to level-two headings for dense trees.
At most eight part refs are accepted per call. Each outline entry supplies a
ready ref; retain `as_of` when following historical refs. Part reads have no
edit token, and record only the core's fraction of a whole read.
A plain ref keeps the existing whole-engram payload. Read the whole engram
before `write`, comparisons, lists, all/every questions, or when a second
part would be needed; `correct`
only needs the exact old text. A changed
body refuses the old part and supplies the current outline; `as_of` checks
against the body at that moment. Spaces and access rules are unchanged.
See [search.md](search.md#reading-parts-of-long-engrams) for the frozen format.
With the switch off, none of these part instructions or the `outline` argument
is advertised to assistants. Tool registration reads the switch at startup;
restart the server when changing it. Legacy paths without `.md` keep plain refs.

**Retired names** still answer, with a message that names the replacement
(`RETIRED` in `server.py`).

**The protocol** (`src/reef/protocol.md`) tells the assistant how to use
the tools: load the index first, `recall` before answering, `recall` a
subject before `remember`, `write` or `log`, then add the fact to the
engram that covers it (added with RUG-81).

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 18 Nov 2026 | Tools follow workflows, not tables | Wouter | What people ask for, not a CRUD API |
| 18 Nov 2026 | Cove becomes space, page becomes engram, everywhere | Wouter | Glossary; shipped with the tool set |
| 19 Nov 2026 | Clean cut on a shared method layer (approach B) | Wouter | One breaking change; methods tested once; the reason log cannot be forgotten |
| 26 Nov 2026 | An assistant's "replaces" needs two calls and a yes | Wouter | See [links.md](links.md) |
| 27 Nov 2026 | A yes works once | Wouter | RUG-97 |
| 28 Nov 2026 | The first answer of a two-call tool says what to send next | Wouter | Assistants stalled after the first call (RUG-98) |

## Measurements

No retrieval numbers: the tool set changed how assistants call Reef, not
how search ranks. It is tested by the test conversations (see
[measurement.md](measurement.md)). The call log's totals show which tools
assistants use (`just call-totals`).

## Known limits and open work

- Writers that are not people (system identities, an HTTP capture
  interface) were out of scope; they overlap with RUG-41, which is frozen.

## Links

- Spec: [`2026-11-19-workflow-tool-set-design.md`](../specs/2026-11-19-workflow-tool-set-design.md)
  (its header still says "draft for Wouter's approval"; it was approved and
  shipped on 20 November 2026).
- Runbook: "The tool set (RUG-40)".
- Research: [`2026-11-26-mcp-rejections.md`](../research/2026-11-26-mcp-rejections.md).
- PRs: #148, #180, #197, #199, #202. Tickets: RUG-40, RUG-46, RUG-97, RUG-98.
