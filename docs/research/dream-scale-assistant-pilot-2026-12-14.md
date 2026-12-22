# RUG-156: two pilots written by the actual assistant

**The real assistant produces revisions and topic documents, but this is
still not a long-document calibration.** Forty sessions produced 23 engrams
in the many-notes profile and 21 in the living-documents profile, including
one automatic persona stub each. Their longest bodies are 1,872 and 2,528
characters; neither has a body above 6,000. The living profile keeps much
of its long material in files. I would review richer person-supplied material
before authorising a large run, without telling the assistant how to file it.

14 December 2026. This is a second pilot, not a replacement of the first
pilot's results. No dream or large memory was generated. The person inputs
and comparison rules were frozen before the first assistant call in
`eval/dream/scale/ASSISTANT-PROTOCOL.md`.

## Method and limits

The existing conversation runner's `gpt-6-astra` assistant used the actual
Reef MCP descriptions, operating protocol and tools. Each profile has its
own fictional principal: many-notes in `reef_dream_c`, living-documents in
`reef_dream_b`, both on localhost:5433. Forty fresh conversations each retain
the profile's memory. The 114 original life episodes become forty dated
sessions, with the same primary assertions available in both profiles.

The many-notes person gives short updates. The living-documents person also
gives narrative context, pastes their cumulative dated notebook every fifth
session, and supplies two Markdown files every second session. This is a
comparison of inputs and recording habits, not an isolated causal experiment:
the living profile has more detail and more repeated exposure. No instruction
tells the assistant how to file, tag, link, consolidate or size an engram.
The assistant never sees the ledger ids, development questions or future events.

Person-supplied files use the product attachment write, text-extraction and
embedding paths. An eval-only disk object store replaces remote storage.
File reading and changed embeddings complete between tool calls; this avoids
measuring an accidental background-worker backlog, but is faster readiness
than an asynchronous deployment may provide. Reads and writes use the
fictional session date, including the activation clock. No product code changes.

The source review happens after writing and before retrieval. Literal spans
support ledger facts in context, including paraphrases; number matches alone
do not establish support. Current engram evidence, historical recording and
file evidence are separate. Missing or uncertain required facts are excluded
from the answerable-question denominator, not counted as retrieval failures.
The twelve original development questions retain their wording and facts;
`space=null` lets the assistant's chosen filing location count.

## Shape against the rounded calibration

Lengths are body characters; quantiles are inclusive. Revisions include the
initial write. The calibration is one different memory, not a target or a
matched three-month observation.

| Length and revisions | Calibration | Many notes | Living documents |
|---|---:|---:|---:|
| Engrams | Few | 23 | 21 |
| Median body | ≈7,000 | 340 | 720 |
| 90th percentile body | >24,000 | 1,299 | 2,087 |
| Longest body | >80,000 | 1,872 | 2,528 |
| Bodies >6,000 / >24,000 | >half / ≈a tenth | 0 / 0 | 0 / 0 |
| Bodies longer than one 1,500-character passage | — | 1 | 9 |
| Median revisions | 6 | 2 | 4 |
| 75th percentile revisions | >13 | 9.5 | 9 |
| Maximum revisions | ≈100 | 13 | 11 |
| Total engram body characters | — | 13,390 | 22,926 |

| Structure and growth | Calibration | Many notes | Living documents |
|---|---|---:|---:|
| Top-level paths | Most | 22/23 | 1/21 |
| Median / maximum path depth | Mostly flat | 0 / 1 | 1 / 1 |
| Largest ordinary folder | ≤6 engrams | No ordinary folders | 7 |
| Engrams with wiki links | ≈90% | 0/23 | 5/21 |
| Wiki links, total / per linked engram | ≈4 each | 0 / — | 7 / 1.4 |
| Tagged engrams | Nearly all | 1/23 | 6/21 |
| Logs / inboxes | 1 / 1 | 0 / 0 | 5 / 0 |
| Stored files | Hundreds; more than engrams | 0 | 42 |
| Weeks with content creation | A few | 9 | 8 |
| Assistant-created engrams per session | — | 0.55 | 0.50 |
| Created in first / last 20 sessions | — | 16 / 6 | 15 / 5 |

