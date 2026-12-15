# RUG-162: reaching a large flat memory through the index

## Reproduction before implementation

`tests/test_index_reachability.py` seeds 1,000 made-up engrams: 250 each in
`garden/`, `home/`, `projects/` and `travel/`, plus one short persona. Each
entry has a fictional title and a 212-character description. All have the
same update date, no tags, links or recorded use. This deliberately tests
whether the map works without useful ranking or grouping signals.

The test calls the real `load_index`, then follows every folder it offers.
Only the local `reef_test` database is used, through the repository's locked
`just test-py` runner. No real memory or scale-test database is accessed.

| Measure | Before |
|---|---:|
| Engrams | 1,001 |
| Listed initially | 11 |
| Reachable after every offered expansion | 41 |
| Unreachable through the index | 960 |
| Calls to exhaust the offered map | 5 |
| First index, excluding protocol | 3,808 characters |
| First index, including protocol | 20,323 characters |
| All five responses, including repeated protocol | 98,795 characters |
| First index plus last offered folder | 39,941 characters |
| Characters to reach `travel/entry-249.md` | Impossible: no route offered |

Characters mean `len(json.dumps(response))`, with default escaping and
separators. The protocol and persona add 16,515 serialized characters per
response in this fixture. Calls count `load_index` only; opening an engram
body would add one `open` call and its body size.

Validation: `just test-py tests/test_index_reachability.py -q -s`:
**1 passed in 11.82 seconds**. The first sandboxed attempt could not connect
to localhost; the authorized retry passed. This worktree has no virtual
environment, so the command used the existing repository Python via the
Justfile's `python` override. The three test DSNs were explicitly pinned
to localhost `reef_test`.

## Where and why it crops

`methods/find.py:load_index` filters the full index by folder, formats all
matching engrams, and calls `indexbudget.budget_index` if the result exceeds
16,000 characters, excluding protocol/persona. `budget_index` includes
`meta/` and at most ten other main engrams. It summarizes omitted descendants
only when their relative path contains another slash. Direct children of
the requested folder therefore have no further route. It does not fill the
unused budget with more direct children. A large flat folder returns ten
entries even when many more would fit.

This was a recorded tradeoff, not an accidental truncation:

- Commit `1a9e8aaed77270f36a35c88cbf04e0108d224780`, PR #223, 3 December
  2026, explicitly changed `docs/specs/memory-engine.md` section 3.1 from
  letting a flat expansion exceed the budget to keeping it bounded and
  pointing to `recall`. It also permits omitting whole overview entries.
- [The index guide](../memory/index.md) records client truncation as the
  reason for the budget. It records stored groups within flat folders as
  deferred to dreaming, and says the dream job that would improve the
  main-engram ranking is frozen.
- [The earlier spike](2026-11-20-fast-index-spike.md), sections 2 and 4,
  measured on-demand semantic grouping at up to 1.2 seconds, with unstable
  references and weak labels. It recommended stored groups computed in
  the background. The subsequent simple budget intentionally did not
  implement those groups.
- `tests/test_indexbudget.py` checks that flat expansions remain bounded
  and advertise `recall`; it never requires complete reachability.

## Options for the decision gate

These are design estimates, not after measurements. They assume the same
fixture and 16,000-character index budget, retain protocol delivery on every
call, and include the first index in route costs. A page holds roughly
55–57 fixture entries once metadata and continuation guidance are reserved.
The final implementation must measure the exact costs.

| Option | First response | Route to last entry in a known folder | Reachability and tradeoff |
|---|---|---|---|
| **1. Bounded pages with explicit continuation** | About 20.5–21k characters; retain ten main entries and folder summaries, add total/remaining counts and an actionable next call | First index + five folder pages: 6 calls, about 171–177k characters | All entries reachable. Low implementation cost; sequential browsing is expensive but optional. Stable alias/path ordering, not relevance ranking, drives continuation. |
| **2. Tag/date groups with a bounded fallback** | About 21–22k; useful group labels can add more | No benefit on this fixture: every entry has the same date and no tags. With one group step plus pages: 7 calls, about 188–196k characters | Tags overlap and dates can all coincide. Needs a catch-all and paging or size-based subdivision to guarantee reachability. More code and more choices for the assistant; useful only when labels actually distinguish subjects. |
| **3. Exact omission counts and “N more, use recall”** | About 20.4–20.6k | Normally 2 calls to try a topic lookup; recall response size depends on passages | Cheapest map, but no finite route guarantees an unknown omitted entry. Makes omission honest without satisfying this task's reachability requirement. |

