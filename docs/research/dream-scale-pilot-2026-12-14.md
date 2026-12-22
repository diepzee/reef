# Scale pilot: machinery checked, large world not generated

The pilot produced **97 engrams from 114 sessions over three simulated
months**, with 111 ledger assertions and 12 development questions. It
successfully exercises chronological product writes, embeddings, recall,
index inspection and resume. It does **not** establish that the simulated
memory is representative or that dreaming helps. No dream, answerer or
model judge ran; no 300-, 1,000- or 3,000-engram world was generated.

## Read the pilot

Local starting point: [pilot README](../../eval/dream/build/scale-pilot/README.md).
It links six different outputs to read first. All Markdown is under
`eval/dream/build/scale-pilot/engrams/`, in `personal/` and `gezin/`.
The source fixtures and questions are committed in `eval/dream/scale/`;
generated exports, source maps, receipts and raw measurements are ignored.

The household, organisations and events are invented. The replay makes
92 `write`, 16 `log` and six `remember` calls through product methods,
including two updates to existing engrams. It creates 90 document paths,
four logs and two inboxes; the ordinary product persona stub makes 97.
There are four explicitly requested source links. One repeated quick
capture supplies an alternative source for the same fact.

The ledger records observation dates, validity intervals, plans/outcomes,
entity/property identities, changes and narrative context. `evidence.json`
maps exact primary assertion spans to live refs and versions. Earlier
snapshots remain in session receipts. Questions were fixed before any
retrieval; their answers derive from ledger ids, not a model's reading of
search results. The same builder authored the scripted writer and development
questions: this is not a blind test.

## Deterministic measurement

Each column uses a separate real `recall` call with that limit. Ref coverage
counts all labelled alternative sources; fact coverage accepts any one
equivalent source. Thus four source refs need not mean four required facts.

| Question | Needed refs in first 5 | In first 20 | Facts in first 5 | In first 20 |
|---|---:|---:|---:|---:|
| dev-01, clay lesson time | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-02, internet price | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-03, chosen train | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-04, moved delivery | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-05, bread order | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-06, moved work demo | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-07, garden visit | 3/3 | 3/3 | 3/3 | 3/3 |
| dev-08, school bicycle | 1/4 | 4/4 | 1/3 | 3/3 |
| dev-09, weekend costs | 3/3 | 3/3 | 3/3 | 3/3 |
| dev-10, child pickup | 1/1 | 1/1 | 1/1 | 1/1 |
| dev-11, work role/release | 3/3 | 3/3 | 2/2 | 2/2 |
| dev-12, community shelf | 2/2 | 2/2 | 2/2 | 2/2 |
| **Total** | **19/22** | **22/22** | **18/20** | **20/20** |

All-facts coverage: **11/12 questions at five, 12/12 at twenty**. Exact
support spans were visible in the passages for 18/20 and 20/20 facts,
respectively. This is retrieval coverage, not answer correctness.

For all six changed-value questions, both current and earlier refs appeared
within five. Current/earlier ranks were: lesson **1/2**, internet **4/1**,
train **3/2**, delivery **1/2**, bread **1/2**, demo **1/2**. The first twenty
gave the same pair ranks. Four of six put current above earlier; the other
two are risks to inspect, not proof of wrong answers. Missing-old cases
would be reported separately rather than counted as wins.

Near-copy diagnostic: **zero pairs** at either limit under the frozen rule
(word-trigram Jaccard ≥0.85, at least ten trigrams). No results were removed.
This diagnostic cannot distinguish a duplicate from similar text with a
changed value, and the zero count is not evidence that duplication is rare
in a large memory.

The index lists **all 97 refs**, across two spaces, with no omission notice,
no needed folder expansion and no missing ref. JSON characters: **11,263**
for the index, **27,946** including protocol/persona; **0.024 seconds**.
The 24 recall calls took **0.771 seconds** in total. All 24 requested query
embeddings succeeded; the observer refuses a silent words-only fallback.
The reranker was ineligible below 1,000, so none ran.

## Design choices and limits

[The design note](../specs/2026-12-14-dream-scale-world.md) puts life events
before recording choices and questions. The full writer sees only current
session input and retrieved memory; an independent blind author sees the
ledger and evidence, not search or dream rules. We rejected writing engrams
to fit questions, planting failures, padding to an exact count and treating
an unverified reranker substitute as production-equivalent.

The scripted pilot is deliberately cheap, but its habits are too uniform to
validate the full simulator: mostly one short document per event, **18,485
body characters total, longest 514**, no long document, little repetition,
and no simulated reads. Its creation rate is roughly 32 engrams per month;
unchanged over three years that produces about 1,150, not 3,000. A realistic
higher-volume household/work routine needs review before scaling; do not
multiply these entries or introduce duplication to force the target.

Temporal replay uses fictional save/inbox dates and usage timestamps; only
the activation clock expression is adapted at measurement time. Weights,
decay, retrieval, passages and settings stay product defaults. The separate
eval receipt table has owner-level RLS and lives only in `reef_dream_c`.
Writes and receipts commit together. Re-running the command verified the
same final content/versions and preserved the existing measurements: no
duplicate log append or extra revision. The dedicated database was not reset
and no other account's content was read.

The production recipe pins BGE v2-m3 Q8_0 and llama.cpp b12464. The design
gives local Docker commands and a frozen comparison procedure. The existing
full-precision Python service is **not verified equivalent**. No reranker
build or scale timeout experiment was performed. At 1,000+, this pilot runner
stops; larger measurements need that work first, or honestly labelled
no-reranker/substitute arms.

## Cost, time and checks

Pilot replay: **2.44 seconds**; local embeddings: **2.97 seconds**; paid
generative calls: **zero**. A naive same-size linear extrapolation to 3,000
engrams is about **167 seconds** for writes plus embeddings. That is a lower
bound, not a useful forecast: longer bodies, more pieces, growing RLS scans
and the pilot's full-snapshot receipts change the cost. The full design
requires delta receipts and periodic full checkpoints.

For the proposed model-driven writer, 1,500–2,200 sessions ×2–4 turns gives
3,000–8,800 calls. At assumed 5k input/1k output tokens per call, that is
15–44M input and 3–8.8M output tokens, roughly **4–37 hours** at 5–15 seconds
per call, plus embedding and verification. Using only the repository's
illustrative dream ceiling rates ($1.50/$7.50 per million) gives **$45–$132**;
these are not a verified tariff or Codex billing estimate for a chosen writer.
Choose the provider and check its actual rates before authorising that run.
The normal 2,000-piece embedding daily cap also needs an explicit local plan.

| Command | Last summary |
|---|---|
| `just test-py tests/test_dream_scale.py tests/test_dream_headroom.py` | 30 passed in 11.84s |
| `JUST_DOTENV_LOAD=false just lint` | All checks passed; 411 files already formatted |
| Pilot command in `eval/dream/scale/README.md` | Pilot complete: 97 engrams, 12 questions; no model judge |
| Same command again | Verified completed pilot; existing measurements preserved |

Tests used the shared-lock wrapper with new scratch inside this worktree.
The first attempt could not connect through the sandbox; the authorised
retry passed. No branch-only schema was added to `reef_test`; the eval-only
receipt table is created solely in the guarded dedicated database.

Questions for the coordinator: does the owner find these recording styles
plausible enough to inform a richer pilot; which writer/provider and spend
limit should the full simulation use; and what natural activity level should
produce roughly 3,000 engrams in three years? The full generation, blind
questions and reranker-equivalence work remain undone. Stop here for reading.
