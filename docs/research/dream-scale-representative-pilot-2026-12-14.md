# RUG-156: third, document-first pilot

14 December 2026. PR [#301](https://github.com/diepzee/reef/pull/301).

The pilot now contains substantial working documents: **14 authored engrams,
five above 6,000 characters and two above 24,000**, plus Reef's automatic persona.
It still does not reproduce the whole observed shape. Its median is 2,458
characters against 6,916 in the owner's export; it has fewer revisions overall,
far less bold text, longer gaps between edits and no stored files. I did not
pad or revise the material after running it.

During this run the owner allowed his real memory to become the long-document
benchmark. That changes the fictional pilot's purpose to **scale**, not a
substitute for the real memory. I computed aggregate counts from the authorized
export, including history, without displaying its text or identifiers. No real
content informed or entered the fictional material, questions, database or git.
No questions about the real memory were written.

## What ran and where to read it

Start locally at `eval/dream/build/scale-representative/README.md`. The actual
Markdown bodies are in its `engrams/personal/` directory, without an added title
line. The frozen person material, ledger and events are committed under
`eval/dream/scale/representative/`. The protocol was written before replay in
`eval/dream/scale/REPRESENTATIVE-PROTOCOL.md` and its hash is in the manifest.

This is a declared **mixed-authoring assumption**. I authored fictional documents
that Nora already keeps and imported them through the product's person `write`
path. I then replayed exact person edits and eight real Codex sessions using
Reef's tools and protocol. It does not show that an assistant independently
chooses to write documents this long. The person's supplied document names,
tags and links are part of the import; the assistant received no instructions
about length, filing, headings or tags. We do not know who made the real edits.

The frozen sequence contains 14 imports, 34 person edits/additions and eight
assistant sessions, from 2 April to 28 June 2024. The assistant produced 14
corrections, with no new engrams or files. Its tool calls were 8 `load_index`,
9 `recall`, 8 `open`, and 14 `correct`; all succeeded. The product usage log
contains 48 writes, 14 corrections and 9 reads. There were no dream calls.

The run used a fresh fictional principal in `reef_dream_b` on localhost:5433,
without resetting earlier pilots. The model was the conversation runner's
`gpt-6-astra`, with the existing sign-in. Local `embeddinggemma:300m` on Ollama
provided the product embeddings. This small memory does not cross the
1,000-engram reranker threshold; the pinned reranker comparison from pilot two
was not repeated.

## Shape: exact aggregates, not targets

Pilot figures below exclude the one automatic persona stub. Real figures use
all 37 exported engrams and 466 revision rows; they are totals across both
spaces, never per-person or per-space disclosures. A revision includes the
first write. Lengths are Unicode characters. Percentiles use inclusive linear
interpolation. Links count wiki-link occurrences, not distinct destinations.

| Measure | Real export | Third pilot |
|---|---:|---:|
| Engrams | 37 | 14 + 1 automatic |
| Body median / p75 | 6,916 / 15,276 | 2,458 / 7,480 |
| Body p90 / maximum | 23,795 / 82,957 | 20,279 / 25,145 |
| Above 6,000 | 21/37 (57%) | 5/14 (36%) |
| Above 24,000 | 4/37 (11%) | 2/14 (14%) |
| Revisions median / p75 / maximum | 6 / 13 / 98 | 2 / 6.5 / 17 |
| Revisions for long / short engrams, medians | 9 / 1.5 | 9 / 1 |
| Wiki-linked | 33/37 (89%) | 14/14 (100%) |
| Wiki links, median / maximum | 5 / 43 | 3 / 7 |
| Top-level paths | 29/37 | 14/14 |
| Path depth, median / maximum | 0 / 1 | 0 / 0 |
| Tagged | 35/37 | 13/14 |
| Logs / inboxes | 1 / 1 | 1 / 1 |
| Creation weeks | 7 | 2 |
| Stored files | Hundreds, earlier count; absent from this export | 0 |
| New engrams per replay event | Not known | 0.25 (14/56) |
| New engrams during assistant sessions | Not known | 0/8 |

| First write and later changes | Real export | Third pilot |
|---|---:|---:|
| First body median / p75 / maximum | 4,740 / 11,957 / 34,546 | 2,298 / 7,015 / 16,443 |
| Initially above 6,000 | 15/37 (41%) | 5/14 (36%) |
| First/final length ratio, p10 / p25 / median | 27% / 57% / 89% | 66% / 85% / 96% |
| Later changes | 429 | 48 |
| Additions / removals / unchanged length | 338 / 86 / 5 | 40 / 8 / 0 |
| Signed change median / p90 | +214 / +1,467 | +106 / +1,448 |
| Absolute change ≥2,000 | 31/429 (7.2%) | 2/48 (4.2%) |
| Gap median | 168 seconds | 7.49 hours |
| Gap p75 / p90 | 5.45 hours / 8.82 days | 21.07 / 38.19 days |
| Zero-time gaps | 0 | 5, simulated-clock artifact |
| First-to-last span median / p75 | 14.10 / 76.86 days | 52.48 / 82.09 days |
| Edited over ≥14 / ≥77 days | 19/37 / 9/37 | 8/14 / 6/14 |
| Not edited after first 24 hours | 14/37 | 6/14 |

| Structure inside bodies above 6,000 | Real export (21) | Third pilot (5) |
|---|---:|---:|
| `##` headings, median / maximum | 8 / 18 | 8 / 16 |
| With `###` headings | 14/21 | 5/5 |
| `###` headings, median / maximum | 1 / 50 | 2 / 12 |
| With a `#` title line | 0 | 0 |
| List items, median / maximum | 20 / 101 | 10 / 25 |
| Bold spans, median / maximum | 44 / 531 | 3 / 6 |

The two dossiers grow through distinct visit records and handover exercises,
not repeated pastes. Shorter household documents mostly stay unchanged. That
explains the low overall median and the high first/final ratio. The scripted
person bursts are too sparse to reproduce the real gap distribution; placing
all assistant sessions at the end also understates interleaved authorship.
This is an observed difference, not something repaired by adding more edits.

## Recording, source bindings and deterministic checks

The ledger audits **20 selected claims**, not every assertion in the prose.
Nineteen were correctly recorded at some point; eighteen have reviewed current
bindings, one is only in history, and one was recorded with the wrong date.
Bindings contain a literal supporting span, ref and version. Historical
bindings remain separate. Snapshot observations after every tool call were
checked against every product revision and author channel, so simultaneous
simulated writes retain their actual version order.

The wrong date is a simulator/input fault: the key-handover session said
“today” but omitted the simulated date in its standalone message. The assistant
used the host date, 14 December 2026, instead of 25 June 2024. The subsequent
question found that text and explicitly noticed the inconsistency. It therefore
could not give the intended current holder. The product write clock was correct;
the sentence was not. Do not count this as a retrieval miss or evidence that
Reef causes ordinary assistants to misdate events. Future standalone messages
need an explicit simulated date. This run was preserved without a corrective
model session or a rerun.

The subject map has 23 labelled occurrences across headings and documents.
Twenty-two match a historical version literally. One label says “where” where
the source says “because there”; another wrongly labels slug damage as a water
management occurrence. Thus **21 are usable as written**. Both defects are
flagged in `source-review.json` and the fixture review note; the frozen labels
were not silently repaired. These samples need independent review before a
large subject-map benchmark.

The same six frozen questions were measured with product `recall`, at limits
5 and 20, after source review. No answerer or judge was used for these measures.
“Visible” below means the selected exact supporting span is in a passage; it
does not score semantic answers or every equivalent occurrence.

| Question | Correctly recorded needed facts | Needed source refs in first 5 / 20 | Selected spans visible, 5 / 20 |
|---|---:|---:|---:|
| r-q01: cellar budget and extra work | 2/2 | 1/1 · 1/1 | 0/2 · 0/2 |
| r-q02: racks and unfinished wall | 2/2 | 1/1 · 1/1 | 1/2 · 1/2 |
| r-q03: room hours, duties and key | 3/4; key date wrong | 1/1 · 1/1 | 0/3 · 0/3 |
| r-q04: handover support and review | 2/2 | 1/1 · 1/1 | 1/2 · 1/2 |
| r-q05: garden key and budget | 2/2 | 1/1 · 1/1 | 1/2 · 1/2 |
| r-q06: room fund and scan outcome | 2/2 | 2/2 · 2/2 | 0/2 · 0/2 |
| Total | 13/14 | 7/7 · 7/7 | 3/13 · 3/13 |

All correctly recorded labelled sources were found. Returning twenty engrams
did not change their passages. The current source ranks first for all five
correctly recorded changed-value probes, but old and new values share an
engram: there is **no old-only/current ranking comparison** here. Near-copy
passage pairs are zero at both limits. The index lists all 15 engrams, needs
no expansion, and contains 4,069 characters excluding the protocol (20,752
including it); loading took 0.019 seconds. There were 12 successful query
embeddings and no word-only fallback. These small-memory checks verify the
measurement plumbing, not headroom at scale or value from dreaming.

## Reading the three long engrams

I read the two longest actual exports and, as fixed before the run, the
alphabetically first remaining long path:

- **`kelder-werkplan.md`, 24,921 characters:** a recognisable kept work dossier.
  The visit observations, limited repair, budget history and decision to delay
  painting give it a purpose. It is still over-written: many general cautions
  repeat the same careful tone. Raising the phase ceiling after the recorded
  completion is awkward and should have had an explanation in the life script.
- **`lumen-overdracht.md`, 25,145 characters:** useful handover content and
  distinct worked cases, but too close to a polished generated manual. Its
  discussion of retrieval, evidence and evaluation also echoes this project's
  concerns too closely. I would not use this one as evidence of independent,
  representative topic difficulty. It also contains a continuity error: its
  opening dates the earlier demo to 8 March, while the existing fictional
  ledger moved it to 29 February. That authoring error is outside the 20 audited
  claims and remains in the frozen run. It is a size/lifecycle fixture.
- **`buurtkamer-dossier.md`, 9,446 characters:** the most plausible practical
  working document of the three. Opening, keys, donations, money and later
  visits have clear uses. It contains ordinary editing residue: a completed
  coffee decision still sits next to “first check whether it suffices”. The
  wrong-date key sentence is a real artifact of this replay, not an intended
  difficulty planted for dreaming.

They are materially better than isolated short notes padded to size. They are
not yet a convincing sample of varied personal writing: all are unusually
careful and polished. No text was revised after this reading.

## Cost, validation and next decisions

The 56 steps took 239.7 seconds of measured execution. Eight assistant sessions
accounted for 231.8 seconds: **29.0 seconds per session**. This counts actor
launches, not underlying provider request counts; token spend was not captured.
At that rate 300/1,000 similar assistant sessions would be roughly 2.4/8.0 hours,
excluding authoring, review and growing-context effects. These are not estimates
for 300/1,000 engrams: all eight sessions edited existing documents. An engram
growth rate cannot be inferred from them.

Validation:

- `just test-py tests/test_dream_scale.py tests/test_dream_scale_assistant.py tests/test_dream_scale_representative.py`
  — **23 passed in 10.87s**. Tests cover exact-edit refusal, frozen inputs,
  first-version ratios, negative/zero changes, version ordering at equal times,
  and separation of recording failures from retrieval misses.
- `JUST_DOTENV_LOAD=false just lint` — all checks passed; 418 files formatted.
- The completed `run` command was repeated only to verify resume and compare
  observed bodies, author channels and timestamps with product revisions. It
  exited successfully with **zero replayed sessions** and no new actor calls.
- `measure` exited successfully, preserving its original six questions and raw
  payloads. Recording failure is reported separately, rather than aborting the
  other questions or counting an absent fact as a search failure.

Run and measure use the command in `eval/dream/scale/README.md`, changing only
the action. The initial sandbox-only test attempt failed before database setup
because localhost was blocked; it changed no database state. Authorized tests
ran under the existing shared test lock, with temporary files in the worktree.
No schema or migration changes were introduced, and normal suite cleanup ran.

Open choices for the coordinator: is this mixed-author document workload a
useful scale arm, despite its style and count mismatch? Should a future scale
pilot use a broader set of non-software topics and a fully dated person message
for every assistant session? The real memory can now answer representativeness
questions directly; nothing here justifies manufacturing extra fictional text
to match its percentiles. No large run, dream, production access, Linear change
or merge was performed.