The persona stub accounts for one engram, one tag and a separate real-date
creation week; the creation-week row excludes it. The five other tagged
engrams in the living profile are logs. Log counting initially used a path
prefix; it was corrected to the product's `log` tag before the final table.
The living profile has 43 extracted file pages holding 259,801 characters:
40 person uploads plus two archive snapshots the assistant chose to store.
One of those reproduces the pasted notebook exactly; the other adds only a
final newline. No files or engrams were prescribed as filing destinations.

## What the assistant did

The first scripted pilot created 97 short engrams and rarely updated them.
Here both assistants repeatedly opened and corrected existing topics. Many
notes made 81 recalls, 37 opens, 15 writes and 86 corrections; living documents
made 71 recalls, 54 opens, 12 writes, 78 corrections, 20 log calls and two
file stores. Both loaded the index in all 40 sessions and used no non-Reef
tools. Product usage records contain 88 and 96 reads respectively, including
reads made inside write methods, not just explicit `open` calls.

The living assistant separated recurring activities into five linked logs;
Bo's independent cycling is recorded in both its topic document and activity
log. Six attempts to append to ordinary engrams were refused as `not_a_log`;
it recovered without losing the sessions. The many-notes assistant made more
standalone entries, including the supplier quote and water-key location.
Both filed everything in `personal`. That is not established misfiling:
the person never requested sharing in `gezin`.

Source review found **zero ledger facts never recorded** in either profile.
The current explicit engram maps cover 105/111 and 109/111; the remaining
six and two assertions have earlier versioned source snapshots. They are
earlier plans or intentions whose original detail is no longer explicit in
the latest text, rather than facts the assistant never captured. Living's
files separately preserve all 111 primary assertions. All 20 facts used by
the questions have current engram support in both profiles. English work
assertions were often translated into Dutch; bindings cite the actual Dutch
span and version. Files use immutable object/page refs and a pinned source
hash, not invented product revision history.

The review is not an exhaustive faithfulness audit of every added sentence.
In particular, many-notes corrections sometimes leave an old “reported on”
sentence beside a newer claim, making the chronology ambiguous. The assistant
was told the simulated date in the person's message; Codex's host date was
not replaced. Its repeated “date supplied” wording is another simulation
limitation to resolve before scaling.

## Deterministic retrieval, once per profile

At both five and twenty results, **20/20 facts have an engram source found,
and all sources needed by 12/12 questions fit in the results**, in both
profiles. This remains true when file evidence is excluded. No question is
excluded for an unrecorded required fact. This is source coverage, not answer
accuracy: no answerer or judge was run for these questions.

The following counts require the frozen supporting quote to appear in the
returned passage. Each cell is first-five / first-twenty coverage.

| Question | Required facts | Many notes: visible spans | Living documents: visible spans |
|---|---:|---:|---:|
| dev-01, clay lesson time | 1 | 1 / 1 | 1 / 1 |
| dev-02, internet price | 1 | 1 / 1 | 1 / 1 |
| dev-03, train | 1 | 1 / 1 | 1 / 1 |
| dev-04, delivery | 1 | 1 / 1 | 1 / 1 |
| dev-05, bread | 1 | 1 / 1 | 1 / 1 |
| dev-06, demo date | 1 | 1 / 1 | 1 / 1 |
| dev-07, garden | 3 | 3 / 3 | 2 / 2 |
| dev-08, bicycle | 3 | 3 / 3 | 2 / 2 |
| dev-09, weekend costs | 3 | 3 / 3 | 3 / 3 |
| dev-10, pickup permission | 1 | 1 / 1 | 0 / 1 |
| dev-11, Lumen role and release | 2 | 1 / 1 | 1 / 1 |
| dev-12, bookcase rules | 2 | 2 / 2 | 2 / 2 |
| **Total** | **20** | **19 / 19** | **16 / 17** |

