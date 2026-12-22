# A household memory at scale — design and pilot boundary

14 December 2026. This is a test of whether organisation becomes useful at
scale, not a way to make gathering win. This task stops after about 100
engrams and a human reading of the exports. No dream runs. The 300, 1,000
and 3,000 checkpoints below are proposed work, not generated results.

## Life first, memory second

Simulate three years of an entirely fictional household, mostly Dutch with
English work sessions. Start a new household and invented organisations;
do not borrow real memories or extend the frozen world's established facts.
Stable entity ids distinguish people, places, projects and annual editions.
A calendar schedules household administration, school, hobbies, repairs,
work and visits. Events have causes: a quote leads to a booking, a booking
may be moved, an event produces an outcome, and a recurring obligation
returns next month or year. Randomness uses a recorded seed. No schedule
depends on search scores, dream candidates or desired failures.

The life ledger is an append-only event stream. Each assertion records its
entity, property, value, event/plan/outcome status, observation date and
validity interval; changes name the assertion they supersede. A plan is
not an outcome. A report learned late has separate event and observation
dates. Conflicting reports remain reports until an event resolves them.
An evidence map records each assertion's exact span, engram ref and version.
Truth can exist without having been recorded; questions requiring it are
labelled unanswerable, never charged as retrieval failures.

An assistant receives only that session's user message, its persistent
instructions and memory obtained through normal tools. It cannot see future
events, the truth ledger, questions or search measurements. It may remember
a quick item, append to a log, write an engram, or revise one it has opened.
Vary conversational length and available time, not instructions such as
“make duplicates”. Forgetting an earlier filing decision, repeated requests,
handoffs and evolving projects can naturally produce repetition and spread.
Freeze habits before generating: a preference for quick capture on busy days,
explicit documents for durable decisions, and logs for repeated activity.
Record every session, tool argument, result, refusal and revision.

The first pilot was a **scripted assistant replay**, not an autonomous-model claim:
authored session messages and write choices exercise `write`, `remember`
and `log`. It makes the ledger and measurement contract reviewable without
paying to generate thousands of unread outputs. Its author also writes the
development questions, so it is not blind. Do not extrapolate its retrieval
scores as proof that the full simulator is realistic. A later model writer
must be checked against a sample of this contract before scaling.

**Second pilot, RUG-156, declared 14 December:** replace those filing choices
with the conversation runner's actual Codex assistant and unchanged Reef
tools/protocol. Forty chronological sessions per profile use the same life
assertions. A many-notes person gives short updates; a living-documents person
also pastes their dated notebook and supplies files. Inputs, not assistant
filing instructions, differ. The exact frozen rules are in
`eval/dream/scale/ASSISTANT-PROTOCOL.md`. The rounded production shape is
calibration, not a quota. Measure both engram count and length/revision growth;
do not equate 1,000 sessions with 1,000 engrams. Review literal source spans
after writing and before retrieval; distinguish omitted, removed and uncertain
facts, and file evidence from assistant-written evidence. Real reads populate
usage. A pending assistant turn is not automatically repeated: several writes
may already have committed. Stop after these pilots for human review.

## Questions, separation and measures

After freezing sessions and ledger, write natural development questions from
ledger goals, without reading search results. The independent blind author
gets the dated ledger, entity roster and evidence map, but no retrieval
results, dream rules or writer prompts. They write questions, not engrams.
The simulator never receives either question set. The evaluator alone sees
questions and evidence labels. This builder neither writes nor opens the
blind set.

Question JSON: `id`, `question`, `today`, `space` (or null), `fact_ids`,
`answer` and optional `kind`; answers must follow from ledger assertions
valid on `today`. For the full simulator, historical questions additionally
name `fact_as_of` dates; current-value ranking applies only to questions
about current values. The pilot implements final-date questions only.
Each fact can have several equivalent supporting refs:
finding any one covers that fact. Report both raw needed-ref coverage and
fact coverage; do not penalise not retrieving every duplicate. An obsolete
ref may also contain an explicit current update: distinguish those cases.
Freeze question files and hashes before the first retrieval.

At each chronological checkpoint (300, 1,000, 3,000 **live engrams**, not
write calls), measure only questions answerable by that date, before later
sessions load. Use the actual `recall` method twice, limits 5 and 20; do not
assume the first five of a larger request are identical. Save ordered full
payloads, timing and settings. There is no answerer or model judge.

Report needed refs found, facts covered and all-facts coverage at both
limits; separately report whether the returned passages contain the labelled
support spans. For changed facts, report current and old ranks, both-present
comparisons, current-only, old-only and neither. Missing old evidence is not
a ranking victory. A current value retrieved below an old value is a risk,
not proof that an assistant answers wrongly. Near-copy diagnostic: casefolded
word-trigram Jaccard at least 0.85, at least ten trigrams per passage; count
pairs, without filtering results. Similar text can contain different facts.

