# RUG-146 stage 0

This measures whether duplication or fragmentation prevents useful answers.
It builds no dream job. A2 passes only if at least six of the twenty frozen
questions fail before in at least two of three answers and pass with the
oracle in at least two of three. No question is edited, dropped or reordered.
The counts in A1 are observations, not duplicate thresholds.

`PROTOCOL.md` fixed control a before the scenario file was read. The supplied
scenario file is copied byte for byte. Its digest and the frozen world's
digest are saved with each run. Structural problems stop the complete run;
they are recorded in `validation.json` rather than repaired.

## Local prerequisites and commands

Use the ordinary non-superuser `reef` role on **localhost:5433**, in one of
`reef_dream_a`, `reef_dream_b`, `reef_dream_c`. Set `DATABASE_URL` yourself to
that dedicated database; never use the shared development database. The local
role owns the database and runs migrations. No seed superuser is needed:
the runner creates a fictional self-invited owner under normal row security,
then invites a fictional member through the application.

```sh
# DATABASE_URL must already name an allowed dedicated database.
REEF_MIGRATION_DATABASE_URL="$DATABASE_URL" .venv/bin/python scripts/migrate.py

# Local embedding service, as in scripts/eval/README.md.
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
# In another terminal, if the model is not already cached:
ollama pull embeddinggemma:300m
export REEF_EMBEDDING_URL=http://127.0.0.1:11434

# A1 only; no answerer or judge calls.
.venv/bin/python scripts/eval/dream_headroom.py --world-only \
  --output eval/dream/results/rug146-world

# A1–A3; needs the existing Codex sign-in (gpt-6.2-sol).
.venv/bin/python scripts/eval/dream_headroom.py \
  --scenarios eval/dream/headroom/scenarios-v1.json \
  --reuse-world eval/dream/results/rug146-world \
  --output eval/dream/results/rug146-stage0

# Additional c/d/e controls, on that completed run's unchanged loaded memory.
# No reload, new stored embeddings, or repeated baseline/oracle model calls.
.venv/bin/python scripts/eval/dream_headroom.py \
  --extend eval/dream/results/rug146-stage0 \
  --output eval/dream/results/rug146-open-controls
```

Each invocation needs a fresh output directory. Without `--reuse-world` it
creates a new isolated memory; use an empty dedicated database because frozen
file keys are unique across the database. `--reuse-world` verifies and reuses
the earlier A1-only copy, preserving its contents and vectors. That copy can be
extended once; a later full run needs another fresh dedicated copy. The runner loads
the entire frozen world, including files, then all scenario engrams together. The standard persona engram remains, as it does in the
product. Shared scenario authorship follows `owner`/`member`. Scenario dates
set creation and update timestamps; frozen world creation dates use the
existing loader. All vectors are made by the product embedding functions.
A1 itself only reads stored vectors and never embeds anything.

Search calls product `recall` with the default five results. A failed query
embedding stops the measurement instead of accepting lexical fallback. The
current runner stops if the memory reaches the product's 1,000-engram rerank
threshold: that larger case requires verifying a local reranker first. The
small frozen memory uses the product's normal no-reranker route.

## What the conditions mean

- **Before:** the complete first five result objects, unchanged.
- **Oracle:** complete bodies of only the labelled right engrams, in label
  order. This is an upper bound on retrieval *and passage selection*, not
  evidence that changing search alone will obtain that gain.
- **Control a:** token-set Jaccard ≥0.95 drops a passage matching an earlier
  retained passage; empty token sets are distinct and numbers remain tokens.
  Keep the actual first five as the prefix, append previously unseen results
  from a second product recall at its default 50-result ceiling, and filter
  and refill to five. Replacement ordering depends on the requested limit;
  both raw calls and the joined ranking are saved so that difference is visible.
- **Control b:** add labelled `duplicate` replacement links and `old_new` links
  only in `stale_copy` scenarios, after collecting every baseline. The explicit `newer` label chooses a version;
  duplicates use written date, then path for equal dates. The product's normal
  replacement ordering implements newest wins. Existing links remain; engram
  rows are checked unchanged. This assumes perfect labels and is an upper
  bound for links only, not a practical linker. Related/conflicting pairs
  receive no replacement link. Per the owner’s final clarification, scattered
  status changes receive links only in **control_b_scattered**, a fifth condition
  reported separately and never used for the A2 threshold. It is measured three
  times per question, just like the primary controls.
- **Control c (open):** open the original first five engrams using product
  `open`; replace each recall passage with its complete body and preserve
  order and metadata.
- **Control d (ten):** actual product `recall(limit=10)` results, unchanged.
- **Control e (ten and open):** apply control c's complete-body rule to the
  ten results from control d. File results, if present, retain their passages
  and are reported separately.

The extension checks the original scenario and hook hashes, model, search
settings, owner and memory contents. It reuses the successful original judge
calibration. Earlier link-control changes are temporarily undone on their
source engrams, preserving original world replacement links. Every fresh
default recall must exactly match its saved baseline. The transaction then
rolls back; complete content, link and stored-vector hashes must match before
any answers are requested. The new results folder includes raw open responses,
all c/d/e inputs and verdicts, and a digest manifest proving that the earlier
artifacts were left unchanged.

`characters.json` gives the Unicode character count per question and condition
of the exact answer prompt: instruction, fixed data-handling suffix, and JSON
question/date/context including metadata. It excludes fixed CLI/system/schema
overhead. This is a comparable input-size measure, not tokens or a price.
Before and oracle counts come from their saved inputs, without new calls.

The answerer receives only question, fixed date and passages, including the
product's reference metadata. It sees no labels or required facts. Three
separate ephemeral calls per condition expose spread; they are not three
independent models. The judge sees each answer with an opaque id, question and
fact criteria, without a condition name. Every required fact must be stated
and every forbidden value omitted, even in a historical contrast. Every
criterion has a boolean and a reason; missing or duplicate verdicts stop.

Calibration uses the first ten questions in file order: ten answers stating
all required facts, ten asserting a forbidden value (or denying the first
required fact when there is no forbidden value), and ten vague non-answers.
All ten correct answers must pass and all twenty others fail. A failure stops
before any condition answers. Inputs, schemas, outputs and verdicts are saved
under `calibration/` and `questions/`. Results stay in the ignored results
folder; the written report links to the local artifacts. A failed calibration
is a measurement limitation, never a zero-headroom result.

## Counts in production

After merging, the operator can run `scripts/duplicate_counts.py --email PERSON`
with the app's normal configured environment. It prints one JSON object with
numeric leaves, nothing identifying a person or space. It refuses superuser
and BYPASSRLS roles. Only that person's readable personal/shared spaces count.

There is no database-wide mode: `src/reef/rls.py` forces row security even on
the table owner; the production app role has no global reporting capability.
`reef_authz` is a NOLOGIN helper-function owner, not a reporting credential.
Consequently no operator breakdown of groups smaller than five is exposed.
Do not sum per-person outputs: shared spaces would be counted repeatedly.

Each band counts engrams, not pairs: the nearest *other* engram within the
same space and model/dimensions. The title and body views restrict that
neighbour to matching normalized titles or exact whitespace-normalized bodies.
Title normalization lowercases and collapses whitespace; body normalization
preserves case. Empty values are not matches. Unordered pair counts include
missing-vector engrams; similarity bands cannot. Missing vectors and no
comparable neighbour are explicit. Exact scans are quadratic within a space;
run off peak on large memories. Similarity cannot distinguish a duplicate from
same-topic engrams with different facts.
