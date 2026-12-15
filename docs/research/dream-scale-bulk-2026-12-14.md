# Real memory with fictional surroundings — RUG-156

Completed on 15 December 2026. The run reached exactly **1,000 fictional engrams
in 2,472 assistant sessions and 9.61 hours of generation**. All 37 title probes
still find their real target in the first five results. Heading probes remain
33/36, but that unchanged total hides one loss and one gain. All targets remain
in the first twenty. The production reranker activated and succeeded on all 146
final requests. Index expansion cannot enumerate the whole memory.

This is a scale fixture and a known-item check, not evidence that dreaming helps.
No owner-approved questions, answer judge or dream ran. No private text or refs
appear in this report or in git.

## Method and isolation

[BULK-PROTOCOL.md](../../eval/dream/scale/BULK-PROTOCOL.md) was frozen before the
first measurement. A bounded fictional life script introduces work, household,
travel, hobby and administrative subjects, then changes and outcomes. Every
person message gives its simulated date. The assistant alone chooses whether
and where to write, using Reef's tools and protocol. Two concurrent conversations
belong to one fictional person; product calls are serialized. The actor is the
existing conversation runner's `gpt-6-astra`, with no shell, browser or file tools.

Generation runs only in `reef_scale_bulk_156`. It cannot connect to either
measured account. The real-only baseline is in `reef_scale_base_156`; the combined
memory is in `reef_scale_mix_156`, all on localhost:5433. Original real aliases
and paths remain unchanged. Fiction is namespaced within the corresponding
personal or shared space, with wiki targets remapped. Product writes build
sections, links and vectors. Real bodies are checked for exact preservation.
Only current bodies are imported; versions restart locally. Original creation
and update times are retained. The local shared-space copy has a made-up owner,
not the original identities or memberships.

The probes use each real engram's exact title and its middle Markdown heading,
chosen by position before retrieval. One engram has no heading. Queries and the
reference clock stay fixed. Both measured accounts have cold usage history;
probe calls do not train later rankings. These probes test an already-known
item, not whether an assistant can answer an unfamiliar question.

The pinned production BGE v2-m3 Q8_0 image uses llama.cpp b12464, one 1,000-character
passage per candidate and a five-second timeout. Its normal 1,000-engram threshold
is unchanged. Image identity, settings and product code hashes are saved locally.
Local Ollama supplies `embeddinggemma:300m`. No Gemini call was made.

## Retrieval and index results

Each checkpoint has 37 title and 36 heading probes, each run at limits 5 and 20.
Fictional slots and near-copy pairs count occurrences across those result lists,
not unique engrams. Near-copy means the frozen word-trigram Jaccard rule.

| Measure | No bulk | 300 bulk | 1,000 bulk |
|---|---:|---:|---:|
| Total measured engrams | 37 | 337 | 1,037 |
| Title targets in first 5 / 20 | 37 / 37 | 37 / 37 | 37 / 37 |
| Heading targets in first 5 / 20 | 33 / 36 | 33 / 36 | 33 / 36 |
| Heading first-5 losses / gains against baseline | 0 / 0 | 0 / 0 | 1 / 1 |
| Fictional slots in title first 5 / 20 | 0 / 0 | 1 / 76 | 5 / 106 |
| Fictional slots in heading first 5 / 20 | 0 / 0 | 1 / 19 | 3 / 36 |
| Near-copy pairs, all result lists | 0 | 0 | 0 |
| Query embedding calls | 146 | 146 | 146 |
| Rerank calls / successes | 0 / 0 | 0 / 0 | 146 / 146 |
| Rerank fallbacks / breaker rests | 0 / 0 | 0 / 0 | 0 / 0 |
| Initial index engrams listed | 37 | 11 | 11 |
| Enumerated after all folder expansions | 37 | 120 | 186 |
| Still unlisted, all / real | 0 / 0 | 217 / 19 | 851 / 19 |
| Folder expansions | 0 | 11 | 11 |
| Initial index characters excluding protocol/persona | 5,855 | 2,410 | 2,415 |
| Initial characters including protocol/persona | 23,266 | 19,821 | 19,826 |
| Initial index seconds | 0.016 | 0.027 | 0.040 |
| All expansion seconds | 0 | 0.219 | 0.302 |
| All expansion characters, including repeated protocol | 0 | 236,910 | 259,160 |

Every enumerated ref at 300 matched the loaded memory; inspecting the expansion
structure confirmed that large flat folders remain cropped, with no deeper
folder offered. The same limitation remains at 1,000. This is a product finding,
not a parsing mismatch. Exhaustive expansion cost is not the normal cost of a
selective assistant. Recall can still find items absent from the index listing.

| Recall latency, median seconds | No bulk | 300 bulk | 1,000 bulk |
|---|---:|---:|---:|
| Title, limit 5 / 20 | 0.042 / 0.094 | 0.056 / 0.113 | 1.500 / 1.582 |
| Heading, limit 5 / 20 | 0.046 / 0.096 | 0.066 / 0.134 | 1.568 / 1.650 |

