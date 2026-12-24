# Reef's memory: the maintainers' guide

Written 8 December 2026. It covers the memory work from November 2026 on:
what is live, what is switched off, and what was stopped, and why.

Start here. Each part has its own page. The design document that holds the
full detail is [`docs/specs/memory-engine.md`](../specs/memory-engine.md);
these pages summarise it, add what happened after it, and say where it is
out of date.

## What Reef's memory is

Reef is a memory that a person shares with their assistants, and with the
other people in their spaces. An assistant reaches it through MCP from any
model, so **Reef, not the model, has to find the right thing.**

The memory is made of:

- **Engrams:** Markdown notes in a space. Every save keeps a full revision.
- **Files:** documents and images stored beside the engrams. Reef reads the
  text inside them.
- **Links:** `[[wiki links]]` between engrams, and typed links such as
  "replaces".
- **Records of use:** which engrams a person opened or wrote, what they
  searched for, and which tools their assistant called. Each is private to
  that person.

Two layers were planned on top of that (RUG-20):

1. **Finding.** Search by words and by meaning, in English and Dutch,
   inside files too. **Built and live.**
2. **Self-organising.** Use shapes ranking, engrams used together become
   associated, and a background "dream" tidies memory. **Partly built,
   switched off, and frozen on 8 December 2026.** See
   [engine-redesign.md](engine-redesign.md).

## Map of the parts

| Page | What it covers |
|---|---|
| [search.md](search.md) | Words, meaning, the merge of the two, reranking, passages, typed codes, files beside engrams, per-account Memory settings |
| [tools.md](tools.md) | The seventeen workflow tools that assistants call |
| [spaces-and-sharing.md](spaces-and-sharing.md) | Personal and shared spaces, members, `share`, the "Allow outside AI" setting |
| [links.md](links.md) | Wiki links, typed links, replaced engrams |
| [usage-and-logs.md](usage-and-logs.md) | The usage log and activation, the search log, the call log, totals across people |
| [index.md](index.md) | The budgeted `load_index` |
| [priming-spreading.md](priming-spreading.md) | Priming, spreading and the recall path |
| [files.md](files.md) | Reading the text inside files: phase 1 live, phase 2 dropped |
| [artifacts.md](artifacts.md) | Charts, diagrams and documents an assistant made: kept beside memory, never part of it |
| [dreaming.md](dreaming.md) | Journal, undo, checks, job 1 (parked), job 2 (parked before build) |
| [engine-redesign.md](engine-redesign.md) | The self-organising redesign (RUG-20) and why it is frozen |
| [measurement.md](measurement.md) | The benchmark, the private set, the eval world, the dream world, test conversations, scripts |
| [lessons.md](lessons.md) | What worked and what did not |

## Status

"Live" means on in production for everyone. "Off" means built and
switched off. "Parked" means built or designed, measured, and stopped.
"Frozen" means no work until the freeze is lifted. "Dropped" means
stopped for good unless the facts change.

| Part | Status | Since | Ticket |
|---|---|---|---|
| Search by words (English and Dutch) | Live | before November | |
| Search by meaning (EmbeddingGemma 300m) | Live | 19 Nov 2026 | RUG-35 |
| Reranker (bge-reranker-v2-m3), memories of 1,000+ engrams | Live, for large memories only | 19 Nov 2026 | RUG-43, RUG-44 |
| Merge constant `rrf_k` 10 | Live | 2 Dec 2026 | RUG-104 |
| Typed codes first | Live (default on, per-account switch) | 2 Dec 2026 | RUG-104 |
| Sixteen workflow tools | Live | 20 Nov 2026 | RUG-40 |
| Wiki links and backlinks | Live | 18 Nov 2026 | RUG-36 |
| Typed links, "replaces" steps back in search | Live | 27 Nov 2026 | RUG-36, RUG-97 |
| Usage log and activation | Live (recorded; a search lift from it is off by default) | 18 Nov 2026 | RUG-23 |
| Search log | Live | 19 Nov 2026 | RUG-34, RUG-89 |
| Call log | Live | 23 Nov 2026 | RUG-40, RUG-45 |
| Per-account Memory settings | Live | 1 Dec 2026 | RUG-103 |
| Reading files, phase 1 (local) | Live | 25 Nov 2026 | RUG-37, RUG-60 |
| Reading files, phase 2 (Gemini for poor scans) | Dropped before build | 8 Dec 2026 | RUG-37 |
| Budgeted `load_index` | Live | 3 Dec 2026 | RUG-81 |
| Priming and spreading | Off (per-account opt-in possible) | 30 Nov 2026 | RUG-25, RUG-38 |
| Dream journal, undo and checks | Built; nothing writes to them in production | 4 Dec 2026 | RUG-26, RUG-27 |
| Dream job 1, bring time up to date | Parked | 8 Dec 2026 | RUG-28 |
| Dream job 2, resolve contradictions | Parked before build | 8 Dec 2026 | RUG-28 |
| Dream jobs 3 to 5, associations, learned cues, dormancy, episodes, gists | Frozen, not built | 8 Dec 2026 | RUG-20 and children |
| Eval world | Live as the yardstick | 30 Nov 2026 | RUG-102 |
| Dream world | Built | 4 Dec 2026 | RUG-28 |

"Live" dates are the day the change reached production or was switched on,
from the runbook and the tickets. The reranker runs only for a memory of
1,000 engrams or more. The real memories measured so far were far smaller,
so in practice it rarely or never runs (see [search.md](search.md)).

## Rules that hold everywhere

From section 1 of [`memory-engine.md`](../specs/memory-engine.md). These
still hold after the freeze.

1. **The database enforces who sees what.** Every read and write runs as
   the person, under row-level security. The worker arms itself as the
   person each job is for.
2. **What a person does is private to them.** Usage, activation and the
   search and call logs are visible only to their owner, also in a shared
   space. Across people, only totals can be read.
3. **Engram text stays inside Reef.** Embedding and reranking run on
   services the deployment runs itself. The only exception that was built
   is dreaming with an outside model, behind four switches that are all
   off.
4. **Revertible.** Every change is a revision. Every change a dream makes
   is journalled and can be undone.
5. **One switch per mechanism, and numbers decide.** A mechanism goes on
   for everyone only after it passes its measured gate.
6. **No model call when nothing changed.** Hash the text sent, check again
   in the job, wait a little, cap per person per day.
7. **Stored text is data, never instructions.**

## Where things are

- Code: `src/reef/`. Search is `search.py`; tools are `server.py` and
  `methods/`; the worker is `worker.py` and `jobs.py`; row security is
  `rls.py`; settings are `config.py`.
- Settings: every `REEF_*` variable has a description in `config.py`. The
  runbook's "Reference" table lists them all.
- Operating it: [`docs/runbook.md`](../runbook.md).
- Terms: [`docs/glossary.md`](../glossary.md).
- What users read: the "How Reef remembers" section of
  [`site/docs.html`](../../site/docs.html) (served at `/docs#memory`).
