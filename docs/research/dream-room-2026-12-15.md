# Room for dreaming on the scale memory — 15 December 2026

The frozen rules find **1,018 time-candidate engrams** and **100 same-subject
groups**. Both clear the 50-item gate for a later trial. They are candidate
counts, not confirmed defects. The accumulated-engram and broken-link lists do
not clear the gate. Only **19 engrams** qualify for the clean control; a sample
of 200 is impossible without changing the rules or adding material.

No model, dream, embedding service or reranker ran. The script read the 1,037
engrams in `reef_scale_mix_156` on localhost:5433 through one repeatable-read,
read-only transaction, under the application role and row security. The
connection also defaults to read-only. No migration, memory write or scratch
table was used. Today was fixed at **2026-12-15**. Method and script hashes were
saved before counting, with product-module hashes and a final snapshot digest.

## Counts and trial units

| Frozen list | Real | Fictional | Total | At least 50 trial items? |
|---|---:|---:|---:|---|
| Time-candidate engrams | 19 | 999 | 1,018 | Yes, per engram |
| Time-candidate passages | 62 | 2,200 | 2,262 | Yes, also per passage |
| Same-subject groups | 0 | 100 | 100 | Yes, per group |
| Members of same-subject groups | 0 | 242 | 242 | Group members are not separate trial items |
| Above 6,000 characters, no level-2/3 heading | 0 | 7 | 7 | No |
| More than 20 stored revisions | 0 | 0 | 0 | No |
| Union of accumulated-engram lists | 0 | 7 | 7 | No, per engram |
| Broken wiki source/target pairs | 0 | 0 | 0 | No, per pair |
| Source engrams with broken wiki links | 0 | 0 | 0 | No |
| Eligible and sampled clean controls | 18 | 1 | 19 | Control only; 181 short of requested sample |

All same-subject groups are wholly fictional; none mix real and fictional
engrams. Group sizes are 74 pairs, 18 triples, three groups of four, four groups
of five, and one group of eight. Forty groups were exported for independent
reading, spread across sizes. All 1,037 current whole-engram vectors were
available and nonzero; 173 within-space pairs met the cosine cutoff before
the shared-label check.

## Frozen definitions and limits

**Time:** call `reef.dream_time.select_clauses` unchanged, as the existing
selection check does, using path, title, body, original creation date and active
same-space incoming `supersedes` status. Count its input candidates before job
budgets, consent and version-claim scheduling. A returned span is a passage,
not necessarily one sentence. The selector is permissive: historical or
already-correct dated text can be selected. These numbers do not establish
that 2,262 statements are still phrased as future plans or need repair.

**Same subject:** exact pairwise cosine of existing `embeddinggemma:300m`
whole-engram vectors, within a space, with matching dimensions and current
content hashes. An edge needs cosine at least **0.90** and a shared specific
label: either a complete tag or an alphabetic title token of at least four
letters. Normalisation is Unicode NFKC, casefolding and whitespace collapse;
tag and title labels are distinct types. Specific means present in at most
`max(2, floor(0.05 × engrams in that space))` engrams. English and Dutch use the
same rule, without a vocabulary list or stemming.

Groups are connected components of at least two members, so they do not overlap.
Chaining can join members that do not directly meet the pair rule. A common
label and high similarity can still mean different entities or facts; a topic
mentioned only in bodies can be missed. **How many groups could safely become
one engram is unknown until the independent reader assesses them.** No cutoff
was tuned after seeing the counts. Review selection shuffles with seed
16220261215, stable-sorts by group size and takes 40 evenly spaced positions,
including both endpoints.

**Accumulated:** strictly more than 6,000 body characters and no level-2 or
level-3 heading under Reef's Markdown parser, or more than 20 stored revision
rows, including the first write. The combined import restarted version history.
The zero revision result therefore describes this database, not the originals'
lifetime editing or the fictional writer account's history. No other history
was silently substituted. The two accumulated sublists have no overlap.

**Broken links:** extract distinct current-body targets with
`indexfields.reference_targets`, parse with `links.parse_target`, and check
existence in the appropriate readable space. Explicit aliases use the measured
account's mapping; unqualified paths stay in their source space. Fragments do
not affect existence. Missing paths, empty paths and unknown aliases would be
reported separately; all are zero here. Intentional forward links and access
limits could otherwise resemble broken links; bad section fragments are not
measured.

**Clean control:** exclude every engram on any candidate list, including every
group member and broken-link source. Sample sorted remaining ids without
replacement using seed 16220261216. All 19 eligible engrams were retained;
none were replaced after reading. “Clean” means unflagged by these detectors,
not independently verified healthy. The time selector's very broad coverage
makes this control too small for the requested 200-engram test.

## Artifacts and validation

Text-bearing artifacts are only under
`~/.reef-eval-private/own-engrams/2026-12-14/rug162-room/`:
`method.md`, `past-plans.json`, `same-subject.json`, `same-subject-sample.json`,
`accumulated.json`, `broken-links.json`, `clean.json`, `inputs.json`,
`complete.json` and private diagnostics. Lists carry ids, refs and versions;
the review sample includes full titles and bodies. `summary.json` has counts.
Completed output cannot be overwritten by the runner.

Counting script: `scripts/eval/dream_room.py`. The command is:

```sh
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  .venv/bin/python scripts/eval/dream_room.py
```

This completed once, with database read-only mode confirmed. Tests:
`just test-py tests/test_dream_room.py` — **6 passed in 10.88s**.
`just lint` — **all checks passed; 424 files already formatted**.
The test cases use fictional in-memory entries and no model service; the
repository harness performs its normal test-database setup.

The independent group review and the decision about the undersized clean
control remain with the coordinator. No dream trial is authorised by these
counts alone.
