# Long-engram recall measurements

## RUG-158: deterministic delivery measurement

The new mode runs no model, embedding service or judge. It uses actual
product lexical `recall` and `open` on one fictional memory in an already
initialized dedicated database (`reef_dream_a`, `_b` or `_c`). It never uses
`reef` or `reef_test`. `before` sets the actual `REEF_SEARCH_PARTS` setting off,
preserving main-branch passage and whole-opening behavior; `after` sets it on
in the same build. Ranked refs must agree. The fixtures and three policies
remain those frozen before the first review measurement.

The three frozen policies are recall only; open the first partial engram hit
once when evidence is missing; and the same followed by `read_after` until
evidence arrives or the engram ends. Evidence is only an oracle stopping
rule, never a selector of refs or offsets. No suggestions or outlines are
opened. See [the freeze](PARTS-REVIEW-FROZEN.md) for exact rules and limitations.

```sh
env -u DATABASE_URL -u REEF_SEED_DATABASE_URL \
  .venv/bin/python scripts/eval/recall_long.py \
  --database reef_dream_c --deterministic --variant all \
  --scenarios eval/dream/headroom/parts-review.json \
  --output eval/dream/results/rug158-review-fresh
```

Use a fresh output folder. Each run creates a separate fictional owner;
existing memories are not reset or overwritten. The known file freezes the
five original `long_engram` questions and the three public conversation
fixtures; the review file adds six questions over dense 24,000/80,000-character
manuals. Both use complete source lines as evidence. No private questions were
read. `parts-comparison.json` records per-question coverage, delivered body
characters, metadata JSON characters, full JSON characters, opens, and code/input
digests. Each question also has the exact before/after recall and open JSON.
An open counts one call with one ref. Coverage requires the complete literal
evidence span in one body or passage from the correct ref; outline text,
metadata and another engram cannot satisfy it.

For a fresh blind set, supply a JSON array in this format:

```json
[
  {
    "id": "blind-01",
    "question": "What is the fee?",
    "engrams": [
      {"ref": "personal/fees.md", "title": "Fees", "body": "The fee is 37 euro."}
    ],
    "evidence": [
      {"ref": "personal/fees.md", "text": "The fee is 37 euro."}
    ]
  }
]
```

Use `personal` or `gezin` space refs. Include distractors as additional engrams.
Repeated refs must have identical title/body. Every evidence span must occur
verbatim in its declared source. All scenarios are loaded together, in file
order; nothing is filtered or repaired. The final blind runner operator can
point `--scenarios` at their own file without sharing it with the implementer.

The full local conversation set is separately opt-in through the required
test entry point:

```sh
REEF_PART_CONVERSATIONS=1 JUST_DOTENV_LOAD=false \
  just test-py tests/test_parts_local_conversations.py -q --tb=short
```

It uses `reef_dream_c`, existing isolated Codex test authentication and lexical
retrieval, with temporary work inside this worktree. It requires the already
initialized dedicated database and writes the usual conversation report.
The pytest assertion proves the runner completed; consult that report for
passes, failures, unavailable-service skips and model limitations.

## Historical RUG-149 model comparison

