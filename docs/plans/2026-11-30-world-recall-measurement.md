# Measure priming and spreading on the eval world

Status: prepared locally, 30 November 2026. No production load or measurement
has run. RUG-102 is merged as PR #207. RUG-25 remains open until measured.

## What is ready

- `world.py export` produces 250 engrams, 18 files and 243 question entries
  (284 turns, including 41 two-turn sessions) from the frozen public world.
- `measure_recall.py` reports hits at one and five, by family, with separate
  session-turn counts and median times. Search logging stays off.
- For priming, read `sets.follow_up.turns["2"]`: 26 questions. Check
  `sets.change_of_subject.turns["2"]`: 15 questions, with no losses allowed.
- For spreading, read `sets.linked`: eight questions, each worth 12.5
  percentage points. The export expects only the card with the answer.

Regenerate the inputs in this worktree:

```sh
uv run --frozen python scripts/eval/world.py export
```

The exports stay in ignored `eval/world/build/`. They contain invented data.
Never read private eval directories or use the owner's notes for this run.

## Before a production run

The handoff requires explicit approval to write 250 engrams and 18 files to
a dedicated made-up production account. Preparing the measurement does not
grant that approval.

A read-only database check on 30 November found one flagged test account:
two spaces, both owned by it, no other members, 38 engrams and three files.
It has been reset before. It is isolated but not empty. Reusing it would
mix with or replace existing test data; that choice remains with Wouter.

The loader still needs a production entry point. Do not disable the local
guard in `seed.py` or use its local superuser connection in production.
The entry point must:

1. Accept only the frozen world export and a flagged test account. Check
   that its two spaces have no other members and contain no unrelated data.
   Do not reset the existing conversation fixture or a real account.
2. Validate the export before writing. Reuse `world_load.load_export` for
   new engrams and file records, with the same equality checks on retries.
3. Store the 18 original file objects through the configured object store.
   The current loader writes attachment records and read pages, but does
   not upload those bytes or request their embeddings. Queue file embeddings
   through `embedding.request_file` as the test person; normal engram saves
   already request engram embeddings.
4. Report counts only. Check for an enabled embedding service, all 250
   engrams and 18 files present, no missing vectors, and no pending or failed
   indexing jobs. Readiness alone is insufficient if embeddings are disabled.
   Suppress exception detail that could expose text, references or identity.
5. Make no global configuration changes. Do not handle credentials; use the
   deployment's existing environment and authenticated tooling.

The first-place and per-turn reporting change is local to this branch. It
must be available to the measuring process before running the matrix; no
additional merge or deployment has been approved.

## Run matrix

Keep file reading on in every run. Measure both mechanisms separately first.
All switches and lifts below are command arguments for that process only.

| Run | Priming | Spreading | Lift |
|---|---|---|---|
| Baseline | off | off | unused |
| Priming | on | off | 0.3 |
| Spreading | off | on | 0.3 |
| Priming tuning | on | off | 0.5, then 1.0 |
| Spreading tuning | off | on | 0.5, then 1.0 |

For each run, pass the same `recall_sets.json` on stdin. Example, once the
approved target and reporting code are ready:

```sh
railway ssh -s reef-app -- uv run --frozen --no-dev \
  python scripts/measure_recall.py --email "${REEF_EVAL_EMAIL:?}" \
  --file-text on --priming off --spreading off \
  < eval/world/build/recall_sets.json
```

Warm the corpus with one untimed run. Record at least three measured runs
per configuration, interleaving baselines to reveal load or cache effects.
Record the deployed commit, export digest, model configuration without
secret values, settings, counts and timing spread. Keep outputs numeric.
Do not treat a single elapsed-time difference as a latency result.

## Report and decision

Report at one and five for all eleven families, second turns separately,
and gains or losses in question counts alongside percentage points. Six
families were already above 80% at five in the words-only baseline.
The existing hit metric means any expected item was found; it does not
establish a complete answer for the `two_engrams` family.

The design asks for at least two more answers at five on each mechanism's
own set and no loss on any other set. Check subject changes separately.
First-place gains are useful evidence but do not replace that threshold.
If separate mechanisms help, compare the chosen combination with baseline
for the design's maximum 20 ms median overhead.

This world run cannot establish the design's full release gate: private
sets are excluded by the handoff, and one household with eight linked
questions is limited evidence. State those omissions in the recommendation.
Keep both production switches off. Enabling or removing a mechanism is
Wouter's decision; rollout belongs to RUG-38.
