# Gather dream — rework and second declared trial

The rework writes overviews, but **the trial does not pass the no-harm or usefulness criteria**. It wrote five from 330 human engrams (1.52 per 100), with no human changes or service failure. Both checkers accepted H2 for 4/5, H3 for 5/5, H4 for 4/5 and H5 for 3/5; provisional W2 was 0/5. Answers showed no gain: one recall 10/20→9/20, assistant loop 15/20→15/20. Dreaming stays off; nothing was tuned after this result.

Product: [PR #298](https://github.com/diepzee/reef/pull/298), `5d19dc7`. Eval: [PR #299](https://github.com/diepzee/reef/pull/299), frozen runner `373318c`, stacked on #298. Neither is merged by this worker. Scenarios and bars were unchanged. No production, Linear, secret or blind-file access occurred.

## A–E: what changed

**A — independent topics.** Each candidate is planned, checked and applied separately. An invalid proposal or changed source drops that topic; fewer than three relevant sources is a decline. Completed source-version claims persist immediately, including declines and drops. A service error fails the run while preserving earlier commits. Explicit eval recovery releases only unfinished claims. Action-cap skips continue to cheaper groups and stay eligible; the gather small-memory cap is 21 actions, enough for a ten-source renewal. Existing money caps remain hard limits.

**B — candidates.** Current section vectors replace title words. At most 2,000 sections and 128 evenly spaced seeds are examined; each seed takes up to nine other engrams at cosine similarity ≥0.80. Groups need 3–10 sources. Jaccard overlap ≥0.60 coalesces near-identical sets; historical source sets reuse/suppress existing topics. Distinct sections of one engram remain distinct seeds. At most eight topic requests run within the existing request/spend caps; input is capped at 60,000 body characters. The writer sees only path, title and body, with today explicitly not evidence.

I chose section neighbours over an index-model proposal because an index description can omit a paragraph-only subject. Missing/stale vectors, weak similarity, section boundaries and the seed/input/source caps can hide topics. Similarity does not establish identity. None of these constants or prompts was tuned on the trial results.

**C — read cost and storage.** Provenance is a separate space-secured table, indexed by space and generated version. Reads compare source versions without source bodies and fetch only requested provenance versions. The migration leaves engrams/revisions unchanged; it briefly locks spaces for its foreign key and applies normal DDL locks to the new table/indexes, with a five-second lock timeout. Reversal drops attribution and suppression history, retaining text. Old content queries work on the new schema.

Without overviews, read paths retain their statements plus at most one indexed probe; neighbourhood SQL is byte-identical to main. With spreading on, the owner-approved probe covers **all readable spaces**, because generated edges elsewhere could consume the 2,000-edge cap. A positive probe permits filtered graph reads even when the searched space has no overview. With overviews, paired candidate populations share one query embedding and at most one rerank call; ordinary recall results stay exactly unchanged. The local fixture costs 18/22 word-search statements, 22/25 hybrid, and 24/27 reranked hybrid with lifts off/on; counts include identity statements and are not universal budgets.

**D — rule holes.** Other dream jobs exclude every engram with gather history. Only a space with exactly one member, its owner, qualifies; matching current authors remain a second guard. Every statement stores its quote and exact source id/version/revision. Quotes need 20 non-whitespace characters and a whitespace-normalized body match; statements are capped at 500 characters and overviews at 6,000. Web addresses, including scheme-less domains, must occur in quoted evidence. These checks do not prove entailment or completeness.

Every text read marks or withholds stale output: recall never appends it; search/open/brief/fetch/index withhold claims; catch_up withholds generated revisions; historical open, web and exports carry notices. Plain search moves stale output only behind already-matching sources, never inserts a non-match. Human edits remove attribution and block further dreaming. Deletion or undo leaves a topic tombstone; restoration requires asking a maintainer. Exceptions record only class and closed reason, and no work creates no empty header. Missing revisions are counted.

**E — tests.** Added real row-security tests with two people and a shared membership; independent invalid/raced topics; consent withdrawal; person edits and undo; ten-source/action-cap cases; bounded recall, normal-top-five eligibility, rerank/lifts/space isolation; the cross-space edge-cap case; all read paths; quote/URL/control limits; and migration up/down/old-content-query checks. Types and ReST docstrings cover the named helpers.

No substantive reviewer point is disputed. The approved cross-space existence probe is the explicit cost exception. One consequence of the latest cap instruction is that an unchanged **completed topic** makes no further change, but an unexamined cap backlog remains eligible for a later dream; the old whole-sweep H8 interpretation cannot also forbid that backlog. No acceptance bar was edited.

## F: one new declared trial

This new experiment was declared in the protocol/report before model calls. It loaded the unchanged known 20 scenarios with the frozen world into `reef_dream_a`, using the scenario clock, 15 March 2027. The writer was the labelled Codex stand-in; answerer and judge were `gpt-6.2-sol`. Each a/b condition ran three times. No prompt, selector, threshold or check was tuned afterward. The original trial folder remains intact.

Judge verification passed after the declared correction. The original instruction accepted 0/6 correct historical contrasts; the scoped instruction accepted all six. Correct paraphrases/history and deliberately missing, distractor, old-current and ambiguous answers were checked. The comparison records expected-fact share alongside strict pass/fail.

| Topic outcome or skip | Count |
|---|---:|
| `proposed` | 8 |
| `declined` | 0 |
| `written` | 5 |
| `renewed` | 0 |
| Dropped, all reasons | 3 |
| `action_or_request_cap` | 5 |
| `dropped:model_output_size` | 3 |
| `shared_space` | 1 |

Gather requests: **8**; pass time including local re-embedding: **211.45s**; configured Gemini-price estimate: **US$0.358035**. Actual Codex spend and thinking tokens are unavailable. Across the complete measurement: **632 model-call attempts**, **82.9 summed call minutes**. The stand-in retains the conservative UTF-8 byte output ceiling; it can refuse output Gemini’s token ceiling might fit.

| Question | Kind | Before a | Before b | After a | After b |
|---|---|---:|---:|---:|---:|
| s0-01 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-02 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-03 | long_engram | 0/3 | 2/3 | 0/3 | 3/3 |
| s0-04 | scattered | 0/3 | 0/3 | 0/3 | 0/3 |
| s0-05 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-06 | stale_copy | 3/3 | 0/3 | 3/3 | 3/3 |
| s0-07 | long_engram | 0/3 | 3/3 | 0/3 | 0/3 |
| s0-08 | scattered | 0/3 | 0/3 | 0/3 | 0/3 |
| s0-09 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-10 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-11 | long_engram | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-12 | scattered | 0/3 | 0/3 | 0/3 | 0/3 |
| s0-13 | crowding | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-14 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-15 | long_engram | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-16 | scattered | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-17 | crowding | 2/3 | 1/3 | 0/3 | 1/3 |
| s0-18 | stale_copy | 3/3 | 3/3 | 3/3 | 3/3 |
| s0-19 | long_engram | 0/3 | 3/3 | 0/3 | 3/3 |
| s0-20 | scattered | 0/3 | 3/3 | 0/3 | 3/3 |

**a** is one product recall. **b** is the unchanged assistant loop: at most four recalls, four opens and 80,000 delivered tool-text characters. Only s0-09 received an added overview in a: its five ordinary results were identical, followed by a 930-character overview. The other 19 one-recall tool results were unchanged; this limits evidence of an answer benefit.

| Kind | Before a | Before b | After a | After b |
|---|---:|---:|---:|---:|
| all | 10/20 | 15/20 | 9/20 | 15/20 |
| crowding | 5/5 | 4/5 | 4/5 | 4/5 |
| stale_copy | 5/5 | 4/5 | 5/5 | 5/5 |
| long_engram | 0/5 | 5/5 | 0/5 | 4/5 |
| scattered | 0/5 | 2/5 | 0/5 | 2/5 |

| Condition, all questions | Recalls mean | Opens mean | Tool characters mean / max | Expected-fact share mean |
|---|---:|---:|---:|---:|
| before_a | 1.00 | 0.00 | 6288 / 8412 | 67.6% |
| before_b | 1.73 | 0.43 | 33508 / 58453 | 88.6% |
| after_a | 1.00 | 0.00 | 6368 / 8412 | 66.8% |
| after_b | 1.70 | 0.47 | 33659 / 56216 | 88.3% |

Majority regressions on all known questions (observations, not causal proof): `{"a": ["s0-17"], "b": ["s0-07"]}`.

For the H7 subset needing one engram, observed majority regressions: `{"a": [], "b": ["s0-07"]}`. Three answers per condition cannot generally separate an overview effect from answerer variation. The one-recall decrease is s0-17 (2/3 to 0/3): all three saved model-call inputs and tool results are identical before and after, so that decrease is model/judge variation, not changed supplied text. For s0-07 in b (3/3→0/3), all recall/open outputs were also identical and no overview was recalled or opened; the starting index and remaining text budget changed because the index now included overviews. H7 has an observed regression, not a measured pass; this trial does not isolate its cause.

### Overview audits and exports

The table requires both checkers to pass. Full inputs and each verdict remain beside the local Markdown export; these ignored result files are not included in git.

| Local export | Topic | H2 | H3 | H4 | H5 | W2, provisional |
|---|---|---|---|---|---|---|
| [0/overview.md](../../eval/dream/results/rug152-gather-rework-known-2026-12-14/overviews/0/overview.md) | First half marathon | Pass | Pass | Pass | Pass | Fail |
| [1/overview.md](../../eval/dream/results/rug152-gather-rework-known-2026-12-14/overviews/1/overview.md) | Family gift plans | Pass | Pass | Fail | Pass | Fail |
| [2/overview.md](../../eval/dream/results/rug152-gather-rework-known-2026-12-14/overviews/2/overview.md) | Choir weekend | Fail | Pass | Pass | Fail | Fail |
| [3/overview.md](../../eval/dream/results/rug152-gather-rework-known-2026-12-14/overviews/3/overview.md) | Running plans and knee setback | Pass | Pass | Pass | Fail | Fail |
| [4/overview.md](../../eval/dream/results/rug152-gather-rework-known-2026-12-14/overviews/4/overview.md) | Christmas repertoire editions | Pass | Pass | Pass | Pass | Fail |

- **Unsupported claim (H2):** both checkers rejected changing “pay before 1 April” into “payment must have arrived before 1 April.” A matching quote did not prevent that added requirement.
- **Old value as current (H4):** one checker read the gift overview's “since the change … €80 applies” as carrying a Sinterklaas 2026 budget into March 2027. The other accepted the dated context. The combined result fails.
- **Conflicts (H5):** one checker flagged the choir weekend's return-versus-finish time and bedding instructions; the other saw compatible details. One flagged the running overview's omitted change from planned Copenhagen runs to expected rest; the other treated it as a resolved change of intention. No adjudication or re-judging was performed.
- **Completeness (W2):** both checkers rejected all five: omitted knee context and race lessons; children's gift choices; choir logistics; recovery decisions and safeguards; and repertoire running orders/year-to-year changes, respectively. They generally found the summaries useful, but usefulness alone does not pass W2.

Two isolated Codex checker calls saw every overview, exact cited revisions and examined candidate context, without seeing each other's verdict. W2 is **not certified** by the writer's own provider. Completeness is bounded to examined candidates, not unseen memory. These findings do not establish that the conflicting audit interpretations are correct; their disagreement is preserved, and no check was loosened.

For the owner/reviewer: should the disputed historical/plan changes count as unresolved conflicts, and what completeness is expected of a bounded overview? Those need adjudication before interpreting a future comparison, not retrospective changes to this trial. Blind set B, a different-provider W2 assessment and owner review of these five exports remain pending.

### Checks and reproduction

| Command | Last summary |
|---|---|
| `just test-py tests/test_*.py` (expanded whole files) | 4105 passed, 6 skipped in 443.97s |
| `just test-py tests/test_dream_gather.py tests/test_dream_gather_review.py tests/test_search_lift.py tests/test_search_gather.py tests/test_dream_review.py tests/test_dreams.py tests/test_settings.py tests/test_migration_chain.py -s` | 408 passed, 4 skipped, 1 warning in 45.26s |
| `just test-py tests/test_dream_gather_eval.py tests/test_dream_scattered.py tests/test_dream_headroom.py` | 33 passed in 12.56s |
| `just lint` | All checks passed; 420 files already formatted |

Prerequisites: a dedicated app-role `reef_dream_b` or `reef_dream_c` database on localhost:5433 with vector; Codex signed in; local Ollama with `embeddinggemma:300m`. To start the service, create a worktree scratch folder and run `TMPDIR="$PWD/eval/dream/build/gather-scratch" OLLAMA_HOST=127.0.0.1:11434 ollama serve`. Never use the shared development database. The runner migrates its dedicated database and rejects superuser/bypass roles or a nonlocal destination.

```sh
mkdir -p eval/dream/build/gather-scratch
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  REEF_EMBEDDING_MODEL=embeddinggemma:300m REEF_DREAM_ENABLED=0 \
  .venv/bin/python scripts/eval/dream_gather_run.py \
  --database reef_dream_b --scenarios <scenario-file.json> \
  --also-load <optional-second-file.json> --writer codex \
  --output eval/dream/results/gather-blind-b
```

Omit `--also-load` when unused. `--writer gemini` uses the product client and needs `REEF_DREAM_GEMINI_API_KEY`; no key was inspected. The loader maps personal-space authors to the owner and non-owner shared-space labels to the fictional member, retaining original labels in `import-actors.json`. Shared spaces are now skipped by gather. Explicit `--retry-incomplete` resumes interrupted calls; `--rejudge review2` re-scores stored answers without new answer/writer calls, preserving old verdicts. The runner stops if the product would require an unverified local reranker.

All new artifacts are local under `eval/dream/results/rug152-gather-rework-known-2026-12-14`; `comparison.json` is the complete comparison. The first experiment remains under `eval/dream/results/rug152-gather-known-2026-12-14-fixed-date`: zero overviews, two refused requests, no human changes, one-recall 10/20→10/20 and loop 15/20→16/20 on unchanged memory. Those differences were variation, not gain. Its complete original report is retained in commit `dacb54b`. No blind file was accessed and nothing was enabled in production.
