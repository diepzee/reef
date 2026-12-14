# Scattered-topic gate — RUG-152

The assistant loop answered **2 of 5** known scattered questions, compared with
**0 of 5** from one recall and **5 of 5** with the right engrams. It found every
needed engram for the two questions it passed; each failed repeat missed at
least one. Ordinary additional retrieval already removes the need for a dream
on two of these questions. The remaining three show a retrieval gap under this
fixed budget, not proof that a dream is necessary. The blind comparison should
decide whether this pattern generalises before anything is built.

This measures whether ordinary retrieval can remove the need for an additive
overview dream. No dream was built, and these five familiar questions are
reported results, not an acceptance target. No blind files were inspected.

## Fixed comparison

All 20 known scenarios and their 79 engrams were loaded with the frozen world
in `reef_dream_a`, under the app role and normal row security. Search used
current local product defaults: priming/spreading and file text off, embeddings
on; the combined memory stayed below the 1,000-engram reranker threshold.
These flags are recorded, not claimed to match every production deployment. Only s0-04,
s0-08, s0-12, s0-16 and s0-20 were asked. Every condition has three independent
answers from the existing Codex `gpt-6.2-sol` hook and unchanged fact judge.

- **a:** one real default five-result recall with the question, current fields
  intact, then the existing answer prompt.
- **b:** automatically call the real `load_index`, then let the model choose
  its own recall questions, optional space and open refs. Budget: four recalls
  of five hits, four opens of up to five refs, eight action turns and 80,000
  delivered tool-text characters including the index. An oversized response
  is saved but withheld whole; the next round must answer. Refused actions
  spend a turn. The model may finish before spending its budget.
- **c:** complete bodies of all labelled right engrams, through the unchanged
  oracle answer prompt.

The [protocol](../../eval/dream/headroom/PROTOCOL.md) contains the literal loop
instruction, frozen before the first measurement. It gives no hint that facts
are scattered. b receives the real MCP descriptions, schemas, protocol, persona,
index and responses. The harness executes real in-process MCP calls; it resends
the conversation through the Codex hook each round. This is not a native Codex
session with tools. Product search history is preserved with a separate stable
session id per repeat. Neither this adapter nor its budgets change product code.

“Seen” means a right engram supplied a delivered passage or body. An index title
alone does not count. “Full” means its whole body or a complete recall passage
was supplied. A seen partial passage can still omit the required fact. Counts
are unique refs, not repeated appearances. Character counts count tool text
once, not repeated model input, schemas or tokens.

## Results

| Question | Needed engrams | a passes /3 | b passes /3 | c passes /3 | a needed in five | b needed seen, repeats 1/2/3 |
|---|---:|---:|---:|---:|---:|---|
| s0-04 | 6 | 0 | 0 | 3 | 0 | 2 / 3 / 2 |
| s0-08 | 4 | 0 | 0 | 3 | 1 | 3 / 2 / 2 |
| s0-12 | 4 | 0 | 0 | 3 | 1 | 1 / 2 / 2 |
| s0-16 | 6 | 0 | 3 | 3 | 3 | 6 / 6 / 6 |
| s0-20 | 4 | 0 | 3 | 3 | 2 | 4 / 4 / 4 |

All needed refs counted as seen in this run were seen **in full**, so the full-body coverage numbers equal the seen numbers. The a counts were identical in all three repeats.

| Question | b recalls, repeats 1/2/3 | b opens, repeats 1/2/3 | b tool-text characters, repeats 1/2/3 |
|---|---|---|---|
| s0-04 | 4 / 4 / 4 | 2 / 1 / 1 | 55,041 / 48,101 / 61,646 |
| s0-08 | 4 / 4 / 3 | 2 / 1 / 1 | 53,301 / 48,149 / 41,504 |
| s0-12 | 4 / 4 / 4 | 0 / 0 / 0 | 38,668 / 36,573 / 38,758 |
| s0-16 | 3 / 3 / 3 | 1 / 1 / 0 | 39,870 / 40,622 / 33,752 |
| s0-20 | 3 / 4 / 3 | 0 / 0 / 0 | 35,374 / 39,165 / 34,114 |

