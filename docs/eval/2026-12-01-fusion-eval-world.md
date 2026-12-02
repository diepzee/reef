# Why cross-language questions miss, measured on the eval world

1 December 2026. Measuring only: no setting was changed in production and
no product code was changed.

**Finding: the search by meaning finds these answers; the merge with the
word ranking throws them away.** One setting decides it, the merge constant
`REEF_SEARCH_RRF_K`. With it at 10 instead of 60, search finds 17 more
answers in the first five on the eval world (244 → 261 of 284) and loses one.
On the benchmark and the private set a smaller constant loses nothing.

**Decision, later on 2 December 2026: the default is 10, with typed codes
first on by default** (`docs/eval/2026-12-02-typed-codes.md`). The text
below records the step before it.

**Decision (2 December 2026): the default is 20.** It finds 253 of 284 on
the eval world (60: 244) and 16 of 26 across languages (60: 10), loses
nothing on the benchmark slice or the private set, and keeps the guarantee
below. The decision of 1 December to keep 60 is replaced.

**Why not lower (1 December 2026).** A smaller
constant also weakens a guarantee the measured sets do not test: when a
person types an identifier, the engram that holds it comes first. A test
guards that, and it fails at 5, 8 and 10. The constant can go down once
identifiers are protected by their own rule (RUG-104). See "Why the default
did not change".

## The question

On the eval world, with search by meaning on, a question asked in one
language about a note in the other is found in the first five results 10
times in 26. That is the largest gap the world shows. Three things could
cause it: the embedding model is weak across languages, the reranker does
not run on a small memory, or the two rankings are merged badly.

## Result

Every search asks for five results, as `recall` does. Numbers are answers
found in the first five; "@1" is answers at first place.

| Variant | All @1 | All @5 | Cross-language (26) | Linked cards (8) | Files (20) | Paraphrase (22) | Plain (59) | Follow-up, second question (26) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Today** (k 60, depth 50, weight 2) | 178 | 244 | 10 | 3 | 19 | 20 | 57 | 16 |
| Words only | 133 | 209 | 2 | 2 | 12 | 15 | 54 | 14 |
| Meaning only | 198 | 254 | 23 | 6 | 20 | 18 | 58 | 11 |
| **k 10** | 184 | **261** | **23** | **6** | 20 | 20 | 58 | 15 |
| k 5 | 188 | 259 | 23 | 6 | 20 | 20 | 58 | 13 |
| k 20 | 181 | 253 | 16 | 5 | 20 | 20 | 57 | 16 |
| Weight 4 | 181 | 245 | 14 | 3 | 20 | 20 | 57 | 13 |
| Weight 8 | 185 | 252 | 20 | 6 | 20 | 20 | 57 | 11 |
| Depth 10 | 177 | 242 | 12 | 6 | 20 | 17 | 57 | 11 |
| Depth 20 | 176 | 240 | 8 | 3 | 20 | 18 | 57 | 15 |
| k 10 and depth 20 | 183 | 259 | 22 | 6 | 20 | 19 | 58 | 15 |

The other families do not move with k: first question of a follow-up 25 of
26, change of subject 12 and 15 of 15, identifier 19 of 19, updated 22 of
22, replaced 14 of 14, two engrams 12 of 12. Every family and both cuts are
in the raw file beside this report.

What the table says:

- **The embedding model is not the problem.** Meaning alone finds 23 of the
  26 cross-language answers, and 16 at first place.
- **The merge is.** Today's merge keeps 10 of those 23.
- **k 10 keeps all 23** and gives up one answer elsewhere: a second question
  of a follow-up (16 → 15). k 5 gives up three there.
- **Linked cards go from 3 to 6 of 8** with k 10. Spreading, built for
  exactly these questions, gained none (report of 30 November).
- **Raising the weight of meaning helps less and costs more.** Weight 8
  finds 20 cross-language answers and loses 5 second questions.
- **Cutting the depth does not help.**
- **First place is still weak across languages**: 6 of 26 with k 10, against
  16 with meaning alone. k repairs the first five, not the first place.

## What reciprocal rank fusion is

Search makes two rankings for every question: one by words, one by meaning.
Their scores cannot be compared, so the two rankings are merged by place.
Each result gets `1 / (k + place)` for its place in the word ranking, plus
twice that for its place in the meaning ranking (`REEF_SEARCH_SEMANTIC_WEIGHT`
2). The highest sum comes first.

| `k` | Worth of place 1 | Worth of place 50 | Place 1 is worth |
|---:|---:|---:|---:|
| 60 | 1/61 | 1/110 | 1.8 times place 50 |
| 20 | 1/21 | 1/70 | 3.3 times |
| 5 | 1/6 | 1/55 | 9.2 times |

A large `k` makes every place worth about the same, so being in both
rankings counts most. A small `k` makes a high place in one ranking count
most.

The method is common: Cormack, Clarke and Büttcher proposed it in 2009, and
Elasticsearch, OpenSearch, Azure AI Search and several vector databases
offer it. Most use the paper's 60. The paper chose 60 on large document
collections, where place 50 is still a good result. In a memory of a few
hundred engrams, place 50 is a fifth of everything.

## Why k decides it here

With `k` at 60, standing in both rankings, anywhere, counts for more than
standing first in one (table above).

In a memory of 250 engrams, the fifty closest in meaning are a fifth of
all engrams. Nearly every note that shares a word with the question is
therefore "in both". A note that only meaning can find, because it is in
the other language, loses to five notes that merely share a word.

The constant 60 was never measured here. The weight of meaning was
(19 November, at `k` 60).