**Recommendation: option 1.** Keep the first map focused on orientation.
Keep `recall` as the normal way to answer a question. Offer a concrete
continuation only when the assistant needs to inspect what remains. A
folder expansion should page the complete descendant list; it must not
repeat the same ten ranked entries on each call. Every partial response
must say how many entries remain and provide the next `load_index` call.

The continuation must also work from the overview, so root-level entries,
folders whose summaries do not fit, and omitted spaces do not become a
second reachability hole. Continue in deterministic alias/path order and
reapply access checks each time. Whole-entry size, minimum-budget behavior,
invalid or cross-scope cursors, and changes between calls need tests. The
guarantee is for a finite, unchanged readable memory; no traversal can
finish a memory that is growing faster than it is read.

Repeated protocol dominates the route cost: five expansions add 82,575
characters of protocol alone. Suppressing it on explicit continuation
would reduce the option-1 route to roughly 89–95k characters. That is a
separate response-contract decision; the estimates above do not assume it.

## Approved implementation and measurements

The coordinator selected option 1 and explicitly approved omitting protocol
and persona on both continuations and folder expansions. Each such response
says `Protocol and persona omitted; load_index() returns them again.` The
first response must stay within 21,000 characters on this fixture. A changed
memory must explicitly restart the traversal rather than silently use an
old offset. Small first responses must remain exactly unchanged.

| Measure | Before | After |
|---|---:|---:|
| Engrams listed initially | 11 | 11 |
| Engrams reachable through the index | 41 of 1,001 | 1,001 of 1,001 |
| Characters in first response, including protocol/persona | 20,323 | 20,337 |
| Characters to reach `travel/entry-249.md` through its folder | Unreachable | 90,758 |

The after route is the first index plus five folder pages: six calls in all.
The first index excluding protocol is 3,822 characters. An exhaustive walk
from the overview follows 18 continuations (19 calls total) and returns
299,133 characters; every reference appears exactly once in that traversal.
That complete walk now does substantially more work than the old five-call
walk, which stopped with 960 entries still missing. A folder expansion starts
its own traversal; it may include entries already seen in the overview.

`indexpages.py` reserves room for a copyable `next` call before filling each
page. Continuations sort by alias and path; the initial overview's listed
positions are excluded without re-running its relevance ranking. Remaining
counts are exact. A snapshot digest covers current versions, paths, index
metadata, access metadata and budget. A changed snapshot returns
`error: index_changed`, a clear restart notice, and the current first page.
Losing the scoped space restarts at the readable overview. Every call
reapplies row security; cursors are not authorization tokens or stored
snapshots. No schema, background job, model call or new configuration was
needed.

Two edge cases refine the proposed implementation:

- If a single line's title or description cannot fit an empty page, return
  its complete path with an instruction to use `open` for details. Keeping
  the old whole-line omission would violate reachability.
- If the configured budget cannot fit even a path, its membership details
  and continuation, return `index_budget_too_small` with instructions to
  increase the budget. This is explicit failure, not silent omission. A
  finite traversal requires a stable memory and a budget large enough for
  those minimal entries.

The operating protocol text itself is unchanged, preserving the exact small
first response. The updated tool description, each response's notice, and
the maintainer guides describe the new paging workflow. No other tool's
result changes.

Tests were written and run before implementation: the reachability test
failed against the old result, which had no `remaining` or continuation.
The targeted method, budget and real MCP-client tests then passed:
**131 passed in 29.25 seconds**. They cover complete traversal and counts,
small-response equality, stale references after insertion/deletion/edit/
rename/access changes, lost membership, usage ranking changes, malformed
and other-reader cursors, omitted spaces/folders/root rows, oversized Unicode
metadata and an insufficient budget.

The first full-suite attempt could not collect reading tests because the
shared virtual environment lacked dependencies. `uv sync --frozen` created
a worktree-local environment from the existing lockfile; `uv.lock` remained
unchanged. All database runs use `just test-py` and explicit localhost
`reef_test` DSNs. The full suite with the frozen dependencies passed:
**4,173 passed, 11 skipped in 441.87 seconds** (`just test-py -q --tb=short`).
No frontend, conversation-model or production test ran. No Linear ticket
was changed, and no merge was performed.
