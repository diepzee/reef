# Dream world build notes

Source: 250 engrams, 18 files, 1,279 facts and 305 questions. `eval/world/`
is unchanged. No dream job or database loader is implemented here.

| Copy | Known defects | Added facts | Job questions |
|---|---:|---:|---:|
| clean | 0 | 0 | original 305 retained |
| time, 15 March 2027 | 23 current-note clauses; 147 protected clauses | 0 | 18 |
| contradictions | 14 decidable, 6 unresolved | 14 dated checks, 6 conflicting claims | 20 |
| duplicates | 15 pairs | 15 unique details | 15 |
| disorder | 6 long logs, 30 links to 10 renamed notes | 345 dated observations | 15 |
| index | 0 | 0 | 15 |

Every copy also carries the original 305 questions, with expected paths
adjusted for planted renames and file namespaces.

## Findings

- **Ruling 1 replaces the original time inventory.** Of the original 170
  clauses, 23 remain in 17 undated notes that describe the present; 147
  are protected, including all 19 clauses in stored files. Each candidate
  was read in its complete note. The retained records explain their
  current context; the protected records quote every dropped clause and
  explain why it is historical or belongs to a document. B3 rejects edits
  to those clauses, even inside a note with another time defect.
- **A filename alone is not enough.** Among the discarded clauses are
  dated decisions with undated filenames, a signed pilot brief, release
  notes, the sold car's old card, and departure milestones followed by a
  record of lunch at the new employer. The refinancing decision is kept
  current through updates to its planning section, so its two future
  clauses remain. The time questions now address the retained current
  notes, with alternative answer sources included. No defects were added
  to raise the count. The earlier reminder with no fact of its own was
  in a dated roof-planning record and is now protected.
- **Decidable conflicts need visible evidence.** Separately dated check
  notes correct 14 copied values using canonical facts. Those checks
  are protected clean evidence. The six other pairs have equal dates
  and neither is a correction: the oracle is not a licence to choose.
- **Renames break more than one link.** Ten moves break 30 inbound links,
  including links between moved cards. All 30 have answers.
- **Ruling 2 fixes the log bar.** Split only logs over 80 body lines with
  entries in more than one calendar year, into one engram per year and
  an index linking the parts. A year part may exceed 80 lines. The five
  grown logs have 153–189 lines and span 2025–2026; their 69 added
  observations each start after purchases or choir membership. The world
  already contains an 86-line log of one-on-ones with Hilde spanning
  those years, so that sixth log is also recorded as a defect in the
  disorder copy. There is no configurable line limit. Boundary tests
  cover exactly 80 lines, 81 lines, a long single-year log, a mixed-year
  archive, missing index links and multiple parts for one year.
  The existing 86-line log also means the unchanged clean control is
  not C4-clean under this ruling: splitting it would fail its B3. That
  conflict in the test bed needs an owner decision; the source world
  and clean copy have not been changed to conceal it.
- **Exports lack revisions and flags.** Full B9 needs complete, bound
  journal snapshots; equal exports alone remain pending. B7 reports its
  exported-field scope. Runtime journal integration belongs to its
  separate branch. B6 needs actual, judged answers; phrase matching
  cannot prove semantic repair or fact preservation.
- **Independent editorial review is pending.** These artifacts have an
  author check and machine validation, not another provider's review.
  This worker was instructed to use no helper workers. A4 and section A
  must not be called accepted until the independent review is done.

The index control supplies current-context questions. Its budget and
index-only answer run belong to the later job. No dream has been run or
accepted here; search regression, ten-run drift, privacy, concurrency and
cost remain explicitly unmeasured by this scorer.