Save `load_index` and each folder expansion: total characters, listed refs,
folder counts, notices, missing refs, maximum expansion size and latency.
Check that every export is reachable by the index/folder mechanism. Empty
or wrong evidence labels fail validation, not the product. Pilot questions
are asked at its final date; historical checkpoints require replay prefixes.

## Reranking is part of the treatment

Repository production configuration uses `BAAI/bge-reranker-v2-m3`, official
revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`, converted to Q8_0 by
llama.cpp `b12464` (`deploy/rerank/Dockerfile`). Threshold: 1,000 searched
engrams; 15 candidates, one 1,000-character passage, query limit 500, five
seconds. Embeddings use local Ollama `embeddinggemma:300m`.

Preferred local reranker: build that Dockerfile unchanged and publish
container port 8080 only on `127.0.0.1:8787`; set `REEF_RERANK_URL` to that
address, `REEF_RERANK_PASSAGES=1`, `REEF_RERANK_PASSAGE_CHARS=1000` and
`REEF_RERANK_SECONDS=5`. Record image, weights and tokenizer hashes. The
existing `scripts/eval/rerank_server.py` uses a full-precision CrossEncoder
with a 512-token limit: it is an alternative, not established equivalence.

Commands: `docker build -t reef-rerank-scale deploy/rerank`, then
`docker run --rm -p 127.0.0.1:8787:8080 reef-rerank-scale`. A host unable to
run the pinned image needs a compatible host or a separately labelled build.
Neither reranker build nor equivalence was tested in the first pilot.
The second pilot builds the pinned image and freezes an eight-query bilingual
comparison before scoring; its results are reported separately from retrieval.

Before a large run, replay a frozen bilingual set of query/candidate pairs
against both local implementations. Compare top-five membership, pair order,
scores, truncation and timeouts; require identical top-five sets before
calling the substitute equivalent on that probe, and report all differences.
No production requests are needed. Matching the pinned deployment build is
stronger evidence than matching a few rankings; local latency still differs.
At scale save actual rerank success/fallback per request. If the deployment
build cannot run, publish clearly labelled no-reranker and substitute arms;
do not claim a production baseline. This pilot refuses 1,000+ engrams rather
than silently dropping the reranker requirement.

## Budget, replay and decision

Target about 3,000 engrams over roughly 1,500–2,200 sessions, with zero-write
and multi-write sessions; stop by calendar, reporting the actual size rather
than padding to a quota. Archive prefixes nearest each checkpoint. A model
writer needing 2–4 turns per session means roughly 3,000–8,800 calls; at an
assumed 5k input and 1k output tokens per call, 15–44M input and 3–8.8M output
tokens. Cost is `input × provider input rate + output × output rate`; no
unverified model price is assumed. At 5–15 seconds a call, sequential time
is roughly 4–37 hours, plus embedding and verification. These are planning
assumptions to replace with a small writer sample, not pilot measurements.
The second pilot replaces these assumed timings and creation rates in its
report; a fixed household can keep revising the same topics indefinitely,
so session count alone does not establish an eventual engram count.
Scripted generation has no paid model cost; project its replay and embedding
time from the pilot separately, with allowance for longer engrams.
The full run must explicitly record a larger local embedding daily allowance
or span days; the normal 2,000-piece cap cannot fully embed 3,000 engrams in
one day. Missing vectors always stop measurement.

Persist immutable input hashes, code revision, settings, session receipts,
expected versions and post-write snapshots. Product writes and the local
session receipt commit atomically; resumed work verifies snapshots before
continuing. A crash must not duplicate a log append. Embeddings resume by
current version. At scale use changed-ref receipts and periodic full
checkpoints; the pilot's full snapshot per session is intentionally simple
but grows quadratically. Never overwrite another run or drop a database. The pilot
uses a fresh fictional principal in `reef_dream_c` on localhost:5433 with
normal RLS and a non-superuser role. Only eval timestamps are clocked; no
product code changes. The pilot clocks the inbox and save timestamps, dates
usage rows to their sessions, and substitutes the final fictional timestamp
for `LOCALTIMESTAMP` in the activation expression during measurement; its
weights and decay remain unchanged. This avoids treating three months of
writes as one recent burst. There are no simulated reads in this scripted
pilot; realistic read habits remain a requirement for the larger simulator.
Exports and raw measures stay under ignored
`eval/dream/build/scale-pilot/`; source fixtures and the runner are committed.

Before scaling, the owner reads diverse pilot exports and decides whether
the life and recording habits feel plausible. Open decisions: household
continuity versus a new household; the eventual writer/provider and budget;
the additional life events and person-supplied documents needed at scale. No
generation of 3,000 engrams is authorised by this pilot run.
