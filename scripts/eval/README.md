# Retrieval benchmark

This measures how often search finds the engram that holds the answer. No
change to search should ship without running it.

## Run it

```bash
just eval-download     # once: 277 MB, checked against a known hash
just eval-seed         # loads 100 questions' sessions, about 4,500 engrams
just eval              # asks the questions in every search mode
```

`just eval-seed all` and `just eval all` use all 470 answerable questions.
That is about 19,000 engrams.

**Local only.** The scripts stop if the database is not on this machine, or
if any `RAILWAY_` variable is set, or if anybody has signed in to that
database. The benchmark must never reach
production: it creates a person nobody invited and thousands of engrams of
other people's chats.

## What it measures

The data is LongMemEval-S. Each question comes with the chat sessions that
hold its answer and about forty that do not. Every session becomes an engram of
one dedicated person, `eval@reef.local`, written through the same code an
assistant uses.

For each question the harness searches and looks at the engrams returned.

| Column | Meaning |
|---|---|
| `any@5` | An engram with the answer is in the first five results |
| `all@5` | Every engram needed for the answer is in the first five |
| `MRR` | How high the first right engram ranks. 1.0 means always first |

It does not ask a model to answer. It checks retrieval only.

## Two differences from the published benchmark

- **All sessions are loaded into one memory.** The benchmark gives each
  question its own small haystack. Reef has one memory per person, so the
  sessions of all chosen questions are searched together. That is harder.
  Do not compare these numbers with published ones. Compare them with each
  other.
- **Session dates are not stored.** The benchmark gives the same session
  different dates under different questions. The date is in the page title
  only.

## Search modes

| Mode | What it does |
|---|---|
| `lexical` | Search as it ships: the question as typed |
| `lexical-any` | The same search, with the question rewritten so its words are alternatives |
| `hybrid` | Words and meaning together, as search ships once a reef has an embedding service |
| `rerank` | `hybrid`, then the first results read again by a reranker, as search ships once a reef has both services |
| `recall` | The `recall` method an assistant calls, with whichever services this machine has. It must find as often as `hybrid`, or as `rerank` with a reranker |

`hybrid` needs a local embedding service and the eval person's vectors:

```bash
ollama pull embeddinggemma:300m
export REEF_EMBEDDING_URL=http://127.0.0.1:11434
just worker            # embeds the engrams; lift REEF_EMBEDDING_DAILY_CAP for the benchmark
just eval-private
```

Without them `hybrid` scores the same as `lexical`, because that is how
search behaves without a service. The run stops if the address is not on
this machine.

`rerank` also needs a reranker. `scripts/eval/rerank_server.py` serves the
measured model on this machine:

```bash
uv run --with sentence-transformers python scripts/eval/rerank_server.py
export REEF_RERANK_URL=http://127.0.0.1:8787
REEF_RERANK_SECONDS=60 just eval-private
```

A long time limit keeps a slow laptop from turning the measurement into
one of the time limit.

New modes are added to `MODES` in `evalkit.py`.

## Results

100 questions, 4,546 engrams, first five results.

| Date | Mode | any@5 | all@5 | MRR | What changed |
|---|---|---|---|---|---|
| 18 Nov 2026 | `lexical` | 24.0% | 10.0% | 0.195 | First measurement. An engram had to hold every word |
| 18 Nov 2026 | `lexical` | 53.0% | 24.0% | 0.437 | Any word may match, full matches first, rank scaled by engram length |

**53.0% is the line that embeddings have to beat.**
The report on what moved the score from 24.0% to 53.0% is in
[`docs/eval/2026-11-18-keyword-search.md`](../../docs/eval/2026-11-18-keyword-search.md).

By question type, `any@5`, for the current search:

| Type | Questions | `lexical` |
|---|---|---|
| knowledge-update | 15 | 73.3% |
| multi-session | 26 | 50.0% |
| single-session-assistant | 12 | 75.0% |
| single-session-preference | 6 | 0.0% |
| single-session-user | 14 | 42.9% |
| temporal-reasoning | 27 | 51.8% |

Preference questions share no words with the engram that answers them. No
keyword search finds them.

All 470 questions, 18,239 engrams, first five results, through the product
code with EmbeddingGemma 300m on a local Ollama.

