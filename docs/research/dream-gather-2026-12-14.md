# Gather dream — implementation and comparison

Status: product built dark; local comparison is running. Nothing is enabled in
production. The owner chose to build on 14 December regardless of the retrieval
gate; that gate remains the baseline, not evidence that gathering works.

## Product decisions

[PR #298](https://github.com/diepzee/reef/pull/298) adds same-space, same-author
candidate discovery, source-linked overviews, machine-readable provenance,
live freshness checks, guarded renewal, journal and undo. The
[design](../specs/2026-12-14-dream-gather.md) was written before measurement.

The owner approved two choices: renew only untouched generated overviews in
place; preserve recall's ordinary results and append at most one current
overview that ordinary ranking puts in its first five. Its passage is at most
1,500 characters. With fewer than three surviving sources, renewal leaves the
stale overview alone and records a count. Human edits clear the current claim;
history prevents the job from taking that engram over again.

Candidate anchors are exact title phrases, capitalised title words and common
local wiki-link targets. They propose groups rather than prove identity. The
model checks differences and existing coverage first. Groups have 3–10 sources,
at most 30,000 whole-body characters and one current author; at most 32 groups
are considered. Existing action/spend caps can be tighter. This misses
paraphrases, topics without these anchors and oversized groups. No candidate
rule or prompt is tuned on the known scenarios.

Every rendered statement has a same-space source link and a verified literal
quote in the model output. That proves citation/quote presence, not entailment.
Two independent model audits check H2–H5 and W2 in the eval. Gemini writing with
Codex checking provides provider separation; the Codex writer stand-in does not.

The migration adds provenance JSONB to current engrams and revisions. It briefly
takes exclusive table locks, with a five-second timeout and atomic rollback;
constant defaults do not rewrite the tables. Reversal drops provenance while
retaining text. The web view has one provenance/staleness line.

## Blind gate baseline

Blind set A, scored once by the coordinator; its contents were not accessed.

| Condition | Majority passes | Needed engrams seen, mean | Recalls | Tool characters |
|---|---:|---:|---:|---:|
| a: one recall | 2/20 | 2.9 of 5.5 | 1 | 7,347 |
| b: assistant loop | 5/20 | 4.6 of 5.5 | 3.5 | 47,568 |
| c: right engrams | 12/20 | all | 0 | 7,685 |

Some oracle failures were disputed scoring: unasked details and an explicitly
historical value treated as current. This comparison therefore calibrates that
specific distinction and reports expected-fact share beside strict pass/fail.
It does not change scenario facts or acceptance bars.

## Reproduction

Prerequisites: a dedicated local app-role database (`reef_dream_b` or
`reef_dream_c`) on port 5433 with the vector extension; Codex signed in for
`gpt-6.2-sol`; local Ollama with `embeddinggemma:300m`. The service was already
running on this machine and was reused. To start it yourself, create a scratch
folder in the worktree and run `TMPDIR="$PWD/eval/dream/build/gather-scratch"
ollama serve`. Never use the shared development database. The runner migrates
its dedicated database and rejects a superuser or row-security bypass role.

```sh
mkdir -p eval/dream/build/gather-scratch
REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  .venv/bin/python scripts/eval/dream_gather_run.py \
  --database reef_dream_b --scenarios <scenario-file.json> \
  --also-load <optional-second-file.json> --writer codex \
  --output eval/dream/results/gather-blind-b
```

Omit `--also-load` when unused. `--writer gemini` uses the real product client and
requires `REEF_DREAM_GEMINI_API_KEY` in the local environment; no key is read or
printed by the report. The runner supplies only its fictional space's consent
and switches for the dream pass. The scenario date is used; mixed dates require
an explicit `--today YYYY-MM-DD` for that single pass. Requests and verdicts are
cached with their inputs. An interrupted call requires `--retry-incomplete`.
A memory that reaches the product reranker threshold stops rather than silently
using a different search. All original author labels are saved; the existing
loader maps non-owner shared-space authors to its fictional member and imports
personal-space engrams as the owner.

To re-judge saved answers without new answer or writer calls, use the same
command with `--rejudge review2`. Results go under `rejudgements/review2`; earlier
answers and verdicts remain intact. Each overview is exported under
`overviews/<number>/overview.md`, beside source snapshots and both audits.

## Validation and findings

Product: 364 targeted whole-file tests passed, including migration-chain checks.
The first full run found seven failures: one unknown-space guard and six tests
whose existing search boundary had been bypassed. The boundary and guard were
fixed; all 140 affected whole-file tests then passed. The second full workspace run passed: 4,062 passed, 6 skipped in 425.52 seconds. Frontend, image, changelog and release checks passed on the updated PR;
backend checks remain pending at this writing.

Eval: 29 offline tests passed before the live run. During calibration, before
any scenario answers or gather calls, the driver was found to use the real date
instead of the fictional scenario date. It was stopped and corrected, preserving
eight completed calibration calls and retrying the interrupted call explicitly.
The original folder remains as a record. The candidate rules and prompts did
not change. The corrected run uses 15 March 2027 for the known scenarios.

The local writer is the labelled Codex stand-in. Its hook does not expose billed
or thinking tokens, so actual spend and thinking use cannot be certified. The
runner reports the configured Gemini-price estimate separately and conservatively
limits the stand-in's serialized output in bytes; this may refuse a result the
Gemini token ceiling could fit. W2 remains provisional with the same-provider
stand-in. Owner review of five fictional overviews and blind set B are pending.
