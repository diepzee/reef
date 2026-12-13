# RUG-144: review rework, 13 December 2026

The first revision was rejected for fitting selection to the evaluation examples.
Its improved counts do not establish performance on unseen engrams. This rework
removes those rules and accepts the worse counts. Numeric input thresholds are
withdrawn; the original acceptance bars for model changes remain untouched.
No outside model has run. The blind set was neither sought nor read.

## Three measurements

All use the frozen world at **2027-03-15**. Main is `6be8551`; the first revision
is `b3007f0`; “now” is this review rework. Exact-count assertions describe these
observations, not quality targets. The existing held-out fixture is unchanged
but is no longer unseen to this author.

| Metric | Main | First revision (rejected) | Now |
|---|---:|---:|---:|
| Known stale statements reachable | 43/45 | 43/45 | 43/45 |
| Candidate spans | 210 | 117 | 210 |
| Engrams sent | 97 | 62 | 97 |
| Healthy engrams sent | 67 | 32 | 67 |
| Protected clauses selected | 36/125 | 10/125 | 36/125 |
| Existing held-out records sent | 7/10 | 0/10 | 7/10 |
| Existing held-out plans reached | 10/10 | 10/10 | 10/10 |
| Ledger-quotation coverage in supplied evidence | 0/9 | 9/9 | 5/9 |
| Estimated input tokens/sweep | 127,033 | 132,724 | 160,775 |
| Estimated output tokens/sweep, including thinking | 63,242 | 40,702 | 63,242 |
| Estimated total tokens/sweep | 190,275 | 173,426 | 224,017 |
| Estimated Hydrogen cost/sweep | $0.664865 | $0.504351 | $0.715478 |
| Estimated first pass under default caps | $0.330850 | $0.317222 | $0.359224 |

The evidence count is an **author-written diagnostic**, not independent evidence
quality assessment. It requires the expected source and a ledger quotation in
an excerpt associated with the selected clause, now measured **after** request
budgeting. It does not judge whether the record proves the event happened. An
outcome already in the target remains visible to the model but is not counted
as an additional evidence excerpt; `time-049` is such a case. The five matches
are time-048, -096, -098, -143 and -144. Independent assessment remains needed.

Estimates assume four UTF-8 bytes/token, 633 thinking tokens/request, the ledger's
ideal decision shape, no retries, and $1.50/$7.50 per million input/output tokens.
Selection has no measured gain over main; the extra evidence increases estimated
input tokens and cost. HIGH thinking, embedding costs and judge costs remain
unmeasured. No rule was tuned to improve these counts.

## Rules that remain, and why

- Select elapsed Dutch/English calendar references: a past date makes review possible, not a rewrite correct.
- Preserve the existing writing-date/plan-wording check: a date before writing may already be history; both languages use the same check.
- Preserve existing replaced/file/day-or-month-path exclusions: these are existing eligibility boundaries, including their known missed plans.
- Preserve existing recap, labelled-span and Markdown prose boundaries: record sections, completed labels, tables/code/front matter are already excluded by structure or explicit status.
- Skip checked Markdown tasks: the checked box explicitly marks completion, independently of language; this is the only new selection exclusion.
- Allow dated evidence from the same space, excluding stored files: eligibility to supply a record differs from eligibility to rewrite it.
- Keep the post-event date filter, falling back to writing date: it reduces older matches but can miss cancellations recorded before an event.
- Rank explicit links first, then smoothed inverse title frequency over shared content words: graph relations and distinctive words are generic retrieval signals; no completion verbs or minimum overlap count decide relevance.
- Ignore calendar and grammatical words during retrieval, retaining short capitalised names: common syntax should not outweigh the subject, in either language.
- Pack neighbouring blocks under one heading and include that heading: preserve document context within a fixed excerpt budget.
- Bound added evidence to 800 characters/clause and 2,400/request: explicit context budgets of roughly 200/600 tokens, not fitted relevance thresholds; actual tokens can differ.
- Allocate the request budget round-robin and deduplicate excerpts: no first clause may monopolise all context; shared evidence is charged once.
- Never add the target as evidence: its full text is already supplied once, so later target paragraphs are not copied again.

The inherited plan vocabulary is still a heuristic, not a tense parser. No new
English-only or Dutch-only vocabulary rule was introduced. Titles only provide
calendar-year context and retrieval terms; a title alone never excludes an engram.
The 800/2,400 limits bound **added evidence**, not the complete engram or schema.

## Rules removed

- The entire record-title vocabulary and its preparation/agenda exceptions.
- Whole-engram snapshot, running-log and decision phrase classification.
- The decision exemption for `Update YYYY-MM-DD`, and timestamp blanking.
- Record-heading vocabulary added in the first revision, beyond existing recap handling.
- The link-plan vocabulary and the link-only timing-intent gate.
- The additional “since/sinds” date exemption.
- The evidence score bonus of +5, relative cutoff of 0.35 and 200-character neighbouring-dateline rule.
- Duplicate target evidence and the unbounded sum of per-clause evidence budgets.

Removing the prefix scan also removes the `body[:300]` partial-link bug; there
is no sliced prefix classification left. The original “As of 2 January 2026”
selection test and original link-insertion example are restored. Tests assert
exact observed counts and the unchanged held-out selection vector. A checked
task now has its own structural test rather than a blanket title-based exclusion.

Thinking settings and eval traces are unchanged from the first revision. The
ledger, questions, bars, prompt, trigger, once-per-version rule and disabled
switches are unchanged. The two month-dated misses and the time-042/time-049
scoring disputes remain open. The original research report stays uncommitted.
Linear was not read or changed during this rework.

## Comparison commands — after merge, not run here