| Date | Mode | any@5 | all@5 | MRR | Per search |
|---|---|---|---|---|---|
| 19 Nov 2026 | `lexical` | 37.5% | 18.7% | 0.262 | 0.25 s |
| 19 Nov 2026 | `hybrid` | 46.8% | 25.1% | 0.333 | 0.60 s |
| 19 Nov 2026 | `rerank` | 56.8% | 33.8% | 0.424 | 2.66 s |

`rerank` used `BAAI/bge-reranker-v2-m3` through `rerank_server.py` on an M4
Pro's graphics chip, 15 candidates, 2 passages each. Its time is the whole
search. On a server without a graphics chip it will be slower; measure it
there before relying on the default time limit of 3 seconds.

Add a row to the table whenever a change to search moves the numbers.

## Experiments: embeddings and a reranker

Two offline scripts measure what is not built yet. Neither is part of the
product. Both send text to models on this machine and nowhere else.

```bash
ollama pull embeddinggemma:300m
uv run --with numpy python scripts/eval/experiment_embed.py \
    --set benchmark --model gemma --sections --questions 500
uv run --with numpy --with sentence-transformers python \
    scripts/eval/experiment_rerank.py --set benchmark --questions 500 \
    --reranker bge-m3 --candidates 15 --passages 2
```

All 470 questions, 18,239 engrams, first five results, 18 Nov 2026.
Embeddings are EmbeddingGemma 300m. The reranker is
`BAAI/bge-reranker-v2-m3`. Times are from an M4 Pro.

| Search | any@5 | all@5 | MRR | Seconds per question |
|---|---|---|---|---|
| Keyword, as it ships | 37.5% | 18.7% | 0.271 | |
| Embeddings alone | 44.9% | | | |
| Hybrid, embeddings weighted 3 | 47.4% | 26.2% | 0.340 | |
| Hybrid, reranker reads 15 engrams, 1 passage each | 51.3% | 29.1% | 0.373 | 0.90 |
| Hybrid, reranker reads 15 engrams, 2 passages each | 54.0% | 31.5% | 0.405 | 1.74 |
| Hybrid, reranker reads 30 engrams, 1 passage each | 51.1% | 30.0% | 0.380 | 1.75 |
| Hybrid, reranker reads 30 engrams, 2 passages each | 55.5% | 34.0% | 0.420 | 3.6 |
| Hybrid, reranker reads 50 engrams, 2 passages each | 55.3% | 34.9% | 0.420 | 5.48 |

- Search as built weighs embeddings 2, not 3, and cuts engrams by heading.
  Its own numbers are under Results above.
- A second passage per engram is worth about 4 points. More engrams are not.
- The small reranker `mmarco-mMiniLMv2-L12-H384-v1` scored 48.3% and is not
  worth having.
- The fusion weight was chosen on these same questions, so the hybrid
  numbers are a little flattering.
- Speed on a server without a graphics card is not measured.

## The slice in the test suite

`tests/fixtures/longmemeval_slice.json` holds 24 questions with their
evidence and two other sessions each. `tests/test_eval_harness.py` loads it
and fails when a search mode scores below its floor. The slice is small and
easy on purpose. It catches a regression. It does not measure quality.

Rebuild it with `python scripts/eval/seed.py --write-slice tests/fixtures/longmemeval_slice.json`.

## A test account

`just test-account` creates `test@reef.local` in the local database and
loads the slice into it: 80 made-up conversations, nothing personal, no
download. Open it with `just dev test@reef.local`.

The questions and their expected engrams are in
`tests/fixtures/longmemeval_slice.json`, so you know what a search should
find.

## The private set

Questions about your own engrams. It tests what the benchmark cannot: Dutch,
real engram style, and the questions you actually ask.

`scripts/eval/private/` is ignored by git. Your engrams and the questions
about them are personal data and must not be committed.

1. On the site, export your engrams as JSON. Save the file as
   `scripts/eval/private/export.json`.
2. Load it: `just eval-private-seed`. The engrams go to a second local person,
   `private-eval@reef.local`, apart from the benchmark.
3. Write `scripts/eval/private/questions.json`: a list of entries like
   `{"id": "1", "kind": "dutch", "text": "...", "expected": ["personal/notes/x.md"]}`.
   A path is the space's alias, a slash, and the engram's path.