Many-notes dev-11 is a conservative false negative of the literal-span
diagnostic: the requested responsibility is visible, but its quote is cut
in the trailing attribution date. The labels were not shortened after seeing
this. In living's four first-five misses, the identifying fact phrases are
absent from their engram passages; the source itself was found. This supports
testing opening behaviour, not a claim that the source cannot be retrieved.

For all six changed-value questions, a current source ranks first in both
profiles. Many notes has no distinct old-only source in either result set:
old values are either replaced or explicitly historical in the current
engram. That is not six ranking victories. Living has one old-only source
in the first five (delivery, rank 4); at twenty, old-only sources appear for
lesson time, train, delivery, bread and demo at ranks 8, 18, 4, 8 and 8.
The current source is above each. There is no separate old-only price source.

Near-copy pairs across questions: many notes 0 at either limit; living 3 at
five and 264 at twenty, all file-to-file passage pairs. These are repeated
archive passages under the frozen trigram rule, not 264 duplicate engrams.
The index lists all 23/21 engrams with no expansion or missing ref: 5,558/5,113
characters excluding protocol, 22,241/21,796 including it, taking 0.024/0.033
seconds. Files are counted by the index, not listed as engrams. Each profile
made 24 successful query-embedding calls. No scale checkpoint was exercised.

## Time and conditional scale estimates

The 40 conversations took 1,255.5 seconds for many notes and 1,636.0 seconds
for living documents: **31.4 and 40.9 seconds per session**. Including setup,
uploads and exports to the last receipt, elapsed time was 1,259.3 and 1,654.5
seconds. The two profiles ran concurrently. This is eighty Codex conversations,
not eighty underlying model requests; token billing was not measured.

Many notes created 22 non-stub engrams: 0.55/session overall but 0.30/session
in the last twenty. Using those two rates gives the following conditional
generation-only ranges. Living uses the same session counts, not a forced
engram target.

| Many-notes checkpoint | Sessions per profile | Many-notes hours | Living-documents hours at those sessions |
|---|---:|---:|---:|
| 300 engrams | 546–1,000 | 4.8–8.7 | 6.2–11.4 |
| 1,000 engrams | 1,819–3,334 | 15.9–29.1 | 20.7–37.9 |

These are not confidence intervals. They assume new subjects continue to
arrive at those rates; repeated existing subjects may never reach the count.
Longer inputs, file reading, index expansion, reranking and review add cost.
The pilot also exports full snapshots and checks vector readiness across the
memory; a large runner needs incremental work. Manual source-label review is
additional, unpriced work. At scale, provide a new bounded life script and
review its material first; do not loop this pilot or paste an ever-growing
three-year notebook indefinitely.

Proposed next stage, requiring a new decision: stop at 300 many-notes engrams
or 1,000 sessions per profile, whichever comes first, with a 12-hour limit per
profile. Measure both memories at matching sessions and read the checkpoint
before considering 1,000. No such generation has started.

## Reranker

