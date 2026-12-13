# Recall from long engrams — RUG-149, 13 December 2026

**Four of five long-engram questions pass with extra passages, against zero
with one passage.** Conditional opening passes three; combining both passes
four at a higher measured text cost. The default remains unchanged:
Wouter will choose it from the independent blind comparison. This pull request
is a draft until that choice; the evaluation switch and losing variants must
be removed before merge. No dream job is involved.

## What recall supplies today

Search ranks engrams first, then supplies one passage of at most 1,500
characters from each. Semantic search chooses the closest existing section
anchor. Without a usable section anchor, it widens the keyword match to a
paragraph or line within that limit. The section includes its title and heading;
a long relevant section can therefore lose later facts. Stored files use their
existing page/chunk passage path, which this change leaves unchanged.

The variants enrich the already-ranked results. They introduce no new index,
embedding representation, ranking policy or public parameter. V1/V3 make one
additional batched lookup of existing section vectors using the query vector
already computed. Reads retain the caller's row security and space scope.

## Rules fixed before measurement

The exact rules are in [PROTOCOL.md](../../eval/dream/headroom/PROTOCOL.md#rug-149-fixed-before-variant-measurements).
They were not changed after the first model call.

| Variant | Rule | Text budget |
|---|---|---|
| Before | Existing product recall, default five hits. | One passage per hit, at most 1,500 characters each. |
| V1 | Keep each original passage; add up to two other closest existing sections for bodies longer than 1,500 characters. Skip the aggregate and text already supplied. Without usable section anchors, use distinct Unicode question-token overlap, stable in document order. Allocate second passages before third passages. | Each extra passage ≤1,500 characters; extras share 7,500. Default-five passage text ≤15,000; absolute ceiling 75,000 at the existing maximum of fifty hits. |
| V2 | Add body length, a partial flag and the exact existing open call; strengthen opening guidance. The same model decides once whether the passages suffice and names at most two partial results to open. Only those complete bodies replace passages. No scenario labels enter the decision. | Original recall budget; opened bodies share 80,000 characters. Skip a body that would exceed the budget and record the refusal. |
| V3 | V1 and V2 together. Opening removes that result's extra passages. | Both budgets above. |

V1's extra allowance doubles the usual maximum five-result passage text while
sharing it across hits. V2 permits two explicitly chosen 40,000-character
engrams; recall never returns such a body whole by default. Short engrams
retain one passage. No V4 was added: the three variants already separate more
passages from conditional opening without adding another policy to interpret.

## Measurement and results

All twenty unchanged scenarios shared the same 330-engram memory in dedicated
local `reef_dream_a`. Before was measured afresh, not copied from stage 0.
Every variant used three answers per question, the existing Codex
`gpt-6.2-sol` answerer and unchanged fact judge. A majority means at least two
passes. Local `embeddinggemma:300m` query embeddings succeeded; this memory is
below the product's 1,000-engram reranker threshold.

The judge accepted **10/10 correct** answers and rejected **10/10 wrong** and
**10/10 vague** answers in the original calibration. The extension accepted
**6/6 correct** answers and rejected **6/6 neighbouring-value substitutions**,
using three English and three Dutch fictional long sources. This checks clear
value confusion; it does not settle borderline interpretations of the criteria.

| Kind | Variant | Majority passes | Mean total input characters | Maximum |
|---|---|---:|---:|---:|
| Crowding | before | 4/5 | 6,066.80 | 6,909 |
| Crowding | V1 | 4/5 | 7,691.40 | 9,033 |
| Crowding | V2 | 4/5 | 13,248.60 | 14,933 |
| Crowding | V3 | 4/5 | 16,497.80 | 19,181 |
| Stale copy | before | 4/5 | 6,010.40 | 8,060 |
| Stale copy | V1 | 4/5 | 7,506.60 | 11,607 |
| Stale copy | V2 | 4/5 | 13,291.00 | 17,871 |
| Stale copy | V3 | 4/5 | 16,283.40 | 24,965 |
| Long engram | before | 0/5 | 7,551.20 | 8,201 |
| Long engram | V1 | 4/5 | 11,889.80 | 15,391 |
| Long engram | V2 | 3/5 | 20,875.20 | 23,091 |
| Long engram | V3 | 4/5 | 25,941.47 | 32,493 |
| Scattered | before | 0/5 | 5,607.00 | 8,482 |
| Scattered | V1 | 0/5 | 7,645.20 | 12,392 |
| Scattered | V2 | 0/5 | 13,888.40 | 18,860 |
| Scattered | V3 | 0/5 | 16,875.07 | 27,888 |
| **All** | **before** | **8/20** | **6,308.85** | **8,482** |
| **All** | **V1** | **12/20** | **8,683.25** | **15,391** |
| **All** | **V2** | **11/20** | **15,325.80** | **23,091** |
| **All** | **V3** | **12/20** | **18,899.43** | **32,493** |

Final-answer prompts alone average 6,308.85 characters before, 8,683.25 for
V1, 8,176.15 for V2 and 9,375.38 for V3; their maxima are 8,482, 15,391,
14,089 and 16,079 respectively. V2 made sixty opening decisions and opened
one engram in 21/60 repeats. V3 also made sixty decisions, opening ten engrams
across 9/60 repeats. The full run completed **456 requests without retries**:
240 answers, 120 opening decisions, eighty condition-judge calls and sixteen
calibration-judge calls.

Passes out of three for every question:

| Question | Before | V1 | V2 | V3 |
|---|---:|---:|---:|---:|
| s0-01 | 3 | 3 | 3 | 3 |
| s0-02 | 0 | 0 | 0 | 0 |
| s0-03 | 0 | 0 | 0 | 0 |
| s0-04 | 0 | 0 | 0 | 0 |
| s0-05 | 3 | 3 | 3 | 3 |
| s0-06 | 3 | 3 | 3 | 3 |
| s0-07 | 0 | 3 | 0 | 2 |
| s0-08 | 0 | 0 | 0 | 0 |
| s0-09 | 3 | 3 | 3 | 3 |
| s0-10 | 3 | 3 | 3 | 3 |
| s0-11 | 0 | 3 | 3 | 3 |
| s0-12 | 0 | 0 | 0 | 0 |
| s0-13 | 3 | 3 | 3 | 3 |
| s0-14 | 3 | 3 | 3 | 3 |
| s0-15 | 0 | 3 | 3 | 3 |
| s0-16 | 0 | 0 | 0 | 0 |
| s0-17 | 0 | 0 | 0 | 1 |
| s0-18 | 3 | 3 | 3 | 3 |
| s0-19 | 0 | 3 | 3 | 3 |
| s0-20 | 0 | 0 | 0 | 0 |

Characters count the exact serialized question, context and instruction,
including metadata. The main cost measure also includes the opening-decision
prompt for V2/V3. It excludes fixed CLI/system/schema overhead and output;
it is not a token count or a dollar price. Means cover all three repeats.
The [committed snapshot](../../eval/dream/headroom/recall-long-v1.json) retains
per-question, per-repeat scores and both character measures.

V1 and V3 gain the same four long-engram majority passes: s0-07, s0-11,
s0-15 and s0-19. V2 gains the latter three. On s0-07, V2 opened the right
engram all three times and gave the correct latest duration, but omitted the
required “third” ordinal. Its failure is not an opening-decision failure.
V3 passed two of three answers there; V1 passed all three.

The remaining long case, s0-03, still gives the recorded facts but qualifies
their current validity; the unchanged judge rejects that qualification.
The stale-copy case s0-02 gives the current budget but mentions an old value,
which the criteria forbid. On s0-17, “two hotel nights” does not satisfy the
judge's requirement for “weekend”. These are the earlier scoring caveats,
not grounds to revise verdicts. None of the scattered questions gains a pass:
expanding found engrams does not recover the missing ones. No scenario failed
loading or structural validation.

The full local journals are in `eval/dream/results/rug149-known-01/`: exact
recall objects, potential open sources, selected opens, refusals, every model
input/output and every fact verdict. Potential bodies were prefetched under
the original graph; only those named by the opening decision reached the
answerer. This measures the decision and supplied text, not live tool latency.
The original content, links and vectors were unchanged after retrieval; the
1,033 earlier stage-0 artifacts were verified byte-for-byte unchanged.

## Checks

All twenty known questions returned identical ranked references across the
four variants, and every baseline recall object matched the original stage-0
input. The local offline benchmark's twenty-four questions also returned
identical ranked references. The tests cover files, replacement links, ranking,
space isolation, short engrams, 6,000–40,000-character engrams, shared budgets,
conditional opening, interrupted call journals and interrupted memory loading.

| Command | Last summary |
|---|---|
| `JUST_DOTENV_LOAD=false just test-py tests/test_search.py tests/test_search_hybrid.py tests/test_search_files.py tests/test_search_replaced.py tests/test_search_spread.py tests/test_eval_harness.py tests/test_recall_sets.py` (before) | `299 passed in 34.76s` |
| `JUST_DOTENV_LOAD=false just test-py tests/test_search.py tests/test_search_hybrid.py tests/test_search_files.py tests/test_search_replaced.py tests/test_search_spread.py tests/test_eval_harness.py tests/test_recall_sets.py tests/test_recall_variants.py tests/test_recall_long_eval.py tests/test_dream_headroom.py -s` | `335 passed in 38.71s`; `24 offline questions: identical ranked refs in before/V1/V2/V3` |
| `JUST_DOTENV_LOAD=false just test-py tests/test_method_find.py tests/test_method_file_text.py tests/test_protocol.py` | `84 passed in 18.02s` |
| `JUST_DOTENV_LOAD=false just test-py tests/test_recall_long_eval.py` (after adding loader-resumption coverage) | `7 passed in 17.92s` |
| `JUST_DOTENV_LOAD=false just test-py tests/test_search_lift.py tests/test_world_fusion.py tests/test_measure_recall.py` | `58 passed in 20.59s` |
| `.venv/bin/python /tmp/rug146-local.py scripts/eval/recall_long.py --database reef_dream_a --reuse-memory eval/dream/results/rug146-stage0-02 --variant all --output eval/dream/results/rug149-known-01` | `Complete; see comparison.json and per-question journals.` |
| `JUST_DOTENV_LOAD=false just lint` | `All checks passed!`; `404 files already formatted` |

The local wrapper above set the dedicated database and local embedding URL
without reading an environment file; the portable command below needs no wrapper.
These test runs cover 478 distinct tests after the change; the six runner tests
repeated in the later file run are counted once. No measurement rule was
retuned after scoring. Two initial test-fixture errors were corrected before
measurement: a wrong question-field name, and a shared-space fixture that
correctly triggered the product's private-copy guard.

## Blind comparison command

Use the existing dedicated local database `reef_dream_b` or `reef_dream_c`,
owned by the non-superuser `reef` role with the vector extension, and the
installed checkout `.venv`. The runner migrates it with the app role. Codex
must be signed in for `gpt-6.2-sol`. No Gemini key is needed.

I started local Ollama with `OLLAMA_NO_CLOUD=1` and
`OLLAMA_HOST=127.0.0.1:11434`, using the cached `embeddinggemma:300m`, and warmed
it before querying so model loading did not consume the product's two-second
timeout. Repeat these commands in a separate terminal:

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

```sh
curl --fail --silent --show-error --output /dev/null \
  http://127.0.0.1:11434/api/embed \
  -H 'Content-Type: application/json' \
  -d '{"model":"embeddinggemma:300m","input":"Warm the local query model."}'
```

Then, from this checkout:

```sh
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  .venv/bin/python scripts/eval/recall_long.py \
  --database reef_dream_b \
  --scenarios /absolute/path/to/scenarios.json \
  --variant V1 \
  --output eval/dream/results/rug149-blind
```

Repeat with `before`, `V2` and `V3`, using the same file, database and output
folder; `all` also runs them together. The first run loads the frozen world
plus the entire supplied file. Later runs verify and reuse that same memory.
The implementer has not seen the blind set. If another loaded memory owns the
frozen file keys, use the other dedicated database; nothing is deleted.

The command uses the repository's standard local connection defaults. If local
credentials differ, provide the matching dedicated `DATABASE_URL` yourself
and omit its `-u`; do not store credentials in results. No `.env` is read.
Completed calls resume from journals; an ambiguous interrupted call requires
explicit `--retry-incomplete`. Changed code, rules, scenarios, world or
settings are refused. Embedding failure stops rather than measuring lexical
fallback; memories reaching the reranker threshold stop pending a verified
local reranker. [Full instructions](../../eval/dream/headroom/RECALL-LONG.md)
explain the journals and checks.

## Limits and next decision

**V1 is the leading candidate for the blind comparison.** On this known set
it matches V3's 12/20 majority passes and 4/5 long-engram passes, without a
model decision call. Its mean input is **1.38×** baseline, against **2.43×**
for V2 and **3.00×** for V3. That is evidence for a bounded extra-passage
approach here, not proof that three sections suffice for unseen 40,000-character
engrams. I recommend choosing only after the owner's blind result, then
removing the other variants and switch before merge.

No blind measurement, production access, Linear change, Gemini call, new
index or dream job was made. No scenario, criterion or earlier result was
changed. The production length counts in the task came from the owner, not
from this worker. The known set reaches only about 6,200 characters; tests of
40,000-character bodies establish bounds, not answer quality at that length.
The blind result must decide the default before this draft can merge.
