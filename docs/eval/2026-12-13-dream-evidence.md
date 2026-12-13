# RUG-144: separate evidence proposal

This branch depends on cleaned [PR #289](https://github.com/diepzee/reef/pull/289)
(`5ca2ab8`). Selection, thinking settings, prompt and traces are unchanged from
that base. This evidence proposal is **not accepted on deterministic coverage**:
compare today's evidence against this evidence with the same model in an extra
model-comparison arm. No model calls were made; the selection blind set is not
used for this PR. Dreaming remains off, and Linear is untouched.

## The six review points

| Point | Change and test |
|---|---|
| 1. Own-engram outcomes | Later target blocks again get citeable evidence IDs and retain `own=True` for validation. Original creation time does not date a later undated edit. English and Dutch tests send “he came” / “hij kwam” through retrieval, request construction and validation, producing `happened_here`. Earlier blocks and future wording are excluded. Own excerpts deliberately repeat a bounded part of the target so no new position-reference protocol is needed. |
| 2. Relevance | Restore `_FUTURE` rejection. Unlinked external blocks need two distinct content terms shared with the clause itself: one generic word or a matching title is insufficient. Main's unrelated-record negative test stays unchanged, with additional title-only and future-plan cases. Own later blocks use identity and position as context because an edit may refer back by pronoun; bare links supply no outcome. |
| 3. Links | Use `indexfields.reference_targets` for links and backlinks. A linked external block still needs a shared clause term. Tests reject a hub's unrelated blocks and future plans, ignore links inside code, and accept display labels. |
| 4. Weights | Remove title-frequency weighting entirely. Rank by the number of distinct clause terms in the block; own context and links only break ties. A test puts a specific unlinked result ahead of a weak linked match. |
| 5. Space boundary | Remove the optional-field filter. The caller must pass `DreamReader.read` results: its query enforces `Engram.space_id ==` the reader's bound space. A database-backed test places a matching record in another owned space and confirms it cannot enter the request. |
| 6. Budgets | Keep 400 characters per excerpt. Bound the complete compact UTF-8 evidence JSON array to 800 bytes per clause and 2,400 per request, including IDs, paths, keys, punctuation, escaping and brackets. Allocate round-robin and deduplicate shared records. Tests include long paths, multibyte text, shared records and oversized metadata. |

A link plus one clause term is two retrieval signals; without the link, two
terms are required. These signals establish eligibility, **not an outcome**.
The model must still judge whether a record describes the same event, and the
validator checks the cited quotation. Own blocks receive no lexical minimum
because an edit may say only “he came”; that does not make every own block true
or relevant. Future-word filtering is a heuristic and can reject mixed past/future
paragraphs. The retained chronology check can miss early cancellations. These
limits must be assessed from model decisions and refusals, not hidden by counts.

The byte caps bound added evidence, not the full target, schema or response.
Own evidence is charged normally. A record whose metadata alone exceeds a cap
is omitted. No title decides selection or admits an external block by itself.
Stored files remain excluded; dated paths may now supply evidence.

## Offline cost, not quality

| Metric | Cleaned #289 | Evidence proposal |
|---|---:|---:|
| Engrams / candidate spans | 97 / 210 | 97 / 210 |
| Defects reachable / protected clauses | 43/45 / 36 | 43/45 / 36 |
| Healthy engrams | 67 | 67 |
| Estimated input tokens | 127,033 | 155,136 |
| Estimated output tokens, including thinking | 63,242 | 63,242 |
| Estimated total tokens/sweep | 190,275 | 218,378 |
| Estimated Hydrogen cost/sweep | $0.664865 | $0.707020 |
| Estimated first pass under default caps | $0.330850 | $0.355434 |

The existing estimator uses four UTF-8 bytes/token, 633 thinking tokens/request,
the ledger's ideal decision shape and repository rates of $1.50/$7.50 per million
input/output tokens. The added evidence increases estimated input by 28,103 tokens.
No author-written outcome-coverage scorer is included or used as evidence of gain.
Actual billing, semantic repair and answer benefit remain unmeasured.

## Extra comparison arm, after review and merge

Use the accepted-code commit and this evidence commit in separate local checkouts,
on identical fresh dated copies, with **Gemini 4 Hydrogen / LOW** in both. Keep
prompt, date, other settings, independent judge and questions identical. The old
Hydrogen/LOW arm can be the control; add this evidence arm alongside the planned
thinking/model comparisons. There is no new production switch for evidence.

Save the existing request traces, decisions, refusals, exports and usage; compare
B1/B2/B3 and retained facts under the existing bars, with per-item causes. Inspect
wrong outcomes, omissions caused by relevance/budgets, and own-engram citations.
An estimate or passing fake-model test cannot establish better repairs.

The paid local key, dedicated database copies, embedding service and Codex judge
sign-in remain prerequisites. The extra arm needs a dedicated fresh copy and a
budget allocation within the already agreed total; do not silently add spend to
the earlier three-arm commands. Do not run any arm as part of this implementation.

## Validation

| Check | Last summary |
|---|---|
| Cleaned #289: `JUST_DOTENV_LOAD=false just test-py tests/test_dream_time.py tests/test_dream_time_review.py tests/test_dream_inputs.py tests/test_dream_gemini.py tests/test_dream_run.py tests/test_settings.py -s` | 478 passed, 4 skipped in 43.26s |
| Evidence branch: `JUST_DOTENV_LOAD=false just test-py tests/**/test_*.py -q` | 3996 passed, 6 skipped in 455.03s |
| Evidence branch: `JUST_DOTENV_LOAD=false just lint` | All checks passed; 395 files already formatted |

Cleaned #289 also passed lint (394 files formatted) and all CI checks.
AST comparison confirms selection functions are unchanged from cleaned #289;
model configuration, prompt and traces are unchanged too.
