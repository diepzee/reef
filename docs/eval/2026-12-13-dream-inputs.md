# RUG-144: accepted checklist selection and eval controls

PR #289 now contains only checked-task selection, LOW/HIGH thinking configuration
(default LOW), evaluation-only traces and their tests/documentation. Evidence
retrieval and request construction are restored verbatim from main; the proposed
evidence change belongs in a separate dependent PR and a separate comparison arm.
Dreaming stays off. No model calls were made.

## Pinned observations for cleaned #289

The frozen evaluation date is **2027-03-15**. Main's evidence implementation is
unchanged between the original baseline `6be8551` and current main `aa2efec`.
The checked-task rule does not change this world's selection counts. These are
observations, not quality targets.

| Metric | Cleaned #289 |
|---|---:|
| Known stale statements reachable | 43/45 |
| Candidate spans | 210 |
| Engrams sent | 97 |
| Healthy engrams sent | 67 |
| Protected clauses selected | 36/125 |
| Existing held-out records selected | 7/10 |
| Existing held-out plans reached | 10/10 |
| Estimated input tokens/sweep | 127,033 |
| Estimated output tokens/sweep, including thinking | 63,242 |
| Estimated total tokens/sweep | 190,275 |
| Estimated Hydrogen cost/sweep | $0.664865 |
| Estimated first pass under default caps | $0.330850 |

Estimates assume four UTF-8 bytes/token, 633 thinking tokens/request, the ledger's
ideal decision shape and repository rates of $1.50/$7.50 per million input/output
tokens. Actual model, judge and embedding costs remain unmeasured.

The coordinator's blind scoring of `6876c06` reported 33/40 stale engrams reached,
the same as main, and nine healthy engrams selected against main's ten. Selection
in cleaned #289 is the same. The blind set was neither sought nor read here.
The coordinator accepted selection; no claim about evidence follows from that set.

## What stays

- Checked unordered and ordered Markdown tasks are excluded: the box explicitly marks completion, in either language.
- All other eligibility checks stay as on main; titles do not classify entire engrams.
- `REEF_DREAM_THINKING` accepts LOW/HIGH with unchanged LOW default.
- Eval runs save exact requests, parsed decisions, refusal/check details and numeric usage in `requests/`; retries and thinking tokens are counted, but credentials, exception text and private reasoning are excluded.
- Production request tracing, all three switches, trigger, once-per-version rule, prompt, ledger, questions and acceptance bars are unchanged.

Evidence is main's existing policy: at most two 400-character excerpts per clause,
completion wording without future wording, explicit date on/after the event,
and two shared content words. Files and dated paths are excluded. Later blocks
of the target can supply own-engram evidence. Shared excerpts are sent once.
The unrelated-record and dated-path evidence tests are restored to main.

The two month-dated misses and time-042/time-049 scoring disputes remain open.
The original research report remains uncommitted. Linear is untouched in this task.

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
At the same assumed thinking usage, C estimates $1.772972/sweep; actual HIGH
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

`JUST_DOTENV_LOAD=false just test-py tests/test_dream_time.py tests/test_dream_time_review.py tests/test_dream_inputs.py tests/test_dream_gemini.py tests/test_dream_run.py tests/test_settings.py -s`: **478 passed, 4 skipped in 43.82s**.

`JUST_DOTENV_LOAD=false just lint`: **All checks passed; 391 files already formatted**.
AST comparison confirms `_keywords`, `outcome_evidence` and `build_request` match current main exactly.
