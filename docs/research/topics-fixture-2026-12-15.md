# Fictional memory with recurring subjects — RUG-163

Completed on 15 December 2026. The frozen futility rule stopped the run at
**300 sessions, 2.540 active generation hours and 89 authored engrams**, plus one
automatic persona. Twenty-four subjects wrote to one live engram each; six wrote
to two. This run produced repeated updates to subject notes, rather than many
engrams per subject. The coordinator approved closing out this checkpoint with
no further generation. The database and private artifact folder were left unchanged.

## Method

The [protocol](../../eval/dream/topics/PROTOCOL.md) was frozen before the first
memory session. The invented person, Senne Vermeer, lives in the invented town
of Veldhaven. The script has 900 dated conversations from 1 January 2025 to
30 June 2026: 24 for each of 30 recurring subjects and 180 unrelated one-offs.
Dutch accounts for 876 conversations; 24 work conversations use English.

The drafting model wrote each dossier and each complete person message once.
It had no tools or access to the memory. The seed, 16320261215, fixes the schedule;
it does not make model sampling reproducible. The frozen script is the exact
input for this run. No messages are expanded from string templates.

Before freezing, I read 124 sampled messages: the first, thirteenth and last
conversation for each subject, one one-off from each drafting batch, and four
English work messages. I also read the corrected passages and shared-event
timelines. The recurring subjects develop decisions, costs, setbacks and
outcomes. A renovation separates into kitchen and damp-remediation work; a club
repair programme and school cycling initiative later share an event and budget.
People and places recur across subjects. The messages give practical facts
without telling the assistant how to organise them.

One-offs repeat some situation types across batches, including refunds, lost
possessions and name corrections. Similar prices and phrasing occur. There are
no exact duplicate messages after removing their initial dates, but that does
not establish semantic variety. Message lengths range from 63 to 110 words.
The regular schedule and repeated one-off situations remain limits of this script.

The continuity review corrected **27 messages** before freezing. There are 62
logged field changes, including dossier corrections and consecutive changes to
the same message. These resolve conflicts between subjects about scaffold
access and the shared family trip. The coordinator authorised these corrections;
every original draft and every before/after change with its reason is retained.
Session dates, subject ids and limits stayed fixed. Intended changes of plan,
estimates and outcomes within subjects were preserved. No input changed after
the freeze. The script's canonical JSON SHA-256 is
`7b45591b4dc1c331b6b79c2d0f9e02745680cfa8a9edc1a8ff2feaf8999e558c`.

## Isolation and measurement

Only `reef_topics_fiction_163` on localhost:5433 is used. It was migrated with
the `reef` application role. The launcher binds the database before importing
Reef and the server verifies the resolved connection. No real personal data,
private export, production database, Gemini call or dream enters this run.
Local Ollama supplies `embeddinggemma:300m`; the local reranker uses
`BAAI/bge-reranker-v2-m3`. The assistant is `gpt-6-astra`, through the existing
conversation runner with product MCP tools only.

Conversations run sequentially. The assistant sees the current message and its
memory, but no dossier, subject label, future message or target count. Product
writes and retrieval remain in use. The hard stops are 300 live authored engrams,
900 completed sessions and four active generation hours. The frozen futility
rule starts at session 300 and repeats every 50 sessions. It uses the last 100
sessions' net creation rate and duration to check whether 300 remains reachable.

The truth map records actual product-call changes by stable engram id and
session subject. It preserves moves and deletions. Reading or omitting a fact
does not create an edge. Live subject counts use the union of writing subjects,
independently of search, vectors, titles or final prose. An engram can count for
several subjects. The automatic persona is reported separately.

## Observations

| Measure | Observed value |
|---|---:|
| Completed / interrupted sessions | 300 / 0 |
| Active generation seconds / hours | 9,142.30 / 2.540 |
| Elapsed wall hours, start to stop | 3.118 |
| Live authored engrams / automatic personas | 89 / 1 |
| Recurring-subject sessions / one-off sessions | 240 / 60 |
| Conversations per recurring subject | 8 |
| Dutch / English conversations executed | 292 / 8 |
| Simulated dates reached | 1 January–1 July 2025 |
| Frozen conversations not executed | 600 |

At the first futility check, the last 100 sessions had added 21 engrams and
averaged 30.55 seconds each. At that rate, the remaining active-time budget
allowed about 172 more sessions and 36 more engrams; reaching 300 required 211.
The runner stopped without changing the script or limits. The script spans
18 months, but the memory contains only its first six months. The later joint
cycling event was not replayed. This run cannot show how those later developments
would have changed storage.

Active duration comes from the runner's `perf_counter`; wall duration comes from
the saved start time and stop-file timestamp. The clocks differ by about 35
minutes. The saved data do not establish the cause. Both durations are below
four hours, and the stop was the creation-rate rule, not a time limit.

