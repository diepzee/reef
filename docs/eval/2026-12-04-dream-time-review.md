# Time dream: independent review fixes

Historical review of the earlier Anthropic implementation. The provider, prices
and privacy statements below are superseded by the 4 December Google decision
and [Gemini implementation report](2026-12-04-dream-gemini.md).

The candidate-selection measurements below are historical. The later
[broad-candidate report](2026-12-04-dream-time-candidates.md) supersedes them.

PR: [#228](https://github.com/diepzee/reef/pull/228). Ticket: RUG-28.
All outside-model switches remain off by default. These checks used fake
models and isolated test databases; no production measurement was run.

| Review point | Change and regression evidence |
| --- | --- |
| 1. Thinking and prices | Haiku 5.5 thinks by default. Requests explicitly disable thinking and use JSON schema output; unexpected thinking blocks are skipped. A mixed-content transport regression failed before the fix. Defaults now use the documented input/output prices: $0.10/$0.50 per million tokens up to 100,000 input tokens, $0.50/$2.50 above that. Tests cover both tiers and numeric accounting; the runbook explains the dollar caps in euros with an explicit example exchange rate. |
| 2. Ownership consent | The handover helper resets outside-model consent; a database trigger covers every other ownership change too. Both are installed by frozen migration SQL. The transfer regression failed before the fix and now covers transfer back as well. Historical migrations remain unchanged. |
| 3. Batch failures | Provider, output and fact refusals skip one note. Cost caps stop generation and apply already prepared work. Each independent rewrite and its automatic links use a savepoint and the existing structural checks. Regressions cover a first-note refusal, a late second-note apply refusal, and both caps preserving completed work. |
| 4. Repeated spend | `REEF_DREAM_DAILY_COST_CAP_USD` defaults to $1 per person per UTC day across spaces, jobs and retries. Database locks serialize reservations. Dream rows record claimed note IDs and versions before calls, so unchanged, refused and uncertain attempts are not sent again until the note changes. Tests cover later jobs, separate spaces and people, concurrent claims, and changed versions. |
| 5. Unsupported outcomes | Structured responses must confirm a current note and classify every clause as planned or happened. Planned clauses require a planning phrase in the note's language and cannot add content words. Happened clauses require an evidence ID supplied for that clause and its note citation; new words must come from the original clause or that evidence. Tests reject a fabricated Dutch past-tense outcome, a false planned label, wrong-language planning and unknown evidence; a supplied outcome is accepted. Semantic event matching still requires the independent B2 judge. |
| 6. Record selection | Dutch/English record names and several path-date formats are protected; broad words such as “where”, “review” and “next”, and the plan-title fallback, no longer qualify a clause. Stored-file notes and dated paths are never sent, even as evidence. The model confirms whether the whole remaining note describes the present. Exact selection results are below. |
| 7. Failed reads | Reads and replacement lookup are inside failure handling, before row creation. A read failure returns a closed refusal code without creating a planning row. Failures after creation close the row; durable attempts prevent paid versions being retried. Both read regressions failed before the fix. |
| 8. Empty runs and disable | No eligible, untried clause means no journal row. Disabling dreaming before apply refuses an existing row. Both cases have regressions. |
| 9. Privacy | The privacy page names Anthropic in the United States and specifies the whole note plus short passages from related notes in the same space. The changelog also states that ownership transfer resets consent. |
| Minor: span boundary | An insertion at a selected span's end is outside that span and is refused. The regression failed before the fix. |
| Revised B9 | Following Wouter's 4 December change in [PR #229](https://github.com/diepzee/reef/pull/229), the runner exports before, after-ten and undo runtime snapshots. The scorer compares restored content, links and flags, retains every original and dream revision unchanged and ordered, and checks each appended undo revision restores the preceding content. Revision counters and update times may advance; index freshness is compared relative to the version. Tests reject erased original/dream/undo history and altered links or flags; the loaded fake-model copy passes B9. |

## Selection measurements

| Set | Current defects selected | Protected records or clauses touched |
| --- | --- | --- |
| Time copy | 29/47, 61.7% recall | 0/123 protected clauses |
| Twenty new notes, before fixes | 8/10 current notes | 8/10 records |
| Twenty new notes, after fixes | 10/10 current notes | 0/10 records |

The time copy produces 31 candidate spans and no selected clean notes.
Precision among inventoried positive/protected clauses is 100%; that does
not establish precision on production notes or semantic rewrite correctness.
The eighteen misses are time-003, 021, 024, 043, 065, 070, 071, 072, 074,
094, 099, 100, 103, 116, 142, 159, 160 and 167.

The former 41/47 score depended partly on broad wording and permissive
dated-path rules. The stricter implementation deliberately leaves implicit
plans, replaced notes and dated paths alone. **The unchanged 80% acceptance
bar is not met.** The unit test records the measured result rather than
pretending the deployment gate passed. No acceptance threshold was changed.

Reproduce the selection reports with `just test-py tests/test_dream_time.py
tests/test_dream_time_review.py -s`. Real-model B1/B2/B4/B6 and B8 judging,
and search replay/B5, remain for the coordinator using the independent
provider hooks documented in `eval/dream/README.md`.

## Validation

- `just test-py`: 3,332 passed, 6 skipped, including fresh migration drills.
- After the final budget, concurrency and cancellation checks:
  `just test-py tests/test_dream_time_review.py tests/test_dream_world.py tests/test_dream_run.py -q`: 106 passed.
- `just test-js`: 225 passed; `just typecheck` and `just lint` passed.
- A reservation refused before any request leaves its note version eligible
  for a later budget; issued or uncertain requests retain the durable claim.

Anthropic sources checked on 4 December 2026:
[Haiku 5.5 model and prices](https://platform.claude.com/docs/en/models/haiku-5-5/overview),
[thinking controls](https://platform.claude.com/docs/en/build-with-claude/thinking),
[structured output](https://platform.claude.com/docs/en/build-with-claude/structured-outputs).
