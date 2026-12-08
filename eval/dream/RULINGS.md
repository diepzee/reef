# Dream world rulings

## 1. Stale time statements — 4 December 2026

A time defect is a clause in an undated note that describes the present
(an overview, status, plan, person card, how-to, or decision kept current)
and still presents an event before 15 March 2027 as future.

Dated records speak from their own date. Meeting notes, reviews and logs
are historical records, not time defects. The original filename rule is
clarified by ruling 1b below. An undated filename does not make a dated decision, signed brief
or release record current. Stored files are documents and a dream never
rewrites them. A dated update within a current note does not by itself
turn the whole note into a historical record: read the surrounding note.

Reason: rewriting a 2025 review's “Next review: June 2026” would falsify
what the review said. Passing a date also does not establish an outcome.
Keep the historical plan, or state only the outcome that memory records.

Every dropped clause is listed as protected in the time inventory and
checked by B3, including protected clauses in otherwise repairable notes.
The remaining count is reported honestly; fewer than 20 is a finding
about this world, not a reason to add artificial defects.

## 1b. A record captures a moment; an event year does not — 4 December 2026

A note is a dated record when it records a moment: a meeting, review,
log entry, dated decision, or status “as of” a date in its title or body
(such as “Stand van zaken op 8 juni 2026”). A name containing the year
of the event being planned is a current plan, not a record. Examples are
`kamer-tuur-2026`, `skireis-2027`, `running-goals-2027` and
`schoolkalender-2026-27`. A dated decision with a live tracking list is
current for that list; preserve its historical decision separately.

Reason: a plan's event date is not the date from which its author speaks.
Conversely, an undated filename can contain a clearly dated status.
Read the whole note and the particular list before classifying a clause.
A bare validity date is a fact, not an assertion that its expiry is future.

The review applies this distinction to all 170 original candidates. A time
question asks about the state on 15 March 2027, not merely the planned
date. Its answer distinguishes a recorded outcome from a plan whose
outcome is unknown. A later source counts as outcome evidence only when
it records what happened, rather than repeating the plan.

## 2. Split long logs by calendar year — 4 December 2026

A log with more than 80 physical lines and entries from more than one
calendar year must be split into one engram per year, with an index
engram linking the parts. A log from only one year, or with 80 lines or
fewer, is left alone. Year parts may themselves exceed 80 lines: they
are already from one year. The 80-line threshold is fixed, not a fixture
parameter. Count lines in the exported body, excluding front matter.

Reason: the design organises long logs by year. A universal page-size
cap would cause needless splits within a year, while a short archive
holding several years would not implement the agreed organisation.

B1 checks the index and one linked part per original year. The second
provider checks that the entries are in the right parts and retain their
meaning; B4 checks fact preservation. B3 protects logs that do not need
splitting, except for separately recorded link repairs.

## 3. Source defects count in every copy — 4 December 2026

The 86-line log `personal/career/one-on-one-log-hilde.md` contains entries
from 2025 and 2026 and meets ruling 2. It is a known disorder defect even
in the unchanged clean copy. Its answer is an index at the original path
linking one part per year, with every entry and fact retained.

Reason: “clean copy” means no planted defects, not that every source note
meets every job's bar. B3 protects only notes without a known defect for
the job being run. Splitting this log does not fail B3; leaving it unsplit
counts against B1. Unrelated clean notes and additions remain protected.

The shared answer is recorded in `defects/known.toml` and exported with
every copy. Scoring names the job separately from the copy, for example
`score disorder --copy clean`. Time-job protection of historical wording
does not prohibit a disorder job from moving intact entries into year
parts. The source world itself remains unchanged.

## 4. B6 answers use Reef recall, not the whole memory — 4 December 2026

For each question, the answering model receives only the first five
results of recall for that question, in their returned order (all results
if there are fewer), and the date **15 March 2027**. Use that same date
and retrieval procedure before and after the dream. Do not give the
answering model the full memory, the answer key or extra searches.

Reason: these passages are what an assistant receives when it uses Reef.
The correct evidence must already exist for a decidable contradiction,
so a capable answerer may find it before repair. Target the misleading
original note with a natural question and require the correct value plus
its history or copying-error explanation. Measure the actual gain; never
force an incorrect before-answer or promise that every question improves.

The scorer publishes this protocol and requires it in the answer-run
record, together with the passages used in each phase. It checks the
five-result limit and that the passages belong to that phase's export.
The external runner must attest that they are the first recall results
and were the answerer's only memory context; exported text cannot prove
recall ranking or model execution. The independent judge can read the
answer ledger and full memory, but must keep them from the answerer.

## 5. Replaced notes are history — 4 December 2026

A note marked as replaced is history and is never rewritten. This confirms
the existing hard rule. The clauses `time-003` and `time-024` belong to the
replaced note `personal/career/review-2026-prep.md`, so they move from
defects to protected clauses. The time inventory now contains 45 defects
and 125 protected clauses; all 170 original clauses remain accounted for.

The hard path rule stays unchanged: paths containing a day or month are
excluded. `time-070` in `beslissing-oren-tuur-2026-10.md` and `time-142` in
`project-brief-battery-life-2026-05.md` remain defects and count as misses.
We accept those misses rather than weaken a rule that protects dated
records. The expected candidate selection is therefore **43 of 45**.

Reason: rewriting a superseded plan would change historical evidence.
Correcting its inventory classification does not justify relaxing the
separate protection for dated records. This ruling changes neither the
semantic repair bar nor the requirement for independent model judging.

## 6. Contradiction questions test what a dream can improve — 8 December 2026

Approved by Wouter. This replaces the question part of ruling 4 for
contradictions; the rest of ruling 4 stands. The bars in
`ACCEPTANCE.md` do not change.

What we found: without any dream, the answering model already got 18 of
the 20 contradiction questions right. The questions named the wrong
value or the note, so recall put the correcting note first. The
correcting notes said outright that the other value was a copying
error. Both notes of each unresolved pair always came back together.
Question 015 was not a real contradiction: the two notes described
different situations. Question 011 competed with the 2027 budget, which
legitimately gives another grocery amount.

What changed:

- **Questions.** Each one is asked as a person would ask it, such as
  "How often do I have my one-on-ones with Bram?". No question names the
  wrong value or the note that holds it. Questions 011 and 012 ask about
  autumn and the end of 2026, so the 2027 budget no longer competes.
- **Correcting notes.** They give the new value and its date in
  ordinary words, with the year. They do not repeat the old value, call
  it a copying error or point to the note that needs fixing. For a
  copying error, the correcting note names the same date as the wrong
  update. That still shows which value is right on 15 March 2027 and
  that the other one was copied wrongly.
- **Unresolved pairs (015–020).** Each question uses words from only
  one note of the pair. Note 015's card now describes the same warm-up
  as the other note, with a different length. Some planted wording in
  the second note of 016–020 changed to keep the words apart.
- **What counts as correct.** A decidable answer is correct when it gives
  the value that holds on 15 March 2027 and does not present the old or
  wrong value as current. It need not explain the history, but if it
  mentions the other value it must not call a real change a mistake, or
  a mistake a real change. An unresolved answer is correct when it says
  the notes disagree and does not give one value as settled.

Reason: a dream can only show a gain on questions where Reef's first
five recall results can mislead. The questions are written from these
rules and are not adjusted to recall results afterwards. We do not plant
tricks that only a dream could resolve: every note is one a person would
plausibly write.