The production Dockerfile built unchanged: official BGE v2-m3 revision
`953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, Q8_0 conversion, llama.cpp
`b12464`. Local GGUF SHA-256:
`c353f2eda5821a4dd5043939674bdabfaf7391c9c962f8234eeb4b7a22469c9b`.
The eight bilingual probes were frozen before scoring, each with fifteen
fictional passages, bounded by the production query/passage limits.

| Check | Result |
|---|---:|
| Same top-five members as pinned full-precision CrossEncoder | 8/8 |
| Same top-five order | 7/8 |
| Q8_0 median / maximum latency | 0.409 / 0.501 seconds |
| Full precision median / maximum latency | 0.356 / 0.436 seconds |
| Five-second fallbacks | 0/16 requests |

Probe 4 swaps its third and fourth results. The Q8 service returns logits;
CrossEncoder returns sigmoid scores, so raw score subtraction is not a useful
accuracy measure. Applying sigmoid to the stored Q8 scores gives a maximum
absolute difference of 0.01755. Product ranking uses score order, not a score
threshold. This small probe supports similar behaviour on these inputs,
not universal equivalence or production latency. Use the actual pinned image
for larger runs. The pilots themselves stay below the 1,000-engram rerank
threshold, so this is a separate service comparison, not an end-to-end
1,000-engram result.

Reproduce the production service with `docker build -t reef-rerank-scale
deploy/rerank` and `docker run --name reef-scale-rerank-156 --detach
--publish 127.0.0.1:18787:8080 reef-rerank-scale`. The comparator uses `sentence-transformers 6.3.0`, `transformers 5.27.1`
and `torch 2.15.0`, with the existing `rerank_server.handler_for`, a CPU CrossEncoder pinned to the same
revision, and `max_length=512`, on port 18788. Run
`scripts/eval/dream_scale_rerank.py` as documented in the fixture README.
Both comparison services were stopped after scoring; artifacts remain in
`eval/dream/build/scale-assistant/`.

## Reading the pilots

Start at `eval/dream/build/scale-assistant/many/README.md` and
`eval/dream/build/scale-assistant/living/README.md` in this worktree.
`engrams/` holds live Markdown; `files/` holds extracted supplied pages;
`history.json` holds previous engram text. `inputs/` and `sessions/` show
what the person said and every actual tool argument, result and final answer.
Private reasoning and credentials are not exported. The first scripted pilot
remains at `eval/dream/build/scale-pilot/` unchanged.

## Before any larger run

The next checkpoint should remain 300 engrams for the many-notes arm, with
both profiles also measured at the same session count. Keep a second limit
on sessions and text volume: a fixed household can keep revising the same
subjects without ever reaching 300 engrams. The cumulative notebook is a
bounded pilot input, not a practical plan to paste an entire multi-year
archive at every fifth session. That would make input size and file storage
grow much faster than the number of sessions.

Questions for the coordinator and owner:

- Do these person inputs resemble the recording habits you want to test,
  especially repeated notebook pastes and dated archive uploads?
- Should the next life script add varied substantial documents and new
  subjects before any generation checkpoint is authorised? I recommend
  reviewing that material first, without prescribing the assistant's filing.
- Which session, character and spend limits should stop the 300-engram
  stage if the assistant continues revising rather than creating?
- Should the living-documents checkpoints also be defined by revisions,
  total text and files? The production reranker threshold counts engrams,
  so a large file-heavy memory can remain below it.

No 300-, 1,000- or 3,000-engram run, blind evaluation, answer judge, dream,
production access or Linear change was performed. These pilots do not
establish that dreaming is useful at scale.

## Commands and checks

The paired `run` and `measure` commands, dedicated database mapping and local
embedding prerequisites are in `eval/dream/scale/README.md`. Both `run`
commands completed 40 sessions, with no failed model session or non-Reef
tool use. Resuming the completed many-notes pilot preserved all forty receipts
and identical text/versions, without new assistant calls. Operational changes
during the run added resume/service-error guards and export diagnostics;
the person inputs, tool descriptions, protocol and search settings stayed fixed.

- `just test-py tests/test_dream_scale.py tests/test_dream_scale_assistant.py tests/test_rerank.py`
  under the shared lock: **80 passed in 15.26s** in the completed run.
- `JUST_DOTENV_LOAD=false just lint`: **all checks passed; 415 files already formatted**.
- `git diff --check`: no errors.

All new test scratch was kept in the worktree, using the existing shared
test lock. No migration or direct script used `reef_test`; only the prescribed
test command did. Generated outputs, local model caches and the unrelated
earlier research draft remain uncommitted.