RUG-149 introduced V2: one passage with body length, a completeness
flag and an exact open call when partial. The production variant switch and
V1/V3 have been removed. The historical comparison at commit `f48553e` used
the rules fixed in [PROTOCOL.md](PROTOCOL.md#rug-149-fixed-before-variant-measurements).
No new model measurement was run during finalization.

The historical mode supports `before`, `V2` and `all` (both). It disables the
new part shaping on the eval side to preserve that old surface, then calls product
recall once per question; `before` removes only the three new fields on the
eval side. V2's frozen opening-decision prompt remains local to the runner:
it models an assistant, rather than adding a product model call. Historical
four-variant results remain unchanged and require their original commit;
the changed code/protocol digest deliberately refuses their journals for resume.

## Local prerequisites

Use this checkout's installed `.venv`, PostgreSQL on `localhost:5433`, and an
existing dedicated database `reef_dream_b` or `reef_dream_c`, owned by the local
non-superuser `reef` role, with the vector extension. The runner migrates this
dedicated database using `scripts/migrate.py` under that role. Never point it
at the development database or production; it rejects other hosts, ports and
names, superuser/BYPASSRLS roles, and hosted deployment environments.

The command below uses the repository's standard local database connection
settings and replaces only the database name. If your local credentials differ,
provide `DATABASE_URL` yourself for exactly the selected dedicated database;
then omit `-u DATABASE_URL`. Do not put credentials in results or commit them.
No `.env` file is read by this workflow.

The existing Codex CLI must be signed in and able to use `gpt-6.2-sol`. The
answerer, opening decision and judge use that same isolated hook. No Gemini
key is needed. The local embedding service is needed to load ordinary product
vectors for a fresh fictional memory and to embed search questions; no new
index, model or embedding representation is introduced.

Start Ollama in a separate terminal, bound to the local machine:

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

The cached model must be `embeddinggemma:300m`. Warm it before measuring, so a
cold load does not hit the product's unchanged two-second query timeout:

```sh
curl --fail --silent --show-error --output /dev/null \
  http://127.0.0.1:11434/api/embed \
  -H 'Content-Type: application/json' \
  -d '{"model":"embeddinggemma:300m","input":"Warm the local query model."}'
```

A query-embedding failure stops measurement rather than accepting lexical
fallback. A memory at or above the product's 1,000-engram reranker threshold
also stops: this runner has not verified a local reranker for that larger case.

## One named variant on the blind file

Replace `/absolute/path/to/scenarios.json` with the file you control. The
implementer does not inspect that file. Keep the output folder the same when
running the other variants on the same loaded memory:

```sh
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  .venv/bin/python scripts/eval/recall_long.py \
  --database reef_dream_b \
  --scenarios /absolute/path/to/scenarios.json \
  --variant V2 \
  --output eval/dream/results/rug149-blind
```

Repeat with `--variant before`, changing nothing else. `--variant all`
measures both in one invocation. A folder
lock prevents concurrent runs from racing on the same journals. Never use an
output folder belonging to a different experiment.

The first invocation loads the entire frozen world and every supplied scenario
as one memory. Later invocations verify and reuse that same memory. A scenario
file may have any positive number of questions in the original format; it is
never edited, reordered or filtered. Frozen world file keys are database-wide:
if another loaded memory already owns them, use another dedicated database;
the runner does not delete or overwrite that memory.

## Resuming and evidence

Rerun the identical command after an interruption. Completed model responses
are reused, not requested again. Every call stores its exact instruction,
request, schema and raw response. A journal with `pending.json` and no saved
response is ambiguous: inspect it, then add `--retry-incomplete` only when you
want to retry that possibly spent call. Attempt counts are retained. The
runner refuses changed scenario/world/protocol/model/code/settings snapshots.
A bug fix must be reported and measured in a new results folder; never retune
rules after seeing scores.

The runner collects current product recall and strips only the new fields
for before, checking identical ranked references before any answer call. Product open bodies are prefetched
into local artifacts under the original graph; **only the decision's selected
bodies enter the answer prompt**. At most two are opened, with 80,000 total
body characters; refused refs and over-budget bodies are recorded. Original
memory content, links and vectors are checked unchanged after retrieval.

The original thirty-answer judge check uses the fixed known calibration sample.
Six additional English/Dutch long-source cases require the judge to reject a
neighbouring item's value while accepting the requested value. A failed gate
stops all condition answers. Each question then gets three independent answers
per variant, judged on the unchanged required/forbidden facts.

Artifacts include:

- `protocol.json`: input, code and rule digests, model and search settings.
- `memory/`: load identity and completion marker for safe reuse.
- `retrieval/`: exact results for every variant, raw open sources, memory hashes.
- `calibration/`: every calibration input, output and gate result.
- `runs/VARIANT/QUESTION/1..3/`: decision and answer journals, selected opens,
  refused checks, prompt character counts and per-fact verdicts.
- `runs/VARIANT/summary.json`: question scores and per-repeat sizes.
- `comparison.json`: majority passes and character means/maxima, overall and
  by scenario kind. It includes every completed variant in the folder.

`answer_prompt_chars` counts the complete final-answer prompt. The primary cost
comparison is `total_input_chars`, which also includes the opening-decision
prompt for V2. Both count Unicode characters including JSON and metadata,
excluding fixed CLI/system/schema overhead; neither is a token or price claim.

For the implementer's known-set comparison, the same runner uses
`--database reef_dream_a --reuse-memory eval/dream/results/rug146-stage0-02`.
It restores only the earlier link-control sources temporarily, then rolls back;
all original artifacts remain untouched. That reuse option is not needed for
the blind command above.
