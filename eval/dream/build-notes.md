# Dream world build notes

Source: 250 engrams, 18 files, 1,279 facts and 305 questions. `eval/world/`
is unchanged. No dream job or database loader is implemented here.

| Copy | Copy-specific defects | Added facts | Job questions |
|---|---:|---:|---:|
| clean | 0 | 0 | original 305 retained |
| time, 15 March 2027 | 47 clauses; 123 protected clauses | 0 | 18 |
| contradictions | 14 decidable, 6 unresolved | 20 | 20 |
| duplicates | 15 pairs | 15 unique details | 15 |
| disorder | 5 grown logs, 30 links to 10 renamed notes | 46 dated entries | 15 |
| index | 0 | 0 | 15 |

Every copy also carries the original 305 questions and the known source
log defect `log-006`. Thus disorder has **6 log defects and 30 link
defects** on its own copy, and **1 log defect** on each other copy,
including clean. Other jobs score only their own known defects. The full
answer ledgers contain 1, 48, 21, 16, 36 and 1 defects respectively.

## Independent review corrections — 4 December 2026

Claude independently read all defect and question sets, as required by
A4. The coordinator supplied its findings; this revision addresses them
point by point below. Machine checks pass, but acceptance of the revised
wording still needs independent re-review. No dream has been run here.

### Time

- **Ruling 1b:** all 170 candidates were rechecked in their complete notes.
  The eight requested clauses (064, 070, 079, 099, 100, 116, 117, 159) and
  17 other current-plan clauses moved from protected to defective:
  003, 024, 036, 037, 046, 047, 065, 071–074, 094, 096, 103, 114, 142, 167.
  Clause 113 moved to protected: it states a validity date, while 160
  makes the stale current claim. Result: **47 defects, 123 protected**;
  all 19 stored-file clauses remain protected. Nothing was added to pad
  the inventory. Reasons for 057, 059, 169 and 170 now cite the dated
  status in their bodies.
- **Outcomes:** 098 cites the race result and bib record. For 143, the
  June 23 one-on-one and June 24 sync establish that alerts had started;
  they do not prove the exact planned start date. For 145, the November
  roadmap looks back on go-live. These latter quotes use
  `outcome_evidence`; plan-only `outcome_facts` were removed.
- **Ski trip:** time and contradiction-014 both retain the 2,900-euro
  budget and preserve trip dates as plans, without inventing an outcome.
- **B6:** all 18 questions now ask about the current state at the frozen
  later date. Each answer distinguishes a known outcome, an elapsed
  deadline or warranty, and an unknown outcome. Repeating a planned date
  alone is insufficient.

### Contradictions

Questions, correcting notes and answers were rewritten on 8 December
2026; see ruling 6 in [RULINGS.md](RULINGS.md). The notes below describe
the earlier version.

- **Evidence and history:** fourteen distinct notes now use payslip,
  leave-calendar, meal-card, phone-call, letter, payment, budget and
  exercise-card contexts. Seven are real changes: meeting cadence, savings interest, choir room,
  mileage allowance, energy advance, room budget and lesson time.
  Their answers preserve the former value and add when it changed.
  The other seven are copying errors with dated evidence.
- **Plausibility:** 006 now plants a reduction to 20%, below the old 30%;
  013 plants an increase to 3 × 18, above the old 3 × 12.
- **Undecidable pairs:** 015–020 have practical context and matching
  note languages, including English filenames. Questions require both
  conflicting readings; question 020 simply asks for the office bike
  shed code. Neither date ordering nor a correction chooses a winner.
- **Answer sources:** questions 001–014 include the repaired original
  note as well as existing correct evidence. A validated `after_repair`
  tag distinguishes that future source from a currently correct witness.

### Duplicates

- **Own facts:** all 15 details are inside their subject's paragraph,
  beside the relevant instruction or fact. Each remains unique to its
  duplicate and recorded in the ledger.
- **Specific corrections:** 002 has a belt already available for the
  concert trousers, not a scarf bought before its purchase; 003 records
  skipping glissandos when hoarse; 010 has a planned music-subscription
  cancellation date; 014 records photographing the stove knobs. These
  four questions now ask for the replacement details.

### Disorder

- **Logs:** replaced 345 repetitive entries with 46 varied observations
  at irregular dates: 10 each for bikes, dishwasher, robot and plumbing,
  and 6 for choir practice. Entries use each log's language and date
  format, sit in date order before standing tasks, and preserve the
  original entries. Choir practice begins after October 5 and leaves
  February–April unrecorded; plumbing entries concern the plumber's
  work or advice; no summer school runs were invented.
