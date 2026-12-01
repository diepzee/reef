# Measure priming and spreading on the eval world

Status: measurement complete, 30 November 2026. Neither mechanism passed its
target-set gate. See `docs/eval/2026-11-30-priming-spreading-world.md` for the
results, limits and recommendation. Both production switches remain off.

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

A read-only database check on 30 November found one flagged test account:
two spaces, both owned by it, no other members, 38 engrams and three files.
Wouter approved loading and explicitly chose to replace that existing data.

`scripts/eval/world_account.py` is the production entry point. It accepts
only the frozen digest and selects exactly one flagged account, without
printing its identity. It checks isolation, active jobs, object-key conflicts
and the exact reviewed counts. `load --replace --expect-engrams 38
--expect-files 3` replaced the database contents in one transaction, using
Reef's test-account reset checks and the existing world loader. It uploaded
and verified the 18 file objects and queued their embeddings. Old objects
were erased after commit. Existing spaces and memberships were retained;
the loader ensures the world has its required shared-space alias.

The count-only check before measurement showed 250 engrams, 18 files, zero
missing vectors, zero pending or failed jobs, and 73 search-log rows.
Embeddings and file reading were enabled. Priming and spreading were off.

The local seed command remains local-only. No deployment variables or
credentials were changed. Reviewed local code was sent on stdin to one-off
Railway Python processes, so running it needed no additional merge or deploy.
The existing conversation reset still restores the old fixture; running it
would replace this world.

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

`scripts/eval/world_measure.py` runs this matrix with three repetitions,
after one baseline warm-up. It selects the sole flagged account, requires
the complete world to be indexed, and stops if retrieval emits a warning.
Each round begins with baseline; the second reverses the variant order.
It prints only numeric reports and restores process settings on exit.

For each run, pass the same `recall_sets.json` on stdin. The underlying
single-run command, when the reporting code is available in the deployment:

```sh
railway ssh -s reef-app -- uv run --frozen --no-dev \
  python scripts/measure_recall.py --email "${REEF_EVAL_EMAIL:?}" \
  --file-text on --priming off --spreading off \
  < eval/world/build/recall_sets.json
```

Warm the corpus with one discarded run. Record at least three measured runs
per configuration, interleaving baselines to reveal load or cache effects.
Record the deployed commit, export digest, relevant settings, counts and
timing spread. Keep outputs numeric.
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
The script passes session history directly; its timer excludes MCP transport
and production search-log lookup. It cannot alone certify end-to-end latency.

This world run cannot establish the design's full release gate: private
sets are excluded by the handoff, and one household with eight linked
questions is limited evidence. State those omissions in the recommendation.
Keep both production switches off. Enabling or removing a mechanism is
Wouter's decision; rollout belongs to RUG-38.
