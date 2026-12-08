# The budgeted index (`load_index`)

**Status:** live since 3 December 2026 (RUG-81, PR #223, release 2.9.0).

## What it does for a person

At the start of every conversation the assistant calls `load_index`. It
gets the operating protocol, the person's persona, and a map of what is in
memory: one line per engram. For a large memory that map no longer fits
in what a client accepts from one tool call. The budget keeps it small:
the most important engrams are listed, and the rest are summarised per
folder. The assistant can open a folder, and `recall` still finds every
engram, listed or not.

## How it works

- `methods/find.py` (`load_index`) builds the full index from stored index
  lines. Each engram stores its own line (description, size, references;
  `indexfields.index_fields`), so `load_index` reads no bodies. The
  `backfill_index_fields` job fills lines that are out of date.
- `indexbudget.index_chars` measures the index as JSON, protocol and
  persona excluded.
- **Within the budget** the answer is exactly as before, in path order.
- **Past the budget**, `indexbudget.budget_index` keeps:
  - every `meta/` engram;
  - ten **main engrams**, chosen by `indexbudget.rank_main_engrams`:
    distinct readable inbound links, then this person's uses in
    `engram_access` in the last 90 days, then `updated_at`; alias and path
    break ties;
  - one line per immediate child folder: how many engrams remain, the
    latest date, and three top titles in the same ranking;
  - a `notice` that says the view is collapsed and points to
    `load_index(space=…, folder=…)` and `recall`.
- `load_index(space=…, folder=…)` opens one level down within the same
  budget. A folder needs a space and matches descendants only.
- Whole lines only. Paths and member lists are never cut. If even the
  overview does not fit, whole entries are left out with the same notice.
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

- **Stored groups for a large flat folder** were not built: they need
  dreaming to compute and name them. A flat folder that does not fit says
  it cannot collapse further and points to `recall`.
- **Phone and Claude Code measurements** of the new index were left with
  the coordinator (PR #223) and are not recorded.
- Ranking does not use activation, on purpose: there is too little usage
  data (see [usage-and-logs.md](usage-and-logs.md)).

## Links

- Spec: [`memory-engine.md`](../specs/memory-engine.md) section 3.1 and
  open point 8.
- Research: [`2026-11-20-fast-index-spike.md`](../research/2026-11-20-fast-index-spike.md).
- PR: #223. Tickets: RUG-47, RUG-81.