### Engrams per subject

These are counts of distinct live engrams each subject's sessions created or
changed. They are not counts of notes exclusively about that subject. All 30
subjects have at least one write edge; no authored engram lacks provenance.

| Live engrams written by a subject | Number of subjects | Subjects |
|---|---:|---|
| 1 | 24 | S01–S04, S10–S24, S26–S30 |
| 2 | 6 | S05, S06, S07, S08, S09, S25 |

The minimum, median, 75th percentile, 90th percentile and maximum are respectively
**1, 1, 1, 2 and 2**. Percentiles use inclusive interpolation across the 30 counts.

Four of 89 authored engrams have two or more recurring subjects: **4.49%**.
Including `none` as another truth label gives the same count and share. Fifty-nine
engrams have a one-off write edge: **66.29%**. All 59 have only one-off edges, so
the any-one-off and exclusively-one-off shares are equal in this run. The other
30 engrams have recurring-subject edges. These are counts of actual writes,
not judgments of semantic purity.

### Length and versions

The following measures come only from `checkpoints/0300/snapshot.json` and its
truth map. Each live engram is counted once. A subject engram has at least one
recurring-subject edge; a one-off engram has only `none` edges. The persona is
excluded. Characters count the stored Markdown body, including whitespace.

| Measure | Subject engrams | One-off engrams |
|---|---:|---:|
| Engrams | 30 | 59 |
| Body characters, median | 4,275 | 544 |
| Body characters, largest | 12,695 | 873 |
| Bodies over 6,000 characters | 1 | 0 |
| Versions per engram, median | 9 | 1 |
| Versions per engram, largest | 30 | 2 |

Version numbers include creation as version 1 and all subsequent revisions,
including writes from other subjects. The largest subject note combines the
house renovation, kitchen, damp investigation and some balcony planning. It has
30 versions. It is the only note over 6,000 characters.

### Why six subjects reached two engrams

For four subjects, the second edge came from updating a note that another
subject had already created. No note was split in those cases. For the other two,
the assistant created a separate note for a scripted sub-project or invoice
episode. The script supplied the facts; it never asked for a storage split.

| Subject | First session adding its second engram | Origin of the second write edge |
|---|---|---|
| S05 — Havenlicht client project | 0166, 11 April | The script links client research to the course. The assistant also updates the existing S08 course note with the permission boundary. |
| S06 — Maatwerk client project | 0048, 29 January | The script says the client invoice must stay separate from the bookkeeper's charges. The assistant adds that boundary to the existing S09 administration note. |
| S07 — Studio Peil collaboration | 0172, 14 April | The script introduces the distinct joint project Wisselgoed within S07. The assistant creates a client-project note and retains the studio note. This is a scripted new sub-project with an assistant-chosen storage separation, not a split of subject ids. |
| S08 — Accessibility course | 0167, 11 April | The script grants bounded permission to use a client demonstration for course research. The assistant also updates the existing S05 Havenlicht note. |
| S09 — Freelance administration | 0106, 5 March | The script introduces an unpaid Oeversein invoice as an administration episode. The assistant chooses a separate invoice note; the script does not make it an independent subject or request a split. |
| S25 — Balcony and rainwater | 0178, 18 April | The script connects balcony clearance to the scaffold schedule. The assistant also updates the existing renovation note. |

None of these six counts comes from the script's planned separation of the
renovation into kitchen and damp-remediation assignments. That decision is
present by the final checkpoint, but S01, S02 and S03 still write to the same
renovation engram. The count of two therefore should not be read as six successful
subject splits.

### What happened to one-off conversations

Of the 60 executed one-off sessions, **59 created their own engram** and **one
updated an existing engram without creating another**. None did both, and none
had zero changes. The update was a whole-body `write`, not a literal append call.

Session 0155 described a lost blue enamel brooch; session 0192 described a similar
brooch available for collection at another venue. The script assigned both to
`none` as separate one-offs. The assistant treated the later message as a
resolution of the earlier loss and revised the same note from version 1 to 2.
Its note explicitly replaces the earlier suspected location. The overlap in
the drafted descriptions makes that interpretation plausible. This is an
observed combination and a script ambiguity, not evidence that the assistant
ignored a clear distinction. No script or stored note was changed to resolve it.

### Folders, tags and complete index

All 89 authored engrams are in `personal`. These are direct folder counts,
excluding the automatic persona; they sum to 89.

| Space / folder | Authored engrams |
|---|---:|
| `personal/` root | 0 |
| `personal/aankopen` | 30 |
| `personal/buurt` | 2 |
| `personal/familie` | 2 |
| `personal/gezin` | 2 |
| `personal/gezondheid` | 1 |
| `personal/opleidingen` | 1 |
| `personal/persoonlijk` | 29 |
| `personal/reizen` | 1 |
| `personal/school` | 1 |
| `personal/vervoer` | 1 |
| `personal/vrije-tijd` | 9 |
| `personal/werk` | 7 |
| `personal/wonen` | 3 |
| `gezin/` root and descendants | 0 |

