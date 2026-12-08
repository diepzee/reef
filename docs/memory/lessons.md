# Lessons from the memory work

What worked and what did not, November and December 2026. Read this
before starting the next memory feature.

## 1. Check that the questions fail without the feature, before you build it

This is the main lesson. Three times, a feature was built or designed
before anyone checked that its questions had room to improve.

| Feature | Without the feature | Room to improve | Cost |
|---|---|---|---|
| Dream job 1, bring time up to date | 18 of 18 time questions right | **None** | Built, reworked, measured over four days; then parked |
| Dream job 2, contradictions | 15 of 20 right; 19 of 20 with only the right notes | **4 of 20**, target 6 | Questions rewritten; parked before build |
| Priming and spreading | 16 of 26 follow-ups, 3 of 8 linked | The misses started too low for a bounded lift | Built and measured; switched off |

Job 1 met its own bars badly (64% repair, 50% correct), but the bigger
finding came last: the independent answerer already answered every time
question right before the dream. A perfect job 1 could not have improved
an answer.

**What worked instead: RUG-37 phase 2 (Gemini for poor scans).** The
acceptance criteria were written first, on 8 December 2026, and their
first two lines were the cheap check: write at least ten fair questions,
and show that Reef's stored text lacks the answer for at least 80% of
them. Only 12 questions could be written and 9 of 12 (75%) tested the
gap. The badly read PDFs came down to about 12 documents, half of them
with nothing worth reading. Wouter dropped phase 2 the same day. **The
check took a few hours and stopped a build that would have taken about a
week.**

**The rule now** (the freeze comment on RUG-20 and its children):

1. Write the questions the feature is for, as a person would ask them.
2. Answer them without the feature, through Reef's normal path (the
   first five `recall` passages to an independent answerer).
3. Answer them again with only the right notes ("oracle").
4. Count the questions that are wrong without and right with the oracle.
   Build only if that number meets the target you set before looking.

## 2. Questions must not leak the answer

The first contradiction questions named the wrong value or the note, and
the correcting notes called the other value a copying error. Recall then
put the correcting note first, and the answerer got 18 of 20 right
without a dream. Ruling 6 (8 December) rewrote them as a person would ask.
The eval world learned the same earlier: three attempts at
model-written questions gave riddles nobody asks. Facts first, questions
from facts, and the writer never reviews its own work.

## 3. A good answering model does most of the work, once recall finds the notes

Contradictions were resolved by the answerer from dates already in the
notes. Unresolved pairs always came back together, and the answerer said
they disagreed. Stale plans were read correctly against today's date. So
the leverage is in **finding** the right notes, not in rewriting them.

## 4. The biggest gain was a constant

Lowering `rrf_k` from 60 to 10 found 17 more answers out of 284 on the eval
world (244 → 261), 13 of them across languages, and doubled the linked
cards (3 → 6 of 8). No self-organising mechanism gained anything. The
first question for any miss: does the meaning ranking already find it,
and does the merge throw it away?

## 5. Measure with the product's own code, in the real place

- Measurements ran through `search_engrams` itself, not a copy.
- File reading looked fine locally; in production, files took 45 of 50
  places by meaning and engram questions fell from 38 to 29 of 40. The
  fix (at most three files in five) came from that measurement.
- The reranker setting that works on a laptop (two passages of 2,000
  characters) took 32 seconds on Railway.

## 6. Use data does not appear by itself

Activation, associations, dormancy and the dream's own search check all
need records of use. Assistants answer from `recall` passages and rarely
open an engram, so production had 2 usage rows against 91 searches in ten
days. Any future mechanism that learns from use must start by showing that
the use exists.

## 7. A model should decide, and code should write

The first real run of job 1 (7 December) let the model rewrite text: it
fixed 6 of 45, reversed meanings, misread Dutch as English, and spent the
whole daily budget on one space. The rework let the model return only a
status and had code write a fixed label. Nothing could be lost, and cost
dropped. It still missed the bars, which pointed back to lesson 1.

## 8. What worked well and should be kept

- **One switch per mechanism, off by default, with numbers deciding.**
  Nothing that failed its gate reached anyone.
- **Row security for everything,** including the worker and search; totals
  across people only through functions that return numbers.
- **Journal and undo before any automatic change.**
- **Acceptance criteria written before code,** with "stop and tell Wouter"
  when a bar cannot be met, rather than moving the bar.
- **An independent judge from another provider** for anything a model
  produced.
- **Private material stays outside git**, and reports carry numbers only.

## 9. Keep the design document current

`memory-engine.md` was canonical on 28 November and fell behind within a
week: the dream model's job changed, two jobs were parked, phase 2 was
dropped, and the redesign was frozen. The part pages in this folder list
each place where it disagrees with the code. Update the spec when a
decision lands, not after.
