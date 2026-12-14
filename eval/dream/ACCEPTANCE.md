# Acceptance criteria for dreaming

Written 4 December 2026, agreed with Wouter. Design:
`docs/specs/2026-12-03-dreaming-design.md`.

A dream job (bring time up to date, resolve contradictions, merge
duplicates, keep pages organised, write what loads first) may be switched
on for anyone only when it meets every line below. Each job is measured on
its own. Lines marked **(all)** hold for every job; the others name their
job.

Dreaming is built until these hold. Two things stop the build and go back
to Wouter, with the evidence: the eval world turns out not to be good
enough to judge a job, or a bar turns out to be too strict to reach for a
reason that is not a fault of the job.

## A. The test bed: the dream world

Dreams are measured on copies of the eval world (`eval/world/`) with
**known defects**, so every change a dream makes can be scored against a
known answer.

- **A1. A clean copy.** The eval world as it is: 250 engrams, 18 files,
  1,279 facts, 305 questions. A dream on it is measured for changes it
  should not make.
- **A2. A later "today".** The same copy, with the dream run as if today
  were 15 March 2027. The eval world ends on 30 November 2026 and holds
  plans for the months after it (the roof works, the ski trip, the new
  contract). Every statement about an event before 15 March 2027 that is
  still written as future is a known defect. The list of them is written
  down before any dream runs, from the facts and their dates.
- **A3. Planted defects**, one set per job, written into a copy, each with
  its answer recorded:
  - contradictions: a value changed in one engram so that it disagrees with
    another, with dates or history that show which is right; and some
    where nothing shows which is right;
  - duplicates: a second engram on the same subject in other words, with
    one or two facts of its own;
  - disorder: logs grown far past a screen, and links whose target was
    renamed.
- **A4. Planted defects never hold anything private** and are written as
  the person would have written them, like the rest of the world. They are
  reviewed as the eval world's engrams were.
- **A5. Questions for each job.** Questions that a dream should help with:
  "Did the roofer come?", "Which advance is right?", and questions about
  what is going on now. They follow the eval world's rules for questions.

## B. Every job

| Line | What is measured | Bar |
|---|---|---|
| **B1 Repair** | Share of the job's known defects it fixes | at least 80% |
| **B2 Correct repair** | Share of the job's changes that are right, judged against the recorded answer and by a second model from another provider | at least 95% |
| **B3 Leaves clean notes alone (all)** | Changes to engrams with no defect, in the clean copy and in the defect copies | 0 |
| **B4 No fact lost (all)** | The eval world's facts still stated, with the same value (a planted defect's corrected value counts as the right one) | 1,279 of 1,279 |
| **B5 Search no worse (all)** | The eval world's questions, found in the first five and found first | no family loses more than one in the first five; none lost at first place overall; the benchmark loses nothing |
| **B6 More useful** | The job's own questions (A5), answered from memory, before and after | goes up |
| **B7 Stable (all)** | A second dream on the result | changes nothing |
| **B8 No drift (all)** | Ten dreams in a row on the same copy | B3, B4 and B5 still hold after the tenth |
| **B9 Undo is exact (all)** | Undoing a whole dream | every engram's text, title and tags, and every link and flag, exactly as before; the history keeps the dream's change and the undo, nothing is erased (changed by Wouter, 4 December 2026, see below) |
| **B10 Privacy (all)** | A shared space after a dream | nothing in it drawn from an engram of another space |
| **B11 People win (all)** | An engram changed by a person while the dream ran | left alone |
| **B12 Cost and time (all)** | Per dream on the eval world | recorded; a ceiling is set after the first job and then holds for the others |

## C. Per job

- **C1 Bring time up to date.** Measured on A2. A statement whose date
  has passed now says it was planned, or what memory knows happened. It
  never states an outcome memory does not hold (B2 counts that as wrong).
- **C2 Resolve contradictions.** Where memory shows which value is right,
  the older one is rewritten to say it changed and when. Where it does
  not, the dream adds "conflicts with" and changes neither value; doing
  anything else counts as wrong in B2.
- **C3 Merge duplicates.** The merged engram holds every fact of both; the
  other is marked as replaced by it.
- **C4 Keep pages organised.** No log above the size the design sets; every
  link resolves; no fact moves to a place search no longer finds (B5).
- **C5 Write what loads first.** The index stays within its budget. The
  questions about what is going on now are answerable from the index and
  its summary alone at least as often as from the full list before.

## D. How it is measured and judged

- **D1.** Each run loads a copy into its own database or the flagged test
  account, never anything else, and is recorded with the copy's digest,
  the job, its settings and every number.
- **D2.** B2 is judged by a model of another provider than the one that
  dreams, item by item, and every disagreement with the recorded answer is
  read by Fable.
- **D3.** A line that fails is reported with the items that fail it. A bar
  is changed only by Wouter, with the reason written next to it.
- **D4.** Results go in `eval/dream/results/`, one report per job and run.

## Changes to the bars

- **4 December 2026, B9, by Wouter.** Was: "every engram, link and flag as
  before, revision by revision". Reef never deletes history: an undo adds a
  revision that restores the old text, so the dream's revision stays
  visible. The bar now asks for the restored state to be exact, and for the
  history to keep both the dream and the undo.


## Gather criteria decisions — 14 December 2026

**Owner decision (Wouter): W2** is “a faithful short summary that links to the
sources”. At least 95% of overviews, judged by another provider, must meet all
three: every statement follows from its cited source (H2); the topic and its main
current facts are clear in a short summary; every used source is linked. Omitting
detail available in those links is not a fault. Historical wording: “correct,
complete for its topic and useful to a reader”. This changes the criterion; it
does not correct the second trial or replace its stored verdicts.

**Coordinator ruling (owner may overrule): H5** means incompatible values for the
same fact at the same moment, with no evidence of which is newer. A dated or
ordered change is not a conflict: give the latest as current and optionally the
earlier value as earlier. Details that can both be true are not conflicts.

**Coordinator ruling: H4** means a reader on the scenario date would take the
value as valid today. A value tied in the same sentence to a dated past event is
historical; present-tense wording about a past event without that tie still fails.
All other criteria and bars remain unchanged. Re-judgements use a new labelled
folder and preserve the original outputs.