There are **13 occupied authored folders** and **52 distinct tags**. The separate
`personal/meta` folder contains the one automatic persona. The `personal/gezin`
folder is not the shared `gezin` space.

| Complete product-index traversal | Observed value |
|---|---:|
| Calls: initial + folder expansions | 13: 1 + 12 |
| Continuation-page calls | 0 |
| Authored engrams reached / missing | 89 / 0 |
| Personas listed | 1 |
| JSON characters, including first operating protocol | 51,230 |
| JSON characters, excluding first operating protocol | 34,559 |
| Total measured index-call seconds | 0.155 |

The traversal expands every returned folder and follows any continuation cursor.
No cursor was needed at this size. Characters are the sum of each actual payload
serialized with `json.dumps(..., ensure_ascii=False)`, without indentation.
The cost is for exhaustive listing, not a normal selective conversation.

### Reading and validation

At checkpoint 50 I read ten notes spaced evenly through creation order. At the
final checkpoint I read five subject notes and five one-off notes, spaced evenly
through each group's sorted paths, including both endpoints. These ten bodies
total 31,205 characters and include the largest note. I also read the combined
brooch note and the source messages and tool calls behind all six second-engram
counts. The final ten are the neighbourhood meal, course, Oeverloop, Oeversein,
renovation, and the Duikveer, Regenveer, Wolkzoom, Veerstenenpad and Fluweelbocht
one-off notes; their exact refs remain in the checkpoint.

The sampled notes retain useful dates, people, amounts, decisions and uncertainty.
They distinguish promised refunds from received money, a suspected cause from
a diagnosis, and a course submission from a certificate. Subject notes accumulate
dated history and sometimes repeat context. The long renovation note preserves
several workstreams in one body; some early date headings contain later updates.
It is a large combined note, while the other sampled subject notes remain below
6,000 characters. Similar return and lost-property situations recur among the
one-offs. No answer-quality or retrieval test was run, so this reading does not
establish that the assistant can reliably retrieve every detail.

Every 50-session checkpoint and the final export passed comparison of recorded
revision bodies with product history. The actor made 300 index calls, 304 recalls,
214 opens, 238 corrections, 107 writes and 26 log calls. Thirty calls were refused:
25 attempts to log into a non-log engram and five invalid-argument calls. The
assistant recovered within those conversations. No session failed, used another
tool, or was replayed. One session took 329.5 seconds and completed without retry.

This fixture preserves repeated subjects and independent write provenance, but
does not supply many engrams for each subject at this checkpoint. The small
counts partly include related-note updates, and one-off notes make up two-thirds
of the live authored memory. These observations limit its use as a test of a
table of contents spanning many notes per subject. No dream or topic-building
step was run.

## Files and reproduction

All text-bearing artifacts are outside git under
`~/.reef-eval-private/topics-fiction/2026-12-15/`:

- `script.json`, `manifest.json`, `protocol.md` and `script-review.json` hold the
  frozen inputs and the pre-freeze review.
- `drafts/`, `original-drafts/`, `original-scripts/` and `corrections/` preserve
  the model drafts and the authorised corrections.
- `calls/`, `sessions/`, `mutations/` and `observations/` preserve public tool
  calls, receipts, causal changes and revisions.
- `checkpoints/`, `truth-map.json`, `index.json` and `measurements.json` hold
  snapshots and measurements. The final checkpoint is `checkpoints/0300/`.
  `generation.log` records progress and the stop; `generation-timing.json`
  preserves the start time and clock observations.

The additional length, version, second-engram and one-off-session analyses above
were calculated read-only from that final snapshot, its truth map, the frozen
script and existing public call traces. No new session, database call or private
artifact write was made to produce these additions.

The generator is [topics_script.py](../../scripts/eval/topics_script.py).
The isolated launcher is [topics_fixture.py](../../scripts/eval/topics_fixture.py).
Its `prepare` action migrates the provisioned database and creates the fictional
account. The script's `draft`, `assemble` and `freeze` actions run before
generation. The `generate` action requires the frozen review and refuses a
pending session or a previously finished run. `measure` reads the stopped memory.
The command used for generation was:

```sh
REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
REEF_RERANK_URL=http://127.0.0.1:18787 \
  .venv/bin/python scripts/eval/topics_fixture.py generate
```

Validation: `just test-py --noconftest tests/test_topics_fixture.py` passed all
14 tests. These pure tests bypass the shared test-database fixture so that no
second database is opened. Ruff and whitespace checks passed on the changed
files. Integration evidence comes from the actual local run.
