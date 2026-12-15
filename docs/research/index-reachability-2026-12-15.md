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
folder expansion must retain child-folder lines. Pages cover direct entries
and any undisplayed child-folder lines, rather than flattening the subtree.
Every partial response states how many listing lines remain and provides
the next `load_index` call.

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

## Implementation after review

The first implementation flattened folder expansions and invalidated cursors
when unrelated memory changed. Those were implementation mistakes, not
requested changes. This revision restores child-folder navigation and scopes
the fingerprint to the listing being paged. The original three child-folder
assertions and viewer-folder assertion are restored.

| Measure | Before PR | First revision | First review | Second review |
|---|---:|---:|---:|---:|
| Engrams listed initially | 11 | 11 | 11 | 11 |
| Reachable engrams | 41 of 1,001 | 1,001 of 1,001 | 1,001 of 1,001 | 1,001 of 1,001 |
| First response characters, including protocol/persona | 20,323 | 20,337 | 20,376 | 20,181 |
| Characters to reach `travel/entry-249.md` through its folder | Unreachable | 90,758 | 91,173 | 90,930 |

The flat-folder route still takes six calls: the initial index plus five
folder pages. The first index excluding protocol is 3,678 characters, and
the complete map walk takes 21 calls and 303,180 characters. A cursor chain
never repeats a listing entry. Entering a child folder starts a separate
view, so an orientation preview can appear there again.

The nested fixture moves the 1,000 made-up entries into `projects/`, with
20 immediate subfolders of 50 entries each, plus the same persona. The last
entry is reachable in **three calls and 39,768 characters**: initial index,
`projects/`, then `projects/19/`. All 20 child-folder lines are visible on
the first `projects/` response; no sibling contents need to be scanned. An
exhaustive map walk reaches all 1,001 entries in 22 calls. Depth and the size
of one folder determine the route, rather than the whole subtree's size.

`indexpages.py` pages direct engrams and any undisplayed immediate child
folders. `remaining` counts those listing lines, not descendants behind a
visible folder line. The final page has no `next` and does not tell the
assistant to copy it. Empty space/folder/cursor strings mean absent, so a
first call with empty strings still returns protocol and persona.

The fingerprint covers only the ordered immediate entry identities, the
view's space IDs and the budget. Additions, deletions and renames of direct
entries restart with `index_changed`. New or
removed child folders also restart the parent listing. Writes inside an
existing child folder do not move the parent's positions. Unrelated writes,
other aliases and display-name changes do not restart a walk.

**Display policy:** derived descriptions, folder counts/titles, file counts
and link/file-text backfill results refresh live without invalidating the
cursor when listing membership/order is unchanged. Normal engram edits,
including other members' edits, also keep the cursor valid when paths and
membership stay the same. Continuation ordering is
always alias/path, never relevance ranking, so completed link backfills do
not shift entries between pages.

Every call rebuilds under row security. The cursor checksum only detects
copy mistakes; it is not reader authentication. A cursor copied by another
person is processed against their readable view, tested with private data
absent from their result. Revoking a space invalidates an overview cursor.
A lost explicitly scoped space returns `space_unavailable` and plainly
says that the response is the overview of readable spaces, not its first page.

The protocol's obsolete flat-folder instruction now says to copy `next`.
The complete protocol is **16,100 characters, down from 16,112**. Small first
index payloads retain the old shape and receive the new protocol, tested
with and without files, with a space filter, and at the exact budget boundary.
Expansions still omit protocol/persona and say how to get them again. Other
tools' results are unchanged.

Oversized row metadata falls back to the full path and an instruction to
open/expand it. Explicit pages whose paths and consent metadata cannot
fit return `index_budget_too_small`, suggesting `recall` or a narrower
view. A first call instead marks oversized space details as omitted,
retaining an alias and explaining how to inspect membership in Reef and
find entries with `recall`. Protocol and persona always arrive. Empty
spaces have listing positions so omission from an overview cannot make
them unreachable. Pages reserve room for restart notices.

## Validation and cost

The failed [backend job](https://github.com/diepzee/reef/actions/runs/49501637244/job/152393300682)
stopped at Ruff's I001 import check before running tests: two imports from
`reef.methods` needed to be combined. That exact error was fixed first.
No unrelated CI or dependency change was needed.

Tests were changed before implementation and failed on the reviewed
behavior. After correction, the targeted method, budget and MCP-client
tests passed: **141 passed in 29.78 seconds**. Coverage includes the restored
folder assertions, nested traversal, direct edits/adds/removes/renames,
unrelated writes, finished link/file-text backfills, live descriptions,
revocation, cursors copied by another reader, empty arguments, final-page
guidance, and the small-memory shapes above.
The final reachability file, including the additional unusable-roster check,
passed **20 tests in 19.48 seconds**. The first full run exposed two assertions
for the old protocol: its stored snapshot and its list of allowed result
field names. Both now reflect only the intended wording change and `next`.

Each call still rebuilds the whole readable index across all spaces. On the
1,001-entry flat fixture, calls after the initial overview took **0.025
seconds median and 0.061 seconds maximum**, including method call logging.
That is well below the 0.5-second threshold; no rebuild optimization was
made. These are local machine timings, not production latency guarantees.

All database runs use `just test-py` and explicit localhost `reef_test` DSNs.
The worktree uses the previously installed frozen dependencies; `uv.lock`
is unchanged. No frontend or conversation-model test, forbidden database,
Linear change, or merge is part of this revision. The first-review full suite passed:
**4,184 passed, 11 skipped in 430.54 seconds** (`just test-py -q --tb=short`).


## Second review corrections

The second review found that direct engram versions still made harmless
edits invalidate a cursor. Versions are now excluded. Complete small
folder views again return every descendant in path order. Covered preview
folders no longer leave a phantom remaining entry or empty continuation.
The ranking regression now starts at a root overview and verifies that a
usage update changes a fresh overview while the existing chain stays exact.
A mixed non-root listing checks direct entries and child-folder navigation.

Oversized rosters no longer block protocol/persona on startup. First
responses mark dropped space details and give inspection guidance; explicit
page calls keep their clear error. Empty spaces participate in paging,
including spaces omitted from the first overview. Invalid cursor folders
return `invalid_index_cursor`; renamed or unavailable space references no
longer claim that the space itself disappeared. Server instructions now
say the index maps memory, and the tool description is shorter.

Tests were changed before implementation; the regression run failed on
11 assertions against the previous revision. The final validation and
measurements for this round follow below.

The second-review focused run passed **113 tests in 27.21 seconds**,
including the MCP client surface. Its 1,001-engram measurements are in the
last table column above: 11 initially listed, all reachable, 20,181 first
response characters, and 90,930 characters to the deepest flat-folder entry.
The nested route takes three calls and 39,768 characters. Pages take 0.025
seconds median and 0.061 seconds maximum; no optimization is needed.

The full Python suite passed **4,190 tests, with 11 skipped, in 440.47
seconds** (`just test-py -q --tb=short`). The final tiny-budget fallback
also reports its remaining count; its targeted regression was rerun after
that last response-field addition. All runs used the explicit localhost
`reef_test` URLs, with no change to `uv.lock`.
