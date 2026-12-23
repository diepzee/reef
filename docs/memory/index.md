# The budgeted index (`load_index`)

**Status:** live since 3 December 2026 (RUG-81, PR #223, release 2.9.0).

## What it does for a person

At the start of every conversation the assistant calls `load_index`. It
gets the operating protocol, the person's persona, and a map of what is in
memory: one line per engram. For a large memory that map no longer fits
in what a client accepts from one tool call. The budget keeps it small:
the most important engrams are listed, and the rest are summarised per
folder. The assistant can page through a folder or the remaining index,
and `recall` still finds every engram, listed or not.

## How it works

- `methods/find.py` (`load_index`) builds the full index from stored index
  lines. Each engram stores its own line (description, size, references;
  `indexfields.index_fields`), so `load_index` reads no bodies. The
  `backfill_index_fields` job fills lines that are out of date.
- `indexbudget.index_chars` measures the index as JSON, protocol and
  persona excluded.
- A first call also gets `artifacts`: per space the ten latest, with the
  total. It stays outside the budget, so it never costs an engram its line.
  See [artifacts.md](artifacts.md).
- **Within the budget** the complete filtered listing is returned in path
  order, including descendants on a folder call.
- **Past the budget**, `indexpages.overview` reserves space for the next
  call, then `indexbudget.budget_index` keeps:
  - every `meta/` engram;
  - ten **main engrams**, chosen by `indexbudget.rank_main_engrams`:
    distinct readable inbound links, then this person's uses in
    `engram_access` in the last 90 days, then `updated_at`; alias and path
    break ties;
  - one line per immediate child folder: how many engrams remain, the
    latest date, and three top titles in the same ranking;
  - a `notice` directing normal questions to `recall` and further inspection
    to the copyable `next` call.
- When the filtered view is too large, `load_index(space=…, folder=…)`
  retains child-folder summaries and main-entry previews. Paging lists only
  direct engrams and undisplayed child-folder lines, in alias/path order. A folder needs a space.
  `remaining` counts unlisted engram/folder lines and omitted empty
  spaces, not descendants represented by a visible folder line. A folder
  entirely covered by previews is already listed and needs no continuation.
  Copy `next` while it exists; expand a child folder to start its own view. No listing entry repeats within one cursor chain;
  orientation previews can appear again when entering a child folder.
- Continuations carry scope, snapshot, offset and the overview's listed
  positions. The copy checksum checks accidental edits, not identity or
  access. Each call rebuilds the readable index under row security, including
  when a different person copies a cursor. The fingerprint covers only the
  view's space IDs, ordered direct engram paths, child-folder
  identities, and budget. A changed listing returns `index_changed` and its
  first page again. A lost scoped space returns `space_unavailable`, explicitly
  saying its reference no longer matches and the answer is the readable overview.
- Unrelated writes and aliases do not invalidate a folder cursor. Finished
  link/file-text backfills, descriptions, file counts, folder summaries and
  membership display details refresh live without restarting while listing
  membership/order stays the same. An edit that leaves path and listing
  membership alone keeps the cursor valid, including a direct engram edit
  by another member. Writes inside an existing child folder do not move
  the parent's cursor. Usage ranking never controls continuation order.
- Expansions and continuations omit protocol and persona. Their notice
  says that `load_index()` returns them again. A first response that fits
  keeps exactly the previous index shape and carries the current protocol.
  Empty strings for space, folder and cursor mean absent; the first call
  still includes protocol and persona. Final pages do not offer a next call.
- Paths and displayed member lists are never cut. A row too large for an
  empty page is reduced to its complete path with an instruction to use `open` for
  details. If even that and its membership details cannot fit, return
  `index_budget_too_small` on an explicit page call; never silently skip
  the row. A first call always delivers protocol and persona: oversized
  space metadata becomes an alias marked `details_omitted`, with a notice
  to check members in Reef before writing and use `recall` for entries.
  Omitted empty spaces have their own page positions. If even navigation
  cannot fit, the first call explains that the index was omitted and
  suggests `recall` or a narrower view. Normal pages reserve room for a
  restart notice. Errors never ask the assistant to change server settings.
- Nothing here records use or calls a model. The web app keeps its full
  index.
- **The protocol rule** (`src/reef/protocol.md`): `recall` a subject
  before `remember`, `write` or `log`, then add the fact to the engram
  that covers it. There is no server check on `remember`.

## Switches and limits

| Variable | Default | What it does |
|---|---|---|
| `REEF_INDEX_BUDGET_CHARS` | 16,000 | Index budget in characters, protocol and persona excluded (at least 256) |

Ten main engrams is a constant in `budget_index`.

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 17 Nov 2026 | The index must never miss an engram | Wouter | Changed on 3 Dec: still true within the budget |
| 25 Nov 2026 | Build the budget right before dreaming | Wouter | Dreaming is what makes an index grow fast; nobody was near the limit |
| 3 Dec 2026 | Build the simple budget now, without a model; rank by inbound links, 90-day use, update time; recall-before-filing is a protocol rule | Wouter | Settles open point 8 of the engine design |

`rank_main_engrams` was written as the one function a dream would later
replace ("write what loads first", dream job 5). That job is frozen, so
the simple ranking stays.

## Measurements

- **Spike, 20 Nov 2026** (RUG-47): the old index of one real memory was
  215,600 characters, 87% of it file lines. Claude Code cut tool results
  over about 50,000 characters, and the cut removed the protocol. With
  every variant, lookups and briefs succeeded in all 24 runs, because the
  assistant answered through `recall`. A hidden engram mattered only for
  filing a new fact: 0 of 4 were filed to the right engram until a
  protocol rule was added.
- **27 Nov 2026:** Codex cuts a tool result at about 10,000 tokens; a
  memory of today's size already reaches that.
- **Test conversations for PR #223** (35 scenarios, locally): at 16,000
  characters 23 pass, 6 invalid (model timeouts), 1 review, 5 skips; at
  4,000 characters 27 pass, 1 fail, 2 review, 5 skips. The new
  `file-hidden-engram` scenario passed at both budgets with its target
  absent from the collapsed index.

## Known limits and open work

- **Stored groups for a large flat folder** remain deferred. Paging now
  guarantees progress for a finite, unchanged memory when its minimal
  entries and membership details fit the configured budget. Semantic
  grouping is not required for reachability.
- Pages rebuild the readable index on each call; there is no stored snapshot.
  Direct entries changing during traversal can require repeated restarts;
  unrelated writes do not. In the 1,001-entry fixture, subsequent calls took
  0.023 seconds median and 0.054 seconds maximum; no optimization was needed.
- **Phone and Claude Code measurements** of the new index were left with
  the coordinator (PR #223) and are not recorded.
- Ranking does not use activation, on purpose: there is too little usage
  data (see [usage-and-logs.md](usage-and-logs.md)).

## Links

- Spec: [`memory-engine.md`](../specs/memory-engine.md) section 3.1 and
  open point 8.
- Research: [`2026-11-20-fast-index-spike.md`](../research/2026-11-20-fast-index-spike.md).
- PR: #223. Tickets: RUG-47, RUG-81.