| Needed-engram band | Questions | a majority passes | b majority passes | c majority passes |
|---|---:|---:|---:|---:|
| 3–4 | 3 | 0/3 | 1/3 | 3/3 |
| 5–7 | 2 | 0/2 | 1/2 | 2/2 |
| 8–10 | 0 | Not measured | Not measured | Not measured |
| all | 5 | 0/5 | 2/5 | 5/5 |

No questions fell outside these bands. A majority requires at least two passes in three.

| Condition | Mean tool-text characters | Maximum | Mean recalls | Mean opens |
|---|---:|---:|---:|---:|
| a | 5,545 | 8,412 | 1.00 | 0.00 |
| b | 42,976 | 61,646 | 3.60 | 0.67 |
| c | 2,595 | 4,147 | 0.00 | 1.00 |

The loop used 54 recalls and 10 opens across 15 answers, plus 15 initial index calls. No reply was withheld for the character budget; no repeat reached the eight-action-turn bound. Nine repeats used all four allowed recalls. Oracle opens are context preparation, not assistant choices.

The failed loop answers were incomplete lists: s0-04 omitted loans, s0-08 omitted race registrations, and s0-12 omitted proposed family outings. Their judge failures were missing required facts, not forbidden old/distractor values. Every failed repeat lacked at least one right engram; every successful repeat saw all of them. The 15/15 oracle answers passed. This supports a finding problem under this loop policy, rather than a failure to combine the supplied facts. It does not show that an overview dream is the only fix.

Artifacts: `eval/dream/results/rug152-known-2026-12-14/` (ignored by git). The folder contains unchanged source snapshots, import-actor mapping, product tool definitions, every action/request/reply, per-fact verdicts, memory hashes and `comparison.json`. No scenarios were broken and no measurement bug was fixed after model calls began. A full cached resume completed with all saved replies unchanged and no new model responses (still 140 model journals). The task-owned Ollama service was stopped afterwards.

The unchanged judge passed its original gate: **10/10 correct answers passed,
10/10 wrong answers failed, 10/10 vague answers failed**. The new bilingual
scattered checks also passed: **6/6 complete paraphrases passed; 6/6 missing-list,
6/6 distractor and 6/6 outdated-value answers failed**. The six cases split
three English/three Dutch and use new fictional material, independent of the
scenario outcomes. Calibration used 16 model requests before any condition
answers. Its inputs and per-fact reasons are in `calibration/`.

The run made **140 model requests** with **zero retries**: 16 calibration,
20 for a, 84 for b, and 20 for c (condition counts include five judge calls
each). There were 45 final answers in total. Calibration took **4m 01s**;
condition measurement took **8m 22s** with three independent repeats in parallel;
combined elapsed time was **12m 23s**. Initial memory loading/embedding took
another 28 seconds from fixture creation to its ready marker.

For **20 questions**, the same observed call mix projects to **512 requests**
and roughly **37.5 minutes plus loading**. That is an estimate, not a measured
20-question result: longer searches, larger bodies and the untested 8–10 band
may take longer. The fixed all-condition range is **256–736 requests**, including
16 calibration calls, three repeats and one judge call per question/condition.
No token count or dollar price is inferred from character counts.

## Run the blind files

Prerequisites: repository virtual environment; Codex sign-in for the existing
hook; one dedicated `reef_dream_b` or `reef_dream_c` database on localhost:5433,
owned by app role `reef`, with vector extension. No production or superuser
access. Local Ollama was started with `ollama serve`, its `TMPDIR` pointing to
`eval/dream/build/rug152/scratch`; the already-installed `embeddinggemma:300m`
model supplied product embeddings. Repeat that startup locally; install that
model first if absent. No Reef worker was started for the memory.