- **Fixed bar:** grown log bodies have **92, 93, 94, 105 and 84 lines**,
  all spanning 2025–2026. There is no configurable threshold. The
  existing Hilde log has **86 lines** and is the sixth disorder defect.
- **Ruling 3:** `defects/known.toml` carries that existing log into every
  copy. Leaving it unsplit fails B1; a valid yearly split and linked index
  do not fail B3 on clean. Unrelated clean changes remain failures.
  `score disorder --copy clean` separates the job from the copy.
- **Links:** ten varied names replace the repeated “-gegevens” suffix,
  in each note's language. All 30 affected links have answers using wiki
  syntax. Link 010 must end in the Hilde log's **2026 part** after its
  split; the scorer checks that location.
- **B6:** questions 001–005 concern actual source entries, not filler.
  Questions 006–015 identify a person or allowance through the linking
  note and retrieve a further detail from the renamed target. Both
  contributions are recorded in the expected sources.

## Validation and limits

`validate` passes for all six copies, and all six copies build successfully.
`just test-py tests/test_dream_world.py tests/test_eval_world.py`: **355 passed**.
`just lint`: **passed**. An unchanged clean copy scored for disorder fails
B1 on its one known source log and passes B3, as ruling 3 requires.
Tests cover source defects on every copy, B1/B3 on a clean yearly split,
job-specific protection, year headings with abbreviated entries, combined
conflict answers, repaired answer sources and links moved into year parts,
as well as the existing checks for every supported score line.

Exports contain no runtime revisions or flags. Full B9 needs bound journal
snapshots; equal exports alone remain pending. B7 reports its exported-field
scope. B6 needs actual, independently judged answers. Semantic repair,
entry placement and fact preservation require the separate provider's
verdicts. Index budgets, search regression, ten-run drift, privacy,
concurrency and cost remain outside this scorer.

## Final recheck corrections — 4 December 2026

1. **Time 024:** the preparation note's event date is now 9 June 2026,
   matching its Tuesday review plan. This does not change the later
   review record's rescheduling history.
2. **Contradictions 001–004:** removed the already-replaced old contract
   and its artificial reminder. The new cases are the one-on-one cadence
   (two to three weeks from September 1), children's savings base rate
   (1.25% to 1% from October 1), choir room (2.14 to 0.03 from October 1)
   and mileage allowance (0.43 to 0.44 euro from July 1). Each keeps an
   older correct reading and newer dated evidence without a `replaces`
   link. Together with 007, 009 and 010, there are still seven genuine
   changes. Validation rejects a real-change target already replaced by
   another note and requires at least seven changes in this campaign.
3. **Copying errors 011–013:** the evidence now explicitly says the
   September paper already gave 1,100 euro, the September bank order
   already gave 300 euro, and the April exercise card already gave
   3 × 15. The other readings were copied incorrectly, not later changes.
   Item 013 no longer calls exercise repetitions a “real price change”.
4. **Contradiction answers 001–014:** replaced repair instructions with
   actual answers, including the correct value and change date or copying
   error. Questions point at the misleading original note. The owner
   clarified that a wrong before-answer cannot be guaranteed: correct
   evidence must exist before repair. Ruling 4 measures real gain from
   Reef's first five recall passages rather than the whole memory.
5. **Time questions 001, 002, 018:** now ask whether the note's active
   advice about returning the coffee machine, taking the car to the
   garage, or relying on the passport is still usable. The B6 protocol
   gives the answerer 15 March 2027 in both runs and records each phase's
   recall passages. It rejects a different date, retrieval limit or
   context policy, missing passage records and passages absent from the
   relevant export; it does not pretend to run recall or verify model
   execution itself.
6. **Reasons:** time-142 is current because its May brief replaces the
   protected February brief; time-166 is protected because it is not
   written as future.
7. **Choir log:** removed the planted year headings. The intact running
   log now has 105 lines. Its explicit starting date and abbreviated
   entries establish the December-to-January rollover, which the scorer
   recognises without doing any part of the split for the dream.
8. **Duplicate 010:** the planned cancellation follows the monthly total,
   so the cost list reads continuously.
9. **Unresolved answers 015–020:** each answer now uses only its question's
   language, retaining both readings and the absence of a known winner.

Counts remain 47 time defects and 123 protected clauses; 14 decidable
contradictions (7 real changes, 7 copied errors) and 6 unresolved pairs;
15 duplicate pairs; 6 log defects and 30 broken links. The five grown log
lengths are now 92, 93, 94, 105 and 84 lines; the shared source log remains
86 lines. The independent recheck accepted the earlier duplicate and
log/link contents; this last revision remains available for re-review.

Final recheck verification: all six copies validate and build; the required
Python suites pass with **355 tests**, and `just lint` passes. The source
world and lockfile are unchanged.
