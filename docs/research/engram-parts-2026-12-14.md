# RUG-158: reading one part of a long engram

This is the historical first implementation and measurement. The current
design, review fixes and frozen three-policy measurement are in the
[review rework report](engram-parts-review-2026-12-14.md).

## Design fixed before measurement

- Ref: `space/path.md#part=1:<body-sha256>:block.offset-block.offset`.
  Blocks are one-based; offsets count Unicode characters; ends are exclusive.
  Format 1 and markdown-it-py 4.2.0 are pinned. The body digest identifies
  exactly the text being numbered, independent of title/tag edits.
- Markdown source blocks retain all characters. Tables, fences and front
  matter stay whole; offsets handle blocks larger than the read budget.
- A part carries at most 5,000 core characters plus 500 context characters
  on either side. The fixed 6,000-body-character budget was selected as four
  recall passages of reading space, before inspecting measurement outcomes.
  Metadata is additional: a full outline of a heading-heavy body can be large.
- Changed body: refuse every old ref with `engram_changed` and the selected
  body's outline. With `as_of`, compare against the historical body. No diff,
  nearest-match heuristic or duplicate-paragraph guess is attempted.
- Other matches: up to three refs and heading paths, no extra passage text.
  Match at least two distinct query words of length four or more (one for a
  single-word query), excluding common question words; casefold, no stemming.
  Reuse already-read bodies; no added SQL statement or embedding call.
- Plain opens and engrams of at most 6,000 characters retain their payloads.
  Long passages become literal source slices because the old presentation
  could include synthetic title/heading text that has no source block ID.
- Rejected: several returned passages per engram (RUG-149 V1/V3), a new tool,
  model-based selection, automatic whole opening, diff-based relocation,
  splitting a large Markdown block into invented smaller blocks, and tuning
  the budget to the question set.

## Frozen deterministic comparison

The eight public questions are the five original `long_engram` questions
and three existing conversation fixtures. Exact source lines were frozen as
evidence in `eval/dream/headroom/parts-known.json` before the run. All scenarios
share one fictional memory; normal recall can return distractors.

Lexical retrieval only; no answer, opening, embedding or judge model. Fixed
policy: open the first two partial hits; after also follows their suggested
parts. Evidence never directs opening or stopping. Both conditions returned
identical ranked whole refs. All required evidence was delivered in **8/8**
questions in each condition; this is coverage, not answer correctness.

| Question | Before JSON chars | After JSON chars | Before opens | After opens | Evidence before / after |
|---|---:|---:|---:|---:|---|
| s0-03, house keys | 21,755 | 30,051 | 2 | 3 | all / all |
| s0-07, migration runs | 17,820 | 17,820 | 2 | 2 | all / all |
| s0-11, pottery glaze | 21,750 | 24,681 | 2 | 2 | all / all |
| s0-15, knee recovery | 19,748 | 19,931 | 2 | 2 | all / all |
| s0-19, school fair | 27,517 | 22,985 | 2 | 2 | all / all |
| long-engram-deep-fact | 28,399 | 32,537 | 2 | 3 | all / all |
| long-engram-spread-facts | 41,920 | 34,703 | 2 | 3 | all / all |
| long-engram-no-open-needed | 27,612 | 22,476 | 2 | 2 | all / all |
| **Mean** | **25,815.1** | **25,648.0** | **2.0** | **2.4** | **8/8 / 8/8** |

Mean body/passage characters: **22,986.2 before; 19,317.2 after**. Full JSON
counts include metadata, outlines and copyable refs. Outlines offset most of
the body savings in this small set. Four original long cases are below the
new 6,000-character threshold; their own short-source behavior stays unchanged,
although other hits may be long. The no-open-needed control is unnecessarily
opened by this fixed policy, deliberately exposing that policy's cost.

Reproduce with the deterministic command and blind scenario format in
[`RECALL-LONG.md`](../../eval/dream/headroom/RECALL-LONG.md). Local exact
deliveries and code/input digests are under
`eval/dream/results/rug158-known-03/`. The final run includes the oversized
paragraph offset fix described below; budgets and scenarios stayed frozen.
The compact result is committed as
[`parts-result-v1.json`](../../eval/dream/headroom/parts-result-v1.json).
Private questions were never inspected.

## Validation and remaining work

- Focused initial run: **75 passed** (`test_engram_parts.py`,
  `test_recall_completeness.py`, `test_method_find.py`). The first sandboxed
  attempt failed to connect to local PostgreSQL and ran no assertions;
  the authorized rerun passed.
- `JUST_DOTENV_LOAD=false just lint`: passed.
- An added deep-paragraph test caught a real edge case: a semantic piece can
  start inside a word, where the snippet locator's word-boundary check refuses
  it. Part shaping now locates exact source text before using the normalized
  snippet fallback. The test verifies a nonzero offset in a single large block.
- Full local conversation set, once: **31 pass, 1 review, 5 skipped, 2 fail**,
  using gpt-6-astra with lexical retrieval. The five skips require the absent
  local file service. `not-in-memory` is explicitly marked for human review.
  All seeded engrams were removed by the final reset. Report:
  `~/.reef-conversations/reports/2026-12-14T15-30-28Z-local.md`.
- Both conversation failures were mandatory-open assertions: recall had
  delivered the exact replay limit, and both answers correctly said 47 minutes.
  The original deep-fact question, fixture and answer checks are unchanged;
  it now requires the exact evidence from the correct source, through recall
  or open, instead of an unnecessary open. The new part-only question now
  explicitly requests a part read. Its checks still forbid a whole read.
  This test adjustment follows the protocol's “open only when needed” rule;
  no product budget or selection rule was tuned to the outcomes.
- The first backend CI run completed with 4,099 passes and three stale
  expectations: the scenario count, the protocol result-field vocabulary,
  and a long-passage assertion that still expected a synthetic title prefix.
  Those assertions were updated; the last now also checks the part contains
  the exact source passage.
- Final whole-suite, targeted conversation and CI results are recorded in
  [PR #303](https://github.com/diepzee/reef/pull/303), alongside this design
  and measurement table.

No Linear changes were made, per the task's explicit rule. The dispatched
fresh worktree/branch was used; it began exactly at `origin/main` (`e458263`).
No changes to other PRs, no `uv.lock` commit, no web-app change and no merge.

Do not treat this as proof of semantic retrieval quality, assistant opening
judgment, or savings on real 83,000-character engrams. The blind final set and
independent review remain necessary. Full-outline metadata is deliberately
outside the body cap and should be considered when judging total delivery cost.