```sh
REEF_EMBEDDING_URL=http://127.0.0.1:11434 UV_FROZEN=1 \
  .venv/bin/python scripts/eval/dream_scattered.py \
  --database reef_dream_b --scenarios <file> --condition all \
  --output eval/dream/results/scattered-blind-one
```

Use `a`, `b` or `c` instead of `all` to measure one condition. Resume with the
same command and folder. Add `--also-load <second-file>` to load both files as
one memory but ask only the first file's questions. To ask the second file on
that same memory, use `--scenarios <second-file> --also-load <first-file>
--reuse-memory eval/dream/results/scattered-blind-one` and a new output folder.
Full commands and refusal/retry rules are in [the eval README](../../eval/dream/README.md).

Arbitrary non-owner author labels are retained in the source artifacts. Shared
imports map to one fictional member; private imports use the owner, because
members cannot write another person's private space. This gate therefore does
not test author attribution. It never grants extra private-space access. Every
mapping is recorded. Source bodies, dates and truth criteria remain unchanged.

The loader namespaces file object keys per copied world, leaving old copies
alone. It refuses lexical-only fallback. At the product's reranker threshold
it stops and reports the missing verified local reranker, rather than changing
settings. Completed outputs are not rerun; an ambiguous interruption needs
explicit `--retry-incomplete` and must be reported.

## What an additive overview could reuse

Job 5 (“write what loads first”) is a design, not an implemented planner. It
could not be reused as a working overview generator. The existing budgeted
index is separate; an overview does not automatically become a main engram.
Topic pages that link sources also appear in the proposed job 4.

`dreams.PlannedAction`/`apply` already support `create` and `link`, with `DreamReader`
reads, same-owned-space scope, version guards and action caps. They can create
an additional engram and journal its source ids without rewriting originals.
The journal stores ids/versions/reason codes; revisions hold text. Existing
web/assistant undo walks actions backwards, removes a newly created engram
when safe, and refuses to overwrite subsequent human changes. Existing link
undo handles link state. These primitives do not prove that a new summary is
complete or true: the existing fact-loss check is for rewrites, not proof of a
new overview’s claims; overview selection and semantic checks still need design.

`replaces` already moves replaced results behind current ones and may insert
the replacement into recall. It is not a harmless topic link: using it from an
overview to its sources could hide source hits. An additive overview should
not claim to supersede its evidence merely because it gathers it; that is an
open product choice, not implemented here.

The current dream-model evaluation requires local environment variable
`REEF_DREAM_GEMINI_API_KEY` for paid Gemini access, plus its existing local DB,
embedding and Codex judge prerequisites. This gate uses Codex only and neither
reads nor requires that key.

## Checks and limits

`JUST_DOTENV_LOAD=false just test-py tests/test_dream_scattered.py tests/test_dream_openai.py tests/test_recall_long_eval.py tests/test_eval_world.py`:
**307 passed in 41.74s**. Tests use fake model calls, cover the live MCP payload
and inaccessible-space reply, budget exhaustion, cache reuse, source-label
isolation, arbitrary author mapping, and independent world file namespaces.
The shared test lock was held while test scratch went under the worktree.
An initial test command named a nonexistent file (no tests ran); the first
corrected run found one new test using nonexistent fixtures. After correcting
that test setup, all four whole files passed.

`JUST_DOTENV_LOAD=false just lint`: **All checks passed; 408 files already
formatted**. Product code, scenario source files and fact judge are unchanged.
The Codex hook adds an optional data-boundary suffix for action selection and
passes `TMPDIR`; its default answer/judge instructions remain unchanged.

No Linear changes, production access, blind-set access, source-scenario edits,
protocol retuning, dream implementation or merge. No files were placed in
`/tmp`; model scratch and measurement artifacts are under the worktree.
