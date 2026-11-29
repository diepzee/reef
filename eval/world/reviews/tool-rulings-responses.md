# Responses to tool-rulings, round 1 (Sol)

## 1. [blocking] Ruling 12: evidence of the specific draft. Partly fixed, partly rejected.

**Fixed.** A review item now counts as a dropped question only when the
record that names it is that unit's own record. The id's unit must also
have a drafts file. So `plain-a-07` in a `follow_up-a` record fails, and so
does `plain-b-07` in a `plain-a` record. In the real world all 81 such items
stand in their own unit's record, so the count stays 81.

**Rejected: tying the id to one specific draft.** A draft has no question
id. It has `slot`, `from`, `brief`, `why` and `text` (plan section 3). Once
a question leaves the questions file, nothing in the world links its id to
a draft:

- Question numbers do not follow the order of drafts. In 11 of 12 units
  with questions, at least one live question's number differs from its
  draft's place.
- Drafts move to other slots, and some dropped drafts were removed (for
  example `file-05`, replaced by spare `file-20`).
- Review snapshots hold no question ids.

So `plain-a-07` and `plain-a-99` in a `plain-a` record cannot be told
apart. The test now shows both what passes and what fails, and says why
two numbers of one unit look the same. An exact link would need a new
field, such as the question id on each draft. That changes the plan's
format, which is the owner's call, not this change's.

## 2. [blocking] Ruling 9: "voor" and "de" in paraphrase-a-17. Rejected.

The task for this change says what "word" means: the tool's distinctive
token that holds a letter, matched as the tool matches tokens now. That
leaves out stop words such as "voor" and "de".

The ruling supports this. A `plain` question is one that "does name its
note". "Tegen wanneer moeten we bij de stad de parkeerplaats voor de
container aanvragen?" does not name "Checklist voor de dakwerken". It asks
by description. If every word counted, almost every Dutch or English
question would share "de", "het", "the" or "of" with some title, and the
family would hardly exist.

I measured the 34 paraphrase drafts against their slots' expected engrams.
Distinctive words, as matched now: 16 are `paraphrase`. All words: 15. The
ruling counted 18. Neither reading reproduces 18 exactly, so the count does
not decide it. The meaning of the ruling does.

Added: a test with this draft's text against the title "Checklist voor de
dakwerken". It is `paraphrase`. A question with "checklist" in it is
`plain`.

## 3. [blocking] Ruling 10: B6 record gives a superseded target. Fixed.

The B6 record's `rates` now gives only what was measured: per family the
turns, the turns found and the share found, and the same for all turns. No
planned size and no projection. Only the pilot's diagnostic still adds
those, as plan section 6 (Pilot) says.

`build/b6.json` is a local build file, ignored by git. Its `rates` were
recomputed from its own turns without the database. `linked` now reads
8 turns, 6 found, share 0.75.

Added: a test of `rates` that checks the `linked` entry exactly, and that
the record has no `planned` or `projected`.

## 4. [minor] Overrides of ruling 10 untested. Fixed.

Added: a test that reads `eval/world/reviews/overrides.toml` and checks
that it holds exactly ruling 10 on point `fits` for `linked-04`,
`linked-06` and `linked-14`, that the tool reads them, and that the file
has no schema problem.