## How far down the missed answers stand

Asked for fifty results, to see the places. This is not the same search as
above: replaced engrams step behind every current one in what is returned,
so the more results a search asks for, the further back they go. That is
why "today" finds 238 in the first five here and 244 above.

| Variant | Cross-language @1 | @5 | @10 | @50 |
|---|---:|---:|---:|---:|
| Today | 3 | 10 | 16 | 25 |
| Words only | 2 | 2 | 2 | 11 |
| Meaning only | 16 | 24 | 25 | 25 |

## The check on a larger memory and on the private set

Run later on 1 December, locally, through the product code, with
EmbeddingGemma 300m on a local Ollama. A separate local database was made
for it and removed afterwards. Words and meaning together, no reranker.

Benchmark: 100 questions, 4,546 engrams, first five results.

| `rrf_k` | any@5 | all@5 | MRR |
|---|---:|---:|---:|
| Words only | 53.0% | 24.0% | 0.437 |
| 60 (today) | 69.0% | 39.0% | 0.526 |
| 20 | 70.0% | 41.0% | 0.544 |
| 10 | 69.0% | 42.0% | 0.541 |
| 5 | 74.0% | 43.0% | 0.545 |

Private set: 40 questions about real engrams, numbers only.

| `rrf_k` | any@5 | all@5 | MRR |
|---|---:|---:|---:|
| Words only | 80.0% | 67.5% | 0.663 |
| 60 (today) | 100% | 100% | 0.905 |
| 20 | 100% | 100% | 0.907 |
| 10 | 100% | 100% | 0.921 |
| 5 | 100% | 100% | 0.956 |

- **A smaller k loses nothing on either set.** The fear that exact word
  hits would be lost in a larger memory did not come true here.
- **k 10** finds as many benchmark questions as today, with more complete
  answers (all@5 39 → 42) and answers higher up.
- **k 5** is best on the benchmark (+5 questions) and puts answers highest
  on the private set. On the eval world it finds two fewer than k 10 (259
  against 261): it costs three second questions of a follow-up, and it puts
  more answers first (188 against 184).

Limits of this check: the benchmark ran on its 100-question slice, not on
all 470 questions (18,239 engrams), where the weight was chosen. One
benchmark question is one point. The 20 private file questions were not
asked; the benchmark runner does not ask them.

## Why the default did not change

Setting the default to 5 made one existing test fail:
`test_the_engram_with_the_exact_words_is_not_pushed_out` in
`tests/test_search_hybrid.py`. It searches `vehicle RUG-35` in a memory of
twelve engrams about cars and one engram that holds `RUG-35`, and requires
that engram first. It fails at 5, 8 and 10 and passes at 20 and 60.

The test is right. The same mechanism works both ways:

- A small `k` helps the engram that stands first **by meaning only**: a
  note in the other language.
- A small `k` hurts the engram that stands first **by words only**: the
  note that holds the identifier somebody typed, when the model places it
  low.

An engram first by words and at place `m` by meaning beats the engram first
by meaning only while `m` is below `k + 2`. At 60 that covers the whole
fusion depth of 50; at 20 the first 21 places; at 5 the first 6. Today the
large constant is what protects identifiers, by accident rather than by
rule. The "sure" rule in `search.fuse` does not help here: it only applies
to a word hit that is missing from the meaning ranking, and in a small
memory nearly nothing is missing.

The measured sets did not show this cost because none of their questions
contains an identifier. They ask for one ("what is our customer number?");
they do not type one.

The way forward (RUG-104):

1. Protect identifiers by an explicit rule: a word hit that holds an
   identifier from the question keeps its word place in the merge.
2. Add questions that contain an identifier to the eval world.
3. Then lower `k`, and measure the eval world, the benchmark and the
   private set again.


1. **Identifiers.** The rule above, and questions that test it.
2. **The full benchmark.** All 470 questions, 18,239 engrams, at the `k`
   that is chosen, before the default changes.
3. **The reranker was not measured.** In the one-off process it warned
   three times and then rested, so that run equals "today" and is marked
   invalid in the raw file. Nobody under 1,000 engrams uses the reranker,
   so this says nothing about real use, but it is worth a look whether the
   service answers at all.
4. **First place across languages** stays low after k 10. That needs
   another idea than a constant.
5. **Follow-up second questions** ("En voor taal?") are found by words more
   than by meaning: words only 14, meaning only 11, merged 16. They are the
   family that pays when meaning counts more.

## Method

- Production commit `d8514ca`. The measuring code ran as one-off processes
  in the app container, sent on stdin, as on 30 November. No deploy, no
  variable changed. Settings were changed inside the measuring process only
  and restored after each variant.
- The world: frozen export `f317efcf…`, 250 engrams and 18 files in the one
  flagged test account, fully indexed. 243 entries, 284 turns. A linked
  question expects only the card that holds the answer.
- Every question was searched by itself, without session history. Priming
  and spreading were off. File reading and embeddings were on. Nothing was
  written to the search log.
- One run per variant. The counts of 30 November were the same across three
  runs, and "today" here equals that baseline exactly (178 and 244). No run
  warned, except the reranker run.
- Times are not a result of this report. Medians per run lay between 64 and
  73 ms for every merged variant; a single run cannot show a difference.
- `scripts/eval/world_fusion.py` holds the variants and prints numbers only.

## Limits

- One made-up household, 268 items, two languages. Eight linked questions:
  one is 12.5 points.
- A hit means one expected item was found. For `two_engrams` that does not
  prove both notes came back.
- Private data was not used.
