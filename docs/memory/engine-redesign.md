# The self-organising redesign (RUG-20)

**Status: frozen on 8 December 2026, by Wouter.** No work on RUG-20 or
its open children until the freeze is lifted.

## What it was for

RUG-20 (17 November 2026) set out to make Reef's memory organise itself:

- use shapes what comes up first (activation);
- engrams used together become associated;
- recent use primes each search;
- a dream reorganises memory without asking, journalled and revertible.

Standing rule: every mechanism has its own switch, and one that does not
measurably improve results is removed.

## What was built, and what came of it

| Ticket | What | Outcome |
|---|---|---|
| RUG-21 | Map the design onto the codebase | Done |
| RUG-33 | Worker, jobs, pgvector, stored index lines | Done, live |
| RUG-23 | Usage log and activation | Done, live; only an unmeasured search lift, off by default, ranks by it (RUG-155) |
| RUG-34 | Benchmark, private set, search log | Done, live |
| RUG-35 | Search by meaning, reranker | Done, live |
| RUG-36 | Links, typed links, replaced engrams | Done, live |
| RUG-37 | Reading files | Phase 1 live; phase 2 dropped 8 Dec |
| RUG-40 | Workflow tool set | Done, live |
| RUG-42 | One canonical design document | Done (`memory-engine.md`) |
| RUG-25 | Priming, spreading, recall path | Built, off; no gain |
| RUG-26, RUG-27 | Dream journal, undo, checks | Built; no dream runs |
| RUG-28 | Dreaming | Job 1 parked; job 2 parked before build |
| RUG-81 | Budgeted index | Done, live |
| RUG-102 | Eval world | Done |

## What is frozen

| Ticket | What | State |
|---|---|---|
| RUG-22 | The four open design questions | Backlog, frozen |
| RUG-24 | Episodes and gists | Backlog, frozen |
| RUG-29 | Associations from co-use | Backlog, frozen |
| RUG-30 | Learned cues from failed searches | Backlog, frozen |
| RUG-31 | Dormancy | Backlog, frozen |
| RUG-32 | Associative test set, drift metric | Backlog, frozen |
| RUG-38 | Priming and spreading on for everyone? | Backlog, frozen (answered "off" on 1 Dec) |
| RUG-39 | Dreaming merges duplicates | Backlog, frozen |
| RUG-41 | A system account for shared spaces | Backlog, frozen |

Dream jobs 3 to 5 (merge duplicates, organise pages, write what loads
first) belong here too: designed, not built.

## Why it is frozen

From the freeze comment on each ticket (8 December 2026):

- Job 1, bringing time up to date, gained 0 of 18 questions.
- Job 2, contradictions, had room to improve on only 4 of 20.
- **When recall returns the right notes, a good answering model already
  does most of what this work aimed at.**

Two earlier signals pointed the same way:

- Priming and spreading gained nothing on the eval world (30 Nov); most
  misses started too low for a bounded lift.
- Lowering the merge constant (`rrf_k` 60 → 10, 2 Dec) gained more than
  any self-organising mechanism: 244 → 261 of 284 in the first five.

And the data that use-based mechanisms need does not exist: production had
2 usage rows against 91 searches in ten days.

## How to unfreeze a ticket

Run a cheap check first: write the ticket's questions and show that they
fail without the feature, and that they pass when the answerer gets the
right notes. Build only if there is enough room. See
[lessons.md](lessons.md).

## What stays true

The parts that are live keep working and keep their rules (see
[README.md](README.md)). The dream journal and undo stay in the code, so
dreams that never ran need nothing, and the switches stay off.

## Where docs and code disagree

[`memory-engine.md`](../specs/memory-engine.md) does not mention the
freeze. Its "planned" sections (3.5 to 3.8) and its build-order table
should be read as frozen or dropped as listed above.

## Links

- Design: [`memory-engine.md`](../specs/memory-engine.md),
  [`2026-12-03-dreaming-design.md`](../specs/2026-12-03-dreaming-design.md).
- Ticket: [RUG-20](https://linear.app/rugvin/issue/RUG-20/reef-memory-engine-self-organising-redesign).
