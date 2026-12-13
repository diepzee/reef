# RUG-144: selection and evidence, 13 December 2026

The deterministic input checks meet the proposed thresholds. They do **not**
show that dreaming makes correct changes or helps people: no outside model was
called. Dreaming remains off. The three-arm comparison follows review and merge.

## Before and after

Both measurements use the frozen time world at **2027-03-15**. Before is
`origin/main` commit `6be8551` on 13 December; after uses this change. An outcome counts only
when the correct source and its ledger outcome quotation reach the request.
That scoring lives in the evaluation script, never in production selection.

| Metric | Before | After | Required |
|---|---:|---:|---:|
| Known stale statements reachable | 43/45 | 43/45 | ≥43 |
| Candidate spans | 210 | 117 | Report |
| Engrams sent | 97 | 62 | Report |
| Healthy engrams sent | 67 | 32 | ≤33 |
| Protected clauses selected | 36/125 | 10/125 | ≤18 |
| Held-out records sent | 7/10 | 0/10 | ≤3 |
| Held-out plans reached | 10/10 | 10/10 | 10 |
| Outcome-bearing defects with right evidence | 0/9 | 9/9 | ≥7 |
| Estimated input tokens/sweep | 127,033 | 132,724 | Report |
| Estimated output tokens/sweep, including thinking | 63,242 | 40,702 | Report |
| Estimated total tokens/sweep | 190,275 | 173,426 | ≤190,275 |
| Estimated Hydrogen cost/sweep | $0.664865 | $0.504351 | Report |
| Estimated first pass under default caps | $0.330850 | $0.317222 | Report |

Token estimates use four UTF-8 bytes/token, 633 thinking tokens/request from
7 December, the ledger's ideal decision shape, no retries, and repository
Hydrogen prices of $1.50/$7.50 per million input/output tokens. More evidence
adds 5,691 input tokens; 35 fewer requests reduce total tokens by 8.9% and
estimated cost by 24.1%. HIGH thinking costs remain unmeasured. Embeddings and
the independent judge are additional. These counts do not measure semantic
precision or prove that the heuristics generalise beyond these examples.

## General rules added

- Recognise record genres in titles, with preparation/agenda exceptions.
- Recognise dated snapshots, running logs and dated decisions; retain decisions with explicit updates as potentially current.
- Skip record sections, completed checklist items, update timestamps and “since” dates.
- Require timing intent when a calendar reference appears only inside a link.
- Retrieve evidence from dated engrams as well as current ones, always within the same space; stored files stay excluded.
- Rank links, backlinks and distinctive subject words using space-wide title frequency; remove completion-verb and two-shared-word requirements.
- Pack adjacent result fields and datelines together; use at most 800 characters/excerpt and 2,400 characters/clause instead of two records, dropping distant lexical matches.

No rule names an evaluation identifier or path. The ten held-out records and
ten plans remain unchanged; additional tests use unrelated examples. Independent
review of generality is required before merge.

The two misses, `time-070` and `time-142`, remain excluded by the existing
month-dated-path rule. Safely admitting monthly plans while rejecting monthly
records needs a separate eligibility decision; this change preserves 43/45
without an item-specific exception. Ledger questions `time-042` (warranty
status wording) and `time-049` (outcome already recorded in the same engram)
remain for Wouter. The ledger, questions, acceptance bars, trigger, once-per-version
rule, prompt and all three disabled switches are unchanged.

`REEF_DREAM_THINKING` now accepts LOW/HIGH, default LOW. The evaluation runner
saves `requests/NNNN.json` before each logical request, then the parsed decision,
refusal code/clause/check, job result and numeric token/attempt usage. Retries
count as attempts; private reasoning, headers, credentials and exception text
are excluded. Production writes no request traces. These artifacts replace
the temporary adapter proposed in the original investigation.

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
At the same assumed thinking usage, C estimates $1.344936/sweep; actual HIGH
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

Run `JUST_DOTENV_LOAD=false just test-py tests/test_dream_time.py
tests/test_dream_time_review.py -s` for the printed selection, cost, evidence
and held-out checks. The isolated test harness avoids the standalone selector's
import-time database version probe. The before measurement used the main
selector with the same scorer and a suppressed probe; neither measurement
called a model or read development data.

`JUST_DOTENV_LOAD=false just test-py tests/**/test_*.py -q` (all Python test
files): **3956 passed, 6 skipped in 423.59s**. `JUST_DOTENV_LOAD=false just
lint`: **All checks passed; 391 files already formatted**.
