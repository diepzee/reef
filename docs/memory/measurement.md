# Measuring the memory

**Status:** live tools. The eval world is the yardstick for the memory
engine since 30 November 2026 (RUG-102).

## What it is for

Every memory change goes on for everyone only after it passes a measured
gate. These are the sets and scripts that measure it. Each answers a
different question, so a change usually needs more than one.

| Set | What it shows | Where it runs | Ticket |
|---|---|---|---|
| Public benchmark | Retrieval at scale, on chat sessions | Local only | RUG-34 |
| Private set | Retrieval on real engrams and files, in Dutch and English | Local, or production through the app's role | RUG-34, RUG-60 |
| Eval world | Every kind of question, with known answers | Production test account, or local | RUG-102 |
| Dream world | What a dream fixes or breaks, against known defects | Dedicated local database | RUG-28 |
| Search log totals | Misses in real use | Production, totals only | RUG-89 |
| Test conversations | Whether an assistant picks the right tools and answers right | Local and production test account | RUG-63, RUG-66 |

## The public benchmark (`scripts/eval/`)

- LongMemEval-S: chat sessions become engrams of a local person,
  `eval@reef.local`. 100 questions (about 4,500 engrams) by default; 470
  questions (about 19,000 engrams) with `all`.
- Measures `any@5`, `all@5` and MRR, in every search mode. It checks
  retrieval only; no model answers.
- `just eval-download`, `just eval-seed`, `just eval`. The scripts refuse a
  non-local database, any `RAILWAY_` variable, or a database anyone signed
  in to.
- A **24-question slice** runs in CI (`tests/test_eval_harness.py`) with a
  floor for word search. CI has no embedding service, so search by meaning
  has no floor there.

## The private set

- Questions about one real person's engrams and files: 40 engram questions
  and 20 file questions. Kept in `~/.reef-eval-private`, never in git, a
  ticket or a PR. Reports carry numbers only.
- Locally: `just eval-private-seed`, `just eval-private`
  (`scripts/eval/private/`, ignored by git).
- In production: `scripts/measure_recall.py --email … --file-text on|off`
  inside `reef-app`, with the questions piped from the local machine on
  stdin so they never touch the container's disk (runbook, "Reading
  files"). It logs no search and prints counts and the median time.

## The eval world (`eval/world/`)

- **One made-up household**, frozen on 30 November 2026: 250 engrams in
  two spaces (`personal` and the shared `gezin`), 18 stored files, 1,279
  facts, 305 questions in 12 families (plain, paraphrase, follow-up,
  change of subject, cross-language, identifier, code, linked, replaced,
  updated, two engrams, file). The code family (21) was added on
  2 December; before that there were 284 questions. Nothing real.
- **Built facts first:** facts, then engrams written from facts, then
  questions from facts, so every answer is known by construction.
- **Two models from two providers** (Claude Opus 5.5 and OpenAI GPT-6.2
  Sol): what one writes, the other reviews. Rulings by the owner are in
  `eval/world/reviews/RULINGS.md`.
- **Machine checks first:** `scripts/eval/world.py validate` checks every
  (M) line of [`eval/world/ACCEPTANCE.md`](../../eval/world/ACCEPTANCE.md).
- **Loading and measuring:** `world.py export`, `world_load.py` (into the
  production test account, with the owner's approval, or a local one),
  `world_measure.py` (process-only settings, recall sets on stdin, no
  logging), `world_fusion.py` (merge variants).
- Account choices must be at Reef defaults before measuring
  (`memory_settings.require_defaults`).

## The dream world (`eval/dream/`)

- Copies of the eval world with **planted, known defects**, one copy per
  job (`clean`, `time`, `contradictions`, `duplicates`, `disorder`,
  `index`), built by `scripts/eval/dream_world.py build`. The dream gets
  only `export.json` and the date; the answer key stays out of its memory.
- A later "today": 15 March 2027.
- `scripts/eval/dream_run.py` runs the real job on a dedicated local
  database (`reef_dream_<run>`), and writes before, after, second, tenth
  and undo states, costs, and the inputs for the judge.
- **Independent judging:** OpenAI Codex `gpt-6.2-sol`
  (`scripts/eval/dream_openai.py`), a different provider from the Google
  dreamer. The answerer gets only the question, the date and Reef's first
  five recall passages (ruling 4).
- Bars: [`eval/dream/ACCEPTANCE.md`](../../eval/dream/ACCEPTANCE.md).
  Rulings: [`eval/dream/RULINGS.md`](../../eval/dream/RULINGS.md).

## Test conversations

Scripted conversations played through a real assistant (a Codex worker)
against a made-up account, `conversations@reef.local` locally and a
flagged test account in production. They show whether an assistant picks
the right tools and gives the right answer. Runs that fail for reasons
outside Reef (a sign-in that ran out, a model timeout) count as invalid,
not failed. Runbook: "Test conversations". Spec:
[`2026-11-22-test-conversations-design.md`](../specs/2026-11-22-test-conversations-design.md).

The design asked for the same scripts under several models; it runs with
one model today.

## Other scripts

| Script | What it prints |
|---|---|
| `scripts/search_totals.py` (`just search-totals`) | Searches and misses across people, whole days |
| `scripts/call_totals.py` (`just call-totals`) | Calls per tool and outcome across people |
| `scripts/file_report.py` | A person's files and pages per kind; scan timing; can queue reading |
| `scripts/measure_context.py` | Size of the `load_index` answer |
| `scripts/eval/dream_time_selection.py` | Job 1 candidates and an offline cost estimate, from the fixture only |
| `scripts/eval/experiment_embed.py`, `experiment_rerank.py` | The November model comparisons |

## Headline numbers

| Date | Set | Result |
|---|---|---|
| 19 Nov 2026 | Benchmark, 470 | Words 37.5%, + meaning 46.8%, + reranker 56.8% in the first five |
| 19 Nov 2026 | Private set, local | Words 80%, + meaning 100% |
| 25 Nov 2026 | Private set, production, reading on | Engrams 37 of 40, files 18 of 20, answer in passage 14 of 20 |
| 30 Nov 2026 | Eval world, 284 | 244 in the first five; priming and spreading change nothing |
| 2 Dec 2026 | Eval world, 305, `rrf_k` 10 | 282 in the first five |
| 8 Dec 2026 | Dream world, job 1 | Repair 64%, correct 50%, 18 of 18 answers before and after |
| 8 Dec 2026 | Dream world, job 2 headroom | 4 of 20 (target 6) |
| 8 Dec 2026 | Scan questions, phase 2 | 9 of 12 test the gap (bar 80%) |

Details are on each part's page.

## Known limits

- One made-up household is narrow. Some families are small (8 linked
  questions; 26 follow-up second turns).
- The benchmark is chat sessions: no links, no files, no follow-ups.
- The private set is one person's memory.
- The search log has too little traffic for its totals to steer search.

## Links

- [`eval/world/README.md`](../../eval/world/README.md),
  [`eval/dream/README.md`](../../eval/dream/README.md),
  [`scripts/eval/README.md`](../../scripts/eval/README.md),
  [`docs/eval/`](../eval/).
- PRs: #130, #132, #134, #155, #207, #210, #213, #219, #227.
