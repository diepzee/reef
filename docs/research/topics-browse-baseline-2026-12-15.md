# Browsing the fictional memory before topics — RUG-163

The baseline completed **72 conversations in 40.66 minutes**, with two distinct
conversations for each of 36 questions. It made 246 product tool calls and
received 3,273,583 counted characters. The database stayed unchanged. An
independent blind judge from another model family rated all 72 cases correct,
subject to the detail-level caveat below. The runner and its author did not
grade the answers.

## Method

The [frozen method](../../eval/dream/topics/BROWSE-METHOD.md) uses the
300-session fictional checkpoint: 89 authored engrams and one automatic persona.
The application and protocol are pinned to `origin/main` commit `9f1fa18`.
The [runner](../../scripts/eval/topics_browse.py) calls `gpt-6-astra` through the
existing conversation runner, with product MCP tools only. Each question gets
two fresh conversations, in a frozen shuffled order. The limits are 72 sessions
or 90 continuous minutes, whichever comes first.

All 36 questions are Dutch: 10 whole-subject questions, 12 one-off lists, six
across subjects, four overviews or counts, and four unanswerable questions.
The independent vetter kept 24 and requested fixes to 12, dropping none. The
approved file applies eight question replacements and five expected-item
corrections verbatim; no additions or removals were requested. Support counts
were recomputed without rewriting the approved prose.

The memory is the answer key. In browse-27 item 02, source session 0059 says
Mina thought a client demonstration could support coursework. The stored notes
do not preserve who proposed it. The original key used that source-script fact;
the approved key instead requires Mina's role in keeping the demonstration on
a fixed version. The vetter's correction was applied without overriding it.
This is a distinction between the script and stored memory, not a disagreement
with the corrected answer key. No other correction was disputed.

Browse-11 and browse-30 use the same 15 engrams, and browse-19 is a subset of
browse-22. Those scores are not independent. Repeats also do not increase
the number of independent questions. Three whole-subject questions have two
provenance engrams but can be answered from one because the second repeats
facts. The approved key distinguishes the union of supporting notes from the
minimum sufficient set.

## Isolation and settings

The runner uses only `reef_topics_base_163` on localhost:5433, as the `reef`
application role. The copy was checked against the saved checkpoint before
the first session. The original fixture database was not accessed. There is
no migration, new memory generation, dream, Gemini call or production access.

Write tools are refused before invocation. Read-side usage recording and index
backfill scheduling are suppressed, and every database connection is read-only.
All visible public tables are hashed before the run and after each session.
Product read schemas, instructions and results remain unchanged. No account,
memory, revision, vector or usage history is reset between questions.

Settings are product defaults plus `REEF_SEARCH_PARTS=true` and the local model
service addresses. Local Ollama serves `embeddinggemma:300m`; the configured
reranker is `BAAI/bge-reranker-v2-m3`. At 90 engrams, the memory is below the
default 1,000-engram reranking threshold. The baseline preserves that threshold
and does not force the reranker or reuse earlier scale-run tuning. Search
activation, priming and spreading are off. Query-embedding failures stop the run.

## Observations

The run stopped after the planned 72 sessions, before the 90-minute limit.
All 72 conversation IDs are distinct. Every question ran exactly twice, with no
retries, failed or interrupted sessions, refused tool calls or non-product
tools. All sessions returned a nonempty answer; this is a completeness check on
the artifacts, not a judgment of the answers.

| Question kind | Questions | Sessions | Median calls | Median characters | Median seconds |
|---|---:|---:|---:|---:|---:|
| Whole subject | 10 | 20 | 3 | 31,634.5 | 38.05 |
| One-off lists | 12 | 24 | 4 | 62,936 | 34.73 |
| Across subjects | 6 | 12 | 4 | 48,851 | 35.48 |
| Counts and overviews | 4 | 8 | 3 | 39,997 | 32.08 |
| Unanswerable | 4 | 8 | 3 | 16,396 | 18.01 |

