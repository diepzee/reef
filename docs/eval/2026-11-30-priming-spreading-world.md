# Priming and spreading on the eval world

30 November 2026 — RUG-25. **Recommendation: keep both switches off.** Neither mechanism gained an answer on its target set at any tested lift. Under the design’s rule to stop after one tuning round, I recommend removing these implementations; that remains Wouter’s decision in RUG-38. No switch was enabled globally and no mechanism was removed.

## Result

For each setting, retrieval counts were identical across its three repetitions. All 21 measured runs, plus the discarded warm-up, completed without fallback warnings. First place stayed at **178/284** for every setting.

| Setting | All turns @5 | Follow-up second turns @5 | Linked cards @5 | Subject-change second turns @5 | Median ms | Run medians, min–max ms |
|---|---:|---:|---:|---:|---:|---:|
| Both off | 244/284 | 16/26 | 3/8 | 15/15 | 74.7 | 71.9–85.3 |
| Priming 0.3 | 244/284 | 16/26 | 3/8 | 15/15 | 77.8 | 70.9–79.7 |
| Priming 0.5 | 244/284 | 16/26 | 3/8 | 15/15 | 87.0 | 73.5–87.7 |
| Priming 1 | 244/284 | 16/26 | 3/8 | 15/15 | 74.5 | 74.4–83.4 |
| Spreading 0.3 | 244/284 | 16/26 | 3/8 | 15/15 | 82.7 | 77.3–85.1 |
| Spreading 0.5 | 245/284 | 16/26 | 3/8 | 15/15 | 75.2 | 73.7–82.9 |
| Spreading 1 | 243/284 | 16/26 | 3/8 | 15/15 | 80.1 | 72.6–90.1 |

The gate requires at least two additional answers at five on the mechanism’s own set, with no losses on other sets. Priming gained **0/26** follow-up answers. Spreading gained **0/8** linked cards. Spreading at 0.5 gained one cross-language answer; at 1.0 it also lost two paraphrase answers. Subject changes lost none.

One linked question is **12.5 percentage points**. Eight questions provide limited evidence; this result supports keeping this implementation off, not a claim that link-based retrieval can never help.

## Every family

First-place counts below are the same for all settings. All three priming lifts also have the same first-five counts as baseline.

| Family | Turns | @1, all settings | @5 baseline and priming | @5 spreading 0.3 | @5 spreading 0.5 | @5 spreading 1.0 |
|---|---:|---:|---:|---:|---:|---:|
| change_of_subject | 30 | 22 | 27 | 27 | 27 | 27 |
| cross_language | 26 | 3 | 10 | 10 | 11 | 11 |
| file | 20 | 10 | 19 | 19 | 19 | 19 |
| follow_up | 52 | 24 | 41 | 41 | 41 | 41 |
| identifier | 19 | 17 | 19 | 19 | 19 | 19 |
| linked | 8 | 2 | 3 | 3 | 3 | 3 |
| plain | 59 | 52 | 57 | 57 | 57 | 57 |
| paraphrase | 22 | 13 | 20 | 20 | 20 | 18 |
| replaced | 14 | 11 | 14 | 14 | 14 | 14 |
| two_engrams | 12 | 10 | 12 | 12 | 12 | 12 |
| updated | 22 | 14 | 22 | 22 | 22 | 22 |

For the second turns alone, follow-ups score **5/26 at one and 16/26 at five**; subject changes score **12/15 at one and 15/15 at five**, for every setting. File questions return the expected file and its answer in the passage in **19/20** cases for every setting.

## Method and scope

A separate, untimed diagnostic at lift 1.0 confirmed that the stages ran.
It wrapped the existing stage to count its input and output, returning the
original result unchanged. Priming received history on all 26 follow-up
second turns and changed candidate order on 23; spreading changed order on
all eight linked questions. Both produced recall-path notes. Neither run
emitted a warning.

Of the ten missed follow-up answers, one was outside the candidate pool and
seven started below place ten. Of the five missed linked cards, three
started below place ten. This points to the limit of bounded reordering:
most of these misses start too low for the tested lift to put them in the
first five. It does not show that session context or links are useless.

- Production application commit: `58326ba702beca9573ec47baaebfa24ea82e8e2c` (release 2.8.0). The new measurement code ran in one-off processes from the review branch, without another deployment.
- Frozen export digest: `f317efcf5eae69ee5c307489e0375371cee507a6c32fda5d554183f1ca8bf30e`.
- With Wouter’s explicit approval, the sole isolated test account’s 38 engrams and three files were replaced by 250 invented engrams and 18 files. File objects were uploaded and verified. All vectors were ready, with no pending or failed jobs, before searching.
- The 243 entries contain 284 turns and 41 two-turn sessions. Linked questions expect only the card containing the answer. Earlier results are passed within each session; history ends at its boundary.
- File reading and embeddings were on. The reranker did not run: its threshold is 1,000 engrams. Priming and spreading were set for the measuring process only, one mechanism at a time, at 0.3, 0.5 and 1.0.
- One baseline warm-up was discarded. Each of three rounds began with baseline; the middle round reversed the order of the six variants. Raw numeric output, including the marked warm-up, is beside this report.
- After the matrix and diagnostics, the world was still fully indexed with zero pending or failed jobs. The search-log count stayed at 73. Both production switches were still off.

## Limits and deviations

- The world replaces the earlier small public fixture for this measurement. Private sets and the owner’s notes were excluded as instructed. The older 40-engram/20-file private regression sets and benchmark slice were not measured here. This does not satisfy the design’s full release gate.
- A hit means at least one expected item appears. The `two_engrams` score does not prove that both required engrams were returned.
- The table reports the median of three per-run medians, with their range. Timing varied across rounds. Session-history lookup from production logs and MCP transport are outside the timer. No claim is made that the combined 20 ms end-to-end budget passed.
- The combined setting was not run because neither independent mechanism passed its own quality gate. There is no evidence here for enabling a combination.
- The test account now holds this world. The ordinary conversation-test reset still restores its older fixture and would replace the world.

## Implementation checks

The loader and measurement changes passed 22 focused tests and lint. Tests cover refusal of real or shared accounts, reviewed counts, rollback, file uploads and indexing, first-place and turn scoring, settings restoration and refusal of warned runs. The code-only PR head passed backend, frontend, image and release checks. [PR #210](https://github.com/diepzee/reef/pull/210) remains subject to Wouter’s merge decision.