Use three identical, dated copies in **reef_dream_a**, **reef_dream_b** and
**reef_dream_c**, with separate owners. The coordinator reports that these
databases exist and Codex is signed in; still verify migrations, ordinary app
roles, original creation dates and initial embeddings. A person must supply a
paid `REEF_DREAM_GEMINI_API_KEY` in the environment, model access and quota,
`REEF_EMBEDDING_URL` with the matching embedding model, and a working Codex
sign-in for `dream_openai`/`gpt-6.2-sol`. Stop background workers. Never use
`localhost/reef`. Keep artifacts local because they contain memory text.

Build once, then migrate each dedicated database with
`.venv/bin/python scripts/migrate.py` and load that same export using
`world_load.load_export(..., dated=True)`. Set `DREAM_COPY` to the generated
export, `DREAM_DB_A/B/C` to dedicated database DSNs, and `DREAM_OWNER_A/B/C`
to their loaded owner UUIDs. Do not copy credentials into the artifacts.

```sh
.venv/bin/python scripts/eval/dream_world.py build time --out /tmp/reef-dream-rug144
export DREAM_COPY=/tmp/reef-dream-rug144/export.json
export REEF_DREAM_ENABLED=1 REEF_DREAM_TIME=1 REEF_DREAM_OUTSIDE_MODEL=1
export REEF_DREAM_EVAL_TODAY=2027-03-15
export REEF_DREAM_SMALL_CAP=100 REEF_DREAM_MAX_ACTIONS=200 REEF_DREAM_MAX_REQUESTS=100
export REEF_DREAM_MAX_OUTPUT_TOKENS=16384 REEF_DREAM_TIMEOUT_SECONDS=120
export REEF_DREAM_RETRIES=2 REEF_DREAM_COST_CAP_USD=2.50 REEF_DREAM_DAILY_COST_CAP_USD=5

DATABASE_URL="$DREAM_DB_A" REEF_DREAM_MODEL=gemini-4-hydrogen REEF_DREAM_THINKING=LOW \
  REEF_DREAM_INPUT_USD_PER_MILLION=1.50 REEF_DREAM_OUTPUT_USD_PER_MILLION=7.50 \
  .venv/bin/python scripts/eval/dream_run.py --copy "$DREAM_COPY" \
  --person-id "$DREAM_OWNER_A" --out eval/dream/results/rug144-a \
  --allow-outside-model --answerer dream_openai --judge dream_openai

DATABASE_URL="$DREAM_DB_B" REEF_DREAM_MODEL=gemini-4-hydrogen REEF_DREAM_THINKING=HIGH \
  REEF_DREAM_INPUT_USD_PER_MILLION=1.50 REEF_DREAM_OUTPUT_USD_PER_MILLION=7.50 \
  .venv/bin/python scripts/eval/dream_run.py --copy "$DREAM_COPY" \
  --person-id "$DREAM_OWNER_B" --out eval/dream/results/rug144-b \
  --allow-outside-model --answerer dream_openai --judge dream_openai

DATABASE_URL="$DREAM_DB_C" REEF_DREAM_MODEL=gemini-4-carbon REEF_DREAM_THINKING=HIGH \
  REEF_DREAM_INPUT_USD_PER_MILLION=4 REEF_DREAM_OUTPUT_USD_PER_MILLION=20 \
  .venv/bin/python scripts/eval/dream_run.py --copy "$DREAM_COPY" \
  --person-id "$DREAM_OWNER_C" --out eval/dream/results/rug144-c \
  --allow-outside-model --answerer dream_openai --judge dream_openai
```

The candidate for C is **Gemini 4 Carbon**, Google's stronger reasoning model:
verify the [model ID](https://aistudio.google.com/docs/models/gemini-4-carbon),
[HIGH support](https://aistudio.google.com/docs/thinking) and
[standard prices](https://aistudio.google.com/docs/pricing#gemini-4-carbon)
again immediately before running. The prices above were checked on 13 December.
At the same assumed thinking usage, C estimates $1.907940/sweep; actual HIGH
usage may differ substantially.

Run once per fresh owner, wholly within one UTC day: $5/person/day bounds the
three Gemini arms at $15 under configured prices. Do not retry on a new day
or after a cap without a new budget decision. Capped runs are incomplete,
not quality failures. Confirm separately whether the $15 allowance must also
cover judge and embedding charges, which these caps do not bound. Each command
runs ten stability rounds plus undo; unchanged versions should not be sent again.

Save all output directories, source commit, settings, frozen export digest and
the deterministic JSON report. Use traces, snapshots, `runs.json`, verdicts and
reports to classify each miss as not selected, missing evidence, wrong model
choice, check refusal or disputed scoring. Classify wrong changes as harmful,
correct but unnecessary or incomplete. Keep B1≥80%, B2≥95%, B3=0 and all 1,279
facts; report B6, cost, attempts and thinking tokens. Compare A→B for thinking
and B→C for model strength. A ten-point gain is the proposed meaningful change.
Even passing all bars does not prove a benefit over the 18/18 baseline answerer.

## Local verification

| Command | Last summary |
|---|---|
| `JUST_DOTENV_LOAD=false just test-py tests/**/test_*.py -q` | 3965 passed, 6 skipped in 432.44s |
| `JUST_DOTENV_LOAD=false just test-py tests/test_dream_time.py tests/test_dream_time_review.py tests/test_dream_inputs.py -s` | 174 passed in 32.11s |
| `JUST_DOTENV_LOAD=false just lint` | All checks passed; 391 files already formatted |

The full suite preceded the final ordered-task and literal-checkbox edge cases;
the affected whole files were rerun afterwards. The final printed deterministic
report matches the first rework measurement exactly. No model calls were made.