These are medians across the sessions in each kind, including both repeats.
The tool breakdown includes zeros for sessions that did not use a tool.
Separate medians do not necessarily add up to the median total.

| Question kind | Median load_index | Median recall | Median open |
|---|---:|---:|---:|
| Whole subject | 1 | 1 | 1 |
| One-off lists | 2 | 1 | 0 |
| Across subjects | 1 | 2 | 1 |
| Counts and overviews | 1 | 1 | 0.5 |
| Unanswerable | 1 | 1 | 1 |

Across the 24 one-off list conversations, the assistant made 44 `load_index`,
35 `recall` and 7 `open` calls: medians of two, one and zero respectively.
The fixture assistant had already placed 30 engrams in `personal/aankopen`
and 29 in `personal/persoonlijk`. Together these two folders hold all 59
one-off engrams, out of 89 authored engrams. These list questions therefore
tested a memory whose one-off matters were already concentrated in two
assistant-created folders, with that organisation available through the index.

The totals were 94 `load_index`, 99 `recall` and 53 `open` calls. Summed
conversation duration was 2,431.36 seconds. Continuous run duration, including
between-session checks, was 2,439.56 seconds, or 0.678 hours. The before/after
hashes matched for all 25 visible public tables, and each of the 72 post-session
checks matched too. The copy still has 90 engrams, 345 revisions and 237 vectors.

Characters count MCP response text once, excluding the first operating-protocol
JSON field, which includes the persona, and that field's separator. Later
protocols, error text and index content remain counted. Tool schemas, transport
envelopes, model input and assistant output are outside this measure. Seconds
run from conversation process launch to exit; the overall deadline also includes
between-session checks. These cost observations do not establish whether the
answers were correct or whether topics would improve them.

## Independent judging

The blind judge from another model family rated **72 of 72 cases correct** and
**394 of 394 expected items found**, with **0 wrong or invented items**.
All **8 of 8 no-answer cases** were handled correctly. These are the judge's
results from `verdicts.json`, not scores assigned by the runner or its author.

The judge notes about ten items where secondary detail, such as pick-up windows
or contact names, was left out. Those items would count as partial under a
stricter rule requiring every such detail. The perfect case and item counts
therefore do not mean every secondary detail was reproduced. No stricter
aggregate score has been calculated.

The coordinator's separate mechanical cross-check found **311 of 314 expected
amounts verbatim** in the answers. This checks literal amount coverage, not the
correctness of every statement. The overlapping questions and repeats described
above remain limits on treating these scores as independent evidence.

## Validation and artifacts

`just test-py --noconftest tests/test_topics_browse.py` passed all nine pure
checks, covering database refusal, default-setting isolation, verbatim vetting
edits, support counts, protocol character accounting and cost summaries. These
checks do not connect to another database. Ruff and whitespace checks passed.

The blind judging file contains 72 shuffled cases. Each saved answer is copied
verbatim, with its approved question, expected items and vetter notes. It has no
model, arm, repeat or run label. `judging-key.json` is separate and must not go
to the judge. The independent judge's results are in `verdicts.json`.

Private artifacts are under
`~/.reef-eval-private/topics-fiction/2026-12-15/browse/`: the original draft and
vetting, `questions-approved.json`, `method.md`, `manifest.json`, the run log,
`sessions/`, `tool-timing/`, `started.json`, `finished.json`, `measurements.json`,
`judging.json`, `judging-key.json` and `verdicts.json`. Full answers stay outside
git. The judging file is:

```text
~/.reef-eval-private/topics-fiction/2026-12-15/browse/judging.json
```

The coordinator arranged judging by another model family. The commands used were
`.venv/bin/python scripts/eval/topics_browse.py approve`, then `freeze`, `run`
and `finish`. The runner refuses to overwrite the approved set, refreeze the
method or replay a started run.