4. Run it: `just eval-private`.

The export holds only what you can see yourself. Nothing is read from the
production database, and nobody else's private engrams come along. To load a
newer export, recreate the local database first.

## Priming and spreading

`tests/fixtures/recall_sets.json` uses the made-up test account. It has three
sets: 11 linked questions, 10 follow-up pairs, and 5 changes of subject. Every
counted question names its answer, and a test finds that answer in the
made-up engram.
Each linked question names the bridge in `via`. In a pair, the first question
supplies context; only the second counts in its named set. Both still count
in the overall totals.

Use a local account loaded with the current test-account fixture and wait
for its engrams to be embedded. Search by words and meaning is required to
judge these sets: a follow-up may have no useful words in common with its
answer. Keep the account and model unchanged between runs.

From the repository root, with your local database selected and a local
embedding service running:

```bash
export REEF_EMBEDDING_URL=http://127.0.0.1:11434
uv run --frozen python scripts/measure_recall.py \
  --email YOUR_LOCAL_TEST_ACCOUNT --file-text off \
  --priming off --spreading off < tests/fixtures/recall_sets.json

uv run --frozen python scripts/measure_recall.py \
  --email YOUR_LOCAL_TEST_ACCOUNT --file-text off \
  --priming on --priming-lift 0.3 --spreading off \
  < tests/fixtures/recall_sets.json

uv run --frozen python scripts/measure_recall.py \
  --email YOUR_LOCAL_TEST_ACCOUNT --file-text off \
  --priming off --spreading on --spreading-lift 0.3 \
  < tests/fixtures/recall_sets.json
```

Repeat each mechanism at lifts 0.5 and 1.0, then try both together. The flags
apply only to that process. Session items pass earlier result ids directly;
they need neither an MCP session nor the search log. The output holds counts
and median search time, overall and per named set. Resolving result ids for
the next turn is outside the search timer. No question, reference or passage
is printed.

Counts include `found_at_1` as well as `found_at_5`. Named sets split session
turns under `turns`, keyed by position: use `sets.follow_up.turns["2"]` to
judge priming without mixing in the opening question. Each hit count means
at least one expected item was returned, not that all required items were.
See `docs/plans/2026-11-30-world-recall-measurement.md` for the eval-world
matrix and the remaining production-loading work.

A mechanism passes when its own set gains at least two answers in the first
five, and no other set loses any. Check both public sets, both private sets,
the existing 40 engram and 20 file questions, and the benchmark slice in CI.
Changes of subject must lose none. Both mechanisms together may add at most
20 ms to median recall time. CI checks the stage with made vectors and
links; it does not judge these sets' scores without an embedding service.

A mechanism that fails stays off and is reported. If it still fails after
one round of tuning the lift, the design calls for its removal. The private
sets, measured results and the decision to switch on belong to the follow-up
work, RUG-38. Put only numbers from private sets in the report.

Measured on the eval world on 30 November 2026 instead of these sets:
neither mechanism gained an answer at any lift. The numbers are in
`docs/eval/2026-11-30-priming-spreading-world.md`; both stay off (RUG-38).
The table below was left for these older sets and stays empty.

| Priming | Spreading | Linked @5 | Follow-up @5 | Subject changes @5 | Median ms | Losses on other sets |
|---|---|---|---|---|---|---|
| off | off | | | | | |
| 0.3 | off | | | | | |
| 0.5 | off | | | | | |
| 1.0 | off | | | | | |
| off | 0.3 | | | | | |
| off | 0.5 | | | | | |
| off | 1.0 | | | | | |
| 0.3 | 0.3 | | | | | |

## How the two rankings are merged

`scripts/eval/world_fusion.py` measures the eval world under other merge
settings (`rrf_k`, `fusion_depth`, `semantic_weight`), with words alone and
with meaning alone. It reads the exported recall sets on stdin, changes
settings for its own process only, logs no search and prints numbers only.
`--depth 50` shows how far down a missed answer stands. The run of
1 December 2026 is in `docs/eval/2026-12-01-fusion-eval-world.md`.

## Source and licence

LongMemEval, Wu et al., 2024, cleaned release, MIT licence.
<https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned>