Final first-request latencies are 1.449/1.511 seconds for title limits 5/20 and
1.286/1.382 for heading limits 5/20; their p95s are 1.755/1.825 and 1.803/1.876,
and maxima 1.810/1.869 and 1.831/1.947. All saved latencies, including the first
request, are retained without retries. The final checkpoint changes both memory
size and the production reranker state; this run cannot separate their effects
on rank or latency.

## Shape of the fictional bulk

The automatic persona is excluded below and reported separately as one engram.
All recorded revisions came through the assistant channel.

| Measure | At 300 | At 1,000 |
|---|---:|---:|
| Sessions / generation hours | 722 / 2.71 | 2,472 / 9.61 |
| Body characters, median / p90 / maximum | 687 / 823 / 6,527 | 690 / 804 / 26,007 |
| Bodies above 6,000 / 24,000 | 2 / 0 | 7 / 1 |
| First version characters, median / p90 / maximum | 465 / 587 / 968 | 476 / 589 / 968 |
| First version / final length, median | 65.4% | 65.5% |
| Versions per engram, median / maximum | 2 / 34 | 2 / 81 |
| Versions for long / short engrams, medians | 28.5 / 2 | 41 / 2 |
| Later changes, total | 426 | 1,477 |
| Change characters, median / p90 | +221 / +324 | +243 / +355 |
| Additions / removals / unchanged length | 387 / 38 / 1 | 1,370 / 106 / 1 |
| Changes of at least 2,000 characters | 0 | 0 |
| Gap between revisions, median | 28 days | 28 days |
| Edited over at least 14 / 77 days | 276 / 10 | 977 / 10 |
| Never edited after first day | 24 | 23 |
| Engrams with wiki links / tagged | 1 / 299 | 1 / 999 |
| Wiki links per engram, median / maximum | 0 / 4 | 0 / 4 |
| Top-level engrams / median folder depth | 1 / 1 | 1 / 1 |
| Logs / inboxes / stored files | 0 / 1 / 0 | 0 / 1 / 0 |
| Creation weeks / engrams per session | 52 / 0.416 | 177 / 0.405 |

The seven final long engrams have no level-2 or level-3 headings; their median
list-item count is six. These are accumulated short records, not the owner's
long-document shape. That difference is intentional for the surrounding bulk.

At 300 I read twenty engrams selected evenly across creation order, including
both endpoints: 22,873 characters. Individual records are useful, with concrete
dates, contacts, budgets and current-versus-earlier status. The corpus is visibly
synthetic: monthly follow-ups and recurring contacts/outcomes are too regular;
one household record accumulates six repair/refund episodes for one object in a
year. I would use this as background load, not representative household history.
The script and probes were not retuned after that reading.

The assistant made 2,550 recalls, 1,450 opens, 1,654 writes, 814 corrections and
29 remembers, plus 2,479 index calls. No other tools were used. Product guards
refused 20 personal-to-shared copy attempts; five calls had invalid arguments.
Those refusals remain in the traces. No file or typed-relation tool was used.

## Setup findings and limits

The application role could not create databases; the coordinator provisioned
them. Normal migrations then ran with the existing authorization helper's schema
grant, without a superuser. The first two actor sessions hit an unembedded
bootstrap persona after their inbox writes had committed. Their four failed tool
calls and receipts were retained; the embedding queue was drained, and their
person messages were not replayed. Later starts drain that queue before actors.
Before the first combined measurement, the importer was corrected to preserve
fictional shared-space boundaries. Neither fix changed the frozen life or probes.
One later batch took 392 seconds and completed without retry.

Generation stopped on the count cap, before the 3,500-session or 30-hour caps.
Wall time per completed session is 13.99 seconds with two concurrent actors;
that is throughput, not individual conversation latency. Median paired-batch
time is 26.78 seconds. Fiction spans January 2022 to May 2025, older than the
fixed probe clock. Cold usage and older, largely unrelated distractors make this
a limited stress test. Exact titles are easy probes. The real export lacks stored
files and separate typed-link rows; only current bodies and wiki-derived links
are recreated. This is not a complete production clone or an answer-quality test.

## Read and reproduce

Fictional Markdown: `eval/dream/build/scale-bulk/checkpoints/1000/engrams/`.
The checkpoint README explains its snapshot, metadata, history and shape files.
The 300 checkpoint also has `review.md` and `review-selection.json`. Public actor
calls, batch receipts and revisions remain under `eval/dream/build/scale-bulk/`.
Numeric measurements are `measures/0.json`, `300.json` and `1000.json` there.
Private maps, queries, passages and logs remain only under the approved private
artifact root. The databases are left available for the coordinator's approved
questions; none were opened or written here.

Commands and local service prerequisites are in the [scale README](../../eval/dream/scale/README.md).
The generation command completed with `Generation stopped: count; 1000 engrams,
2472 sessions.` Validation:

```text
just test-py tests/test_dream_scale.py tests/test_dream_scale_assistant.py tests/test_dream_scale_representative.py tests/test_dream_scale_bulk.py
31 passed in 12.53s
just lint
All checks passed; 422 files already formatted
```

Tests used the repository runner under its shared test lock; no test database
change was added. No production, Linear, dream, private question or other open
PR was changed. The next decision is whether this older, templated background
is sufficient for the owner's approved question comparison; the measurements
above do not decide that.
