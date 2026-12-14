# Gather dream — implementation and comparison

Status: product built dark; the local Codex stand-in produced no accepted
overview. Both space attempts were refused and all human engrams were preserved.
The comparison is complete. Nothing is enabled in production. The
owner chose to build on 14 December regardless of the retrieval gate; that gate
remains the baseline, not evidence that gathering works.

Product: [PR #298](https://github.com/diepzee/reef/pull/298), code commit
`6f3b04b`. Evaluation: [PR #299](https://github.com/diepzee/reef/pull/299), stacked
on #298, with the final runner fix at `88ccf17`.

## Product decisions

[PR #298](https://github.com/diepzee/reef/pull/298) adds same-space, same-author
candidate discovery, source-linked overviews, machine-readable provenance,
live freshness checks, guarded renewal, journal and undo. The
[design](../specs/2026-12-14-dream-gather.md) was written before measurement.

The owner approved two choices: renew only untouched generated overviews in
place; preserve recall's ordinary results and append at most one current
overview that ordinary ranking puts in its first five. Its passage is at most
1,500 characters. With fewer than three surviving sources, renewal leaves the
stale overview alone and records a count. Human edits clear the current claim;
history prevents the job from taking that engram over again.

Candidate anchors are exact title phrases, capitalised title words and common
local wiki-link targets. They propose groups rather than prove identity. The
model checks differences and existing coverage first. Groups have 3–10 sources,
at most 30,000 whole-body characters and one current author; at most 32 groups
are considered. Existing action/spend caps can be tighter. This misses
paraphrases, topics without these anchors and oversized groups. No candidate
rule or prompt is tuned on the known scenarios.

A completed sweep claims the whole source-version snapshot, including work left
behind by a cap. An unchanged second dream makes no changes. The trade-off is
that capped topics wait until a source is added, edited, removed or becomes
unreachable. A failed atomic batch releases its claims so unwritten work can
be retried.

Every rendered statement has a same-space source link and a verified literal
quote in the model output. That proves citation/quote presence, not entailment.
Two independent model audits check H2–H5 and W2 in the eval. Gemini writing with
Codex checking provides provider separation; the Codex writer stand-in does not.

The migration adds provenance JSONB to current engrams and revisions. It briefly
takes exclusive table locks, with a five-second timeout and atomic rollback;
constant defaults do not rewrite the tables. Reversal drops provenance while
retaining text. The web view has one provenance/staleness line.

## Blind gate baseline

Blind set A, scored once by the coordinator; its contents were not accessed.

| Condition | Majority passes | Needed engrams seen, mean | Recalls | Tool characters |
|---|---:|---:|---:|---:|
| a: one recall | 2/20 | 2.9 of 5.5 | 1 | 7,347 |
| b: assistant loop | 5/20 | 4.6 of 5.5 | 3.5 | 47,568 |
| c: right engrams | 12/20 | all | 0 | 7,685 |

Some oracle failures were disputed scoring: unasked details and an explicitly
historical value treated as current. This comparison therefore calibrates that
specific distinction and reports expected-fact share beside strict pass/fail.
It does not change scenario facts or acceptance bars.

## Reproduction

Prerequisites: a dedicated local app-role database (`reef_dream_b` or
`reef_dream_c`) on port 5433 with the vector extension; Codex signed in for
`gpt-6.2-sol`; local Ollama with `embeddinggemma:300m`. The service was already
running on this machine and was reused, then restarted after it became
unreachable during the after-loop measurement. To start it yourself, create a scratch
folder in the worktree and run `TMPDIR="$PWD/eval/dream/build/gather-scratch"
ollama serve`. Never use the shared development database. The runner migrates
its dedicated database and rejects a superuser or row-security bypass role.

```sh
mkdir -p eval/dream/build/gather-scratch
REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  .venv/bin/python scripts/eval/dream_gather_run.py \
  --database reef_dream_b --scenarios <scenario-file.json> \
  --also-load <optional-second-file.json> --writer codex \
  --output eval/dream/results/gather-blind-b
```

Omit `--also-load` when unused. `--writer gemini` uses the real product client and
requires `REEF_DREAM_GEMINI_API_KEY` in the local environment; no key is read or
printed by the report. The runner supplies only its fictional space's consent
and switches for the dream pass. The scenario date is used; mixed dates require
an explicit `--today YYYY-MM-DD` for that single pass. Requests and verdicts are
cached with their inputs. An interrupted call requires `--retry-incomplete`.
A memory that reaches the product reranker threshold stops rather than silently
using a different search. All original author labels are saved; the existing
loader maps non-owner shared-space authors to its fictional member and imports
personal-space engrams as the owner.

To re-judge saved answers without new answer or writer calls, use the same
command with `--rejudge review2`. Results go under `rejudgements/review2`; earlier
answers and verdicts remain intact. Each overview is exported under
`overviews/<number>/overview.md`, beside source snapshots and both audits.

## Known comparison

All 20 known questions were measured three times per condition with
`gpt-6.2-sol`, the same corrected fact judge, and the same loaded memory. **a**
is one product recall; **b** is the fixed assistant loop (at most four recalls,
four opens, five refs per open and 80,000 tool-text characters). No scenario
failed structural validation or was repaired. These scores are observations,
not targets.

| Question | Kind | Before a | Before b | After a | After b |
|---|---|---:|---:|---:|---:|
| s0-01 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-02 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-03 | long_engram | 0/3 | 3/3 | 0/3 | 2/3 |
| s0-04 | scattered | 0/3 | 0/3 | 0/3 | 0/3 |
| s0-05 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-06 | stale_copy | 3/3 | 2/3 | 3/3 | 2/3 |
| s0-07 | long_engram | 0/3 | 0/3 | 0/3 | 3/3 |
| s0-08 | scattered | 0/3 | 0/3 | 0/3 | 0/3 |
| s0-09 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-10 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-11 | long_engram | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-12 | scattered | 0/3 | 0/3 | 0/3 | 0/3 |
| s0-13 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-14 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-15 | long_engram | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-16 | scattered | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-17 | crowding | 3/3 | 1/3 | 2/3 | 1/3 |
| s0-18 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-19 | long_engram | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-20 | scattered | 0/3 | 2/3 | 0/3 | 2/3 |

| Kind | Before a | Before b | After a | After b |
|---|---:|---:|---:|---:|
| all | 10/20 | 15/20 | 10/20 | 16/20 |
| crowding | 5/5 | 4/5 | 5/5 | 4/5 |
| stale_copy | 5/5 | 5/5 | 5/5 | 5/5 |
| long_engram | 0/5 | 4/5 | 0/5 | 5/5 |
| scattered | 0/5 | 2/5 | 0/5 | 2/5 |

| Condition | Recalls mean | Opens mean | Needed seen mean | Tool characters mean / maximum | Expected facts present mean |
|---|---:|---:|---:|---:|---:|
| before a | 1.00 | 0.00 | 1.35 | 6,288 / 8,412 | 68.0% |
| before b | 1.72 | 0.48 | 1.80 | 33,410 / 54,566 | 87.4% |
| after a | 1.00 | 0.00 | 1.35 | 6,288 / 8,412 | 67.6% |
| after b | 1.62 | 0.47 | 1.80 | 32,987 / 62,240 | 88.3% |

| Scattered question | Needed | Before a seen | Before b seen | After a seen | After b seen |
|---|---:|---:|---:|---:|---:|
| s0-04 | 6 | 0.00 | 2.00 | 0.00 | 2.00 |
| s0-08 | 4 | 1.00 | 2.67 | 1.00 | 2.67 |
| s0-12 | 4 | 1.00 | 1.67 | 1.00 | 2.00 |
| s0-16 | 6 | 3.00 | 6.00 | 3.00 | 6.00 |
| s0-20 | 4 | 2.00 | 3.67 | 2.00 | 3.33 |

Majority means at least two passes out of three. Tool-use and fact-share means
cover all 60 answers per condition; needed-engram counts count sources seen,
not proof that their relevant facts were read. The scattered table reports the
mean over three repeats. Complete per-answer criteria, expected-fact shares and
tool journals are in
`eval/dream/results/rug152-gather-known-2026-12-14-fixed-date/comparison.json`
and its sibling folders.

No question lost a majority pass after the dream attempt. H7's strict ranking
checks pass in tests, but these live results do **not** establish H7 with an
overview present: none was written. The extra loop pass on s0-07 is variation
on unchanged memory, not a gain from gathering. The five known scattered
questions remain at 0/5 for a and 2/5 for b.

The completed comparison used 613 journalled model calls: 34 calibration, 292
before, two writer calls and 285 after. Completed model calls took 77.2 minutes
in total, excluding interruptions and other work. There were no overview-audit calls.
Interrupted attempts and the embedding outage are separately preserved in the
run folder. This is a substantial evaluation workload; the two dream requests
alone are the product-cost measurement below.


## Validation and findings

The known memory contains 330 source engrams: the frozen world plus all 20
scenarios together. One gather sweep per space made two model requests in
56.83 seconds. Both were refused atomically:

| Space | Refusal | What the trace shows |
|---|---|---|
| Shared fictional space | `gather_too_few_sources` | The proposed overview used only two sources after separating an unrelated trip from mortgage material. |
| Personal fictional space | `gather_quote` | The model cited a request-metadata timestamp as a literal source-body quote; it also separated the previous year's concert edition. |

There were **zero overviews**, or 0 per 100 source engrams. H1 passed the exact
source-snapshot comparison. H2–H5 and W2 are **unmeasured**, not vacuous passes;
there is no accepted text to audit or export, and no five overviews for owner
review. This run does not demonstrate a useful gather job. The conservative
configured Gemini-price estimate was **US$0.087599**, within the existing cap;
actual Codex spend and thinking tokens are unavailable. Candidate skips were
21 mixed-author groups, 80 oversized groups, and 242 groups beyond the candidate
cap across both spaces. These counts describe overlapping candidate groups,
not distinct topics. No rule or prompt was adjusted after these refusals.
Each space stopped at its first invalid proposal; remaining candidates were
not judged. The run therefore cannot estimate quality across all candidate topics.
The request's `written` field comes from the engram's last-update timestamp;
frozen-world imports carry the import time, whereas added scenarios restore
their supplied dates. That field is not evidence of an event or original
authorship date. The second proposal's attempted citation exposed this limit;
the body-quote check rejected it.

Because no overview was written, before/after answer differences cannot be
attributed to gathering. The repeat measurements quantify model variation on
the unchanged memory.

Product: 364 targeted whole-file tests passed, including migration-chain checks.
The first full run found seven failures: one unknown-space guard and six tests
whose existing search boundary had been bypassed. The boundary and guard were
fixed; all 140 affected whole-file tests then passed. The second full workspace run passed: 4,062 passed, 6 skipped in 425.52 seconds. All required GitHub checks on product PR #298 pass, including backend, frontend, image, changelog and release dry run.

Eval: 31 offline tests passed, including the scenario-date and failed-service
resume regressions. During calibration, before
any scenario answers or gather calls, the driver was found to use the real date
instead of the fictional scenario date. It was stopped and corrected, preserving
completed calibration calls and retrying the interrupted call explicitly.
The original folder remains as a record. The candidate rules and prompts did
not change. The corrected run uses 15 March 2027 for the known scenarios.

Two product bugs were fixed before any gather request: a refused atomic batch
could consume earlier, unwritten proposals; a capped sweep could add more text
on an unchanged second dream. Both have fake-model regression tests. The final
product-focused run passed 30 tests in 12.84 seconds; `just lint` passed. The
full-suite result above predates the final regression additions. Completed baseline
answers were preserved, and code-hash changes were recorded beside the original
manifests. Neither correction changed candidate discovery or the model prompt.

During after-loop question s0-04, the local embedding service became unreachable.
The runner stopped before the failed recall reached the answerer. Inspection
found that the failed tool reply had nevertheless been saved as a reusable cache
entry. The resume fix saves such replies separately and requires an explicit
fresh read. Its regression test proves that the failed reply is never reused.
The same local embedding service/model was restarted; completed calls, the failed
reply and original manifest were retained. No prompt, loop budget, scenario or
accepted tool result changed. The final eval run passed 31 tests in 11.32 seconds;
lint passed again.

The original judge rejected all six correct answers that explicitly contrasted
an earlier value with the current one. The corrected instruction scopes a
prohibition explicitly qualified as “current” to current claims; an unqualified
prohibition still applies. Calibration then passed: historical contrasts and
complete paraphrases accepted, and old-current, ambiguous, missing-list-item,
distractor and outdated answers rejected. All calibration inputs and verdicts
are retained under `calibration/`.

The local writer is the labelled Codex stand-in. Its hook does not expose billed
or thinking tokens, so actual spend and thinking use cannot be certified. The
runner reports the configured Gemini-price estimate separately and conservatively
limits the stand-in's serialized output in bytes; this may refuse a result the
Gemini token ceiling could fit. W2 cannot be assessed here, and a same-provider
stand-in would not certify it even with accepted overviews. Owner review of five fictional overviews and blind set B are pending.


## Checks run

Tests used the repository test lock and worktree scratch directory, with dotenv
loading disabled. Every Python test invocation passed whole files to `just`.

| Command | Last summary line |
|---|---|
| `just test-py tests/test_*.py` (all whole files, expanded by the wrapper) | `4062 passed, 6 skipped in 425.52s (0:07:05)` |
| `just test-py tests/test_dream_gather.py tests/test_dream_time_job.py tests/test_dream_undo_exact.py` (after the two final product fixes) | `30 passed in 12.84s` |
| `just test-py tests/test_dream_gather_eval.py tests/test_dream_scattered.py tests/test_dream_headroom.py` | `31 passed in 11.32s` |
| `just lint` | `417 files already formatted` (all checks passed) |

## What remains

Neither PR is merged by this worker. Blind set B and an independent rule/code
review belong to the coordinator. W2 needs accepted overviews checked by another
provider; this Codex-only run cannot certify it. W3 needs five fictional
overviews for the owner to read. The run supplies none. No production setting
was changed, no blind content was accessed, and no scenario or B1–B12 bar changed.

A later generation-contract revision may make fewer candidates stop at these
checks, but it would need a new declared experiment. This report does not propose
weakening the source checks or count rejected proposals as successful overviews.


## Second declared experiment: revised candidates and independent topics

This is a new experiment, declared before its first model call. It replaces the
first trial's title-word candidates with the product spec's fixed section-vector
method and per-topic application. It runs the unchanged known 20 scenarios once,
with three answers per condition, the same a/b loop and fact judge, and the
labelled Codex stand-in writer. The first experiment remains untouched.

Only owner-only single-member spaces may gather, so the fictional shared space
is skipped and counted. Source quotes, output bounds, request/action/spend caps
and the stand-in's existing conservative byte ceiling remain in force. No rule,
threshold or prompt will be tuned after this trial. A bug fix would be identified
and retained with the original trace; failure or zero outputs is a result.

The local output folder is
`eval/dream/results/rug152-gather-rework-known-2026-12-14`.
The frozen manifest records code, protocol, settings, world and scenario hashes.
The database is `reef_dream_a`; the old unmerged column migration was reversed
there before applying the new isolated-table migration. No other database was
changed. The clock comes from the unchanged scenario file: 15 March 2027.
