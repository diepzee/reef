# Rulings by the project's owner

The loop runs without a person. Where it could not settle something by
itself, Fable, who set the criteria and gives the final verdict, ruled.
Each ruling is recorded here so that nothing passes in silence (D3).

## 29 November 2026, after build stage 1

**What happened.** Sol reviewed the plan four times, the roster three times
and the checking tool three times. It never accepted any of them. Each
round it raised about as many new points as had just been fixed.

**Ruling 1: A5 is about names a reader recognises, not names that exist.**
Thirteen of Sol's last fifteen points on the roster were ordinary Flemish
names for which a web search finds some real person: a local journalist, a
justice of the peace, the winner of a prize in 2006. Every realistic name
is somebody's, so renaming never ends. A5 now says so, and reviewers do
not search the web for names. Of those points, one stands: "Ter Beke" is
the former name of a well-known Belgian food company, so the school is
renamed.

**Ruling 2: the roster is accepted**, once the plan's sections 1 and 4 and
the examples use the roster's final names, the school is renamed, and the
mechanic is named in the timeline event about the new car (Sol's point 2).

**Ruling 3: the checking tool is accepted with three fixes.** It passes
its gate: 229 tests, lint, and it checks every (M) line. Sol's last
seventeen points are of one kind: a world built to deceive the tool (a
text file that holds PDF bytes, sixty English notes labelled Dutch, a link
written to be dropped by the parser). The writers of this world are
cooperative, and reviews stand beside the tool. Three points are kept,
because an honest slip could cause them: a fact listed twice in a manifest
with one wrong anchor (point 3), a question that names a fact that does
not exist (point 10), and an update whose new anchor repeats the old value
(point 9). The other points are not fixed.

**Ruling 4: how reviews run from now on.**

- A reviewer judges the delivered items against the listed criteria as
  they are worded, and against the plan's formats. Nothing else.
- Every finding names the criterion or plan section it breaks and the
  actual item it is about. A made-up world that could fool a check is not
  a finding.
- Writers are cooperative. Look for honest mistakes, not for ways to
  cheat.
- A finding is blocking when it would make a line of ACCEPTANCE.md fail at
  the end, or send a later worker the wrong way. Everything else is minor
  and does not hold a unit up.
- From the second round on, a reviewer checks only whether each earlier
  blocking finding is resolved and whether the fix broke something. No
  fresh sweep.

## 29 November 2026, after build stage 2

The facts stage holds in the tool: 1,261 facts, 250 engrams planned, 18
files, 17 months, 172 engrams in clusters, 15 replaced and 31 updated.
Under the review rules of ruling 4, Sol accepted three of five sittings
and its counts fell each round in the other two.

**Ruling 5: the five points Sol still has are fixed before engrams are
written.** Four concern linked pairs whose removal test would fail because
a fact or an outline in another unit still names the person (pairs l-04,
l-10, l-11, l-12). One is a rehearsal dated in a school break that moved.
They did not close in the loop because each needs a change in a unit other
than the one reviewed. One worker now fixes all five across units, and Sol
rechecks only those.

**Ruling 6: sixteen linked pairs are enough.** Two pairs (l-08, l-17) were
dropped because their removal test could not pass honestly. Criterion B
needs twelve linked questions, so sixteen pairs leave four in reserve. No
pair is added to make up the number.

## 29 November 2026, after build stage 3

All 250 engrams and 18 files are written. Every line the tool can judge
alone holds. Sol judged each of the 268 items; after three rounds 258 are
good on every point (96.3%), none is bad, nine still have a "fix" and one
record is out of date.

**Ruling 7: the nine open items are fixed before questions are written.**
As in stage 2, they stayed open because each needs a change in more than
one unit: an amount that differs between a note and a log, a link that
lets a linked pair be bypassed. One worker fixes them across units, the
two empty round-3 records are removed, and Sol rechecks only the items
that changed. After that the corpus is frozen for question writing.

## 29 November 2026, after build stage 4a (the pilot)

The slot ledger is accepted (280 slots, Sol's findings 34, 6, 0). The
pilot wrote 112 questions. After three rounds 73 are left: 64 good, 7 with
a "fix", 2 bad. 55 were dropped. Searched by words alone, 64 of 88 turns
are found in the first five (72.7%); `plain` 20 of 23 (87.0%).

I read every pilot question. They are questions a person would ask. Two
of my own rules cost good questions, and two of my family sizes were
guesses that the world does not carry. Where a ruling below and the plan
differ, the ruling holds.

**Ruling 8: a question may be redrafted once to remove a fault.** The rule
"the wording never changes" was there to stop a writer bending a question
toward or away from the words of its answer. It also threw away good
questions for small faults: 55 of 112 in the pilot. From now on, when a
reviewer finds a fault on True, No assumption or Stable, the writer may
redraft that question once to remove the fault: leave out the part the
notes do not answer, name the year or the date, or ask for a value that
only the expected item holds. A redraft is never made to change which
words the question shares with its answer, and a family test is no reason
to redraft. A redrafted question is reviewed again. A second fault on the
same question drops it. Natural stays as it was: a question that is not
natural is dropped, not polished.

**Ruling 9: `paraphrase` means "asks by description, not by the note's
name".** My criterion said a paraphrase question shares no distinctive
word with its answer. The writers wrote 34 natural questions and none
passed; they rightly refused to reword them. I measured the 34 drafts:
only 4 share no word that is rare in this world. A natural question about
a note nearly always uses some word of that note. That rule was the same
mistake that produced riddles before, so it goes.

- A `paraphrase` question shares no word with the title or the file name
  of its expected engram (numbers aside). It may share words with the
  body. Example: "Waar ligt het sleuteltje voor de verwarming?" for the
  note "Radiatoren ontluchten". 18 of the 34 drafts are of this kind.
- A question that does name its note is `plain`.
- The family follows from the draft. No question is reworded to enter or
  leave a family.
- `plain` and `paraphrase` slots are one pool: a slot of either family may
  hold a question of either.
- The 20 questions held aside in paraphrase-a and the 9 drafts of
  paraphrase-b come back, each in the family it falls in.
- Smallest size: 20, down from 40. `plain` stays at 40.
- B6 loses its bound on `paraphrase` (at most 40% found). Whether this
  family is harder for a word search than `plain` is measured and
  reported, not forced. B6 keeps `plain` at least 70% and all turns
  between 35% and 80%, and records the rate of every family.

**Ruling 10: the `linked` family has eight questions, and its smallest
size is eight.** Of 18 planned pairs, 8 passed the removal test as
questions. Sol holds three of them (linked-04, -06, -14) because the
person's card links back to the note that names the role, so a reader
could work out the role from the card. I do not follow that: the card
still does not state the role, the question's words still do not find the
card, and a link back is the very join this family is about. Taking those
links out would make the cards less like real notes. The three stand as
good. No pair is added to reach twelve: questions that truly need a link
are rare, and that is a finding about this world, not a gap to fill. With
eight questions, one question is 12.5 points; results on this family are
read with that in mind.

**Ruling 11: slots may be topped up.** A dropped question uses up its
slot, and the spares (10%) ran out in the pilot. The slot writer adds a
batch Q0-7, and later batches if a family is still short, so that each
family has enough free slots to reach its smallest size. Top-up slots
follow the same rules as the first six batches, and Sol reviews them.

**Ruling 12: records of dropped questions do not fail the schema line.**
A review record that names a question which stands in a drafts file but no
longer in a questions file is history, not an error. Any other unknown id
still fails.

**Ruling 13: after the last review round, what is not good goes.** A
question whose latest record is not good on all five points after the last
round is dropped (criterion D3). The family sizes are then counted on what
is left.

**Ruling 14: an owner's ruling on a reviewed point is written down where
the tool reads it.** When a ruling sets a reviewer's point aside, the
item, the point and the ruling's number go in `reviews/overrides.toml`.
The tool counts that point as good and prints how many points were set
aside this way, so nobody can miss it. Only the owner's rulings go in that
file. It starts with the three `linked` questions of ruling 10 (point
Fits).

## 29 November 2026, the tool change for rulings 9 to 14

Sol reviewed the tool change twice and holds two points. The writer
rejected both with reasons, and I follow the writer.

**Ruling 15: the tool change is accepted.**

- Stop words do not count for ruling 9. Sol wants "voor" and "de" in a
  title to make a question `plain`. Then nearly every question would share
  "de" or "the" with some title and the `paraphrase` family would not
  exist. "Word" in ruling 9 means what the tool always meant: a token of
  three or more characters that is no stop word, and here also no number.
  ACCEPTANCE.md now says so.
- A record of a dropped question is accepted when it stands in its own
  unit's record and that unit has a drafts file. Sol wants proof that
  links the id to one draft. Drafts carry no question id, and adding one
  would change every drafts file for a bookkeeping gain. The count of such
  records is printed, which is enough.

## 29 November 2026, after build stage 4b

All questions are written and reviewed: 243 entries, 284 turns, every one
judged good by Sol on all five points; no family is short. Gate G5 fails
on two lines, both bookkeeping:

- The schema line has six problems: old review records name a fact
  (work-065) and two pairs (l-08, l-17) that were dropped later, and one
  record names a roster id that was renamed (pl-brussels-airport, now
  pl-zaventem).
- B5 reads "out of date" for all 243 questions, because the final sweep
  changed three lines of one file (the Copenhagen itinerary) after the
  questions were reviewed. The plan's final sweep of the questions has not
  run.

**Ruling 16: a review record is history; what was dropped or renamed
since is listed, not erased.** Nobody edits an old record. One file,
`reviews/history.toml`, lists the ids that were dropped after a review
(with where that was decided) and the ids that were renamed (old and
new). The tool accepts a record entry that names a listed id, and prints
how many it accepted. An unknown id that is not listed still fails. The
file starts with work-065 (dropped, F-work-a responses), l-08 and l-17
(dropped, ruling 6) and pl-brussels-airport (renamed to pl-zaventem,
X-b responses, round 4).

**Ruling 17: the world is frozen; the questions get their final sweep.**
From now on no engram, file, fact, manifest, slot or question wording
changes. Sol does the final sweep of the plan's section 7 for the
questions: it reads what changed between the snapshot of its reviews and
the final snapshot (one file), judges anew every question that expects
that file, names it as a neighbour or could be answered by it, and
carries its own earlier verdict over for every other question. Sol writes
those records; nobody fills in a verdict for it. A question that is not
good after this sweep is dropped (ruling 13), not repaired.

## 29 November 2026, my final look, first pass

Gate G5 holds on its third attempt: every line of the tool, 265 tests,
lint. I read all 243 questions and a sample of engrams myself. The content
is good. Two things are not, and both are fixed before I give a verdict.

**Ruling 18: the export must serve what the world is for.** The world is
the yardstick for the memory engine, and the next thing measured on it is
priming and spreading (RUG-25). The export writes a flat list of turns.
That loses two things:

- Which turns form one conversation. Priming can only be measured when
  the second turn is asked after the first, in one session.
- Which note holds the answer of a `linked` question. The measurement now
  counts a hit when either note is found. Words alone find the note that
  names the role in 5 of 8 questions, and the person's card in 2 of 8.
  Spreading is about the card.

So `export` also writes `build/recall_sets.json`, in the format the
measuring script of RUG-25 reads: a list in which a single question is
`{"id", "text", "expected", "answer", "set"}` with `set` the family and
`answer` the check phrase, and a conversation is
`{"session": [question, question]}`. A `linked` question expects only the
item in which its check phrase stands. Nothing else changes; the flat
`questions.json` stays for the script on main. Criterion C1 gets this
line.

**Ruling 19: rounds.md is completed from the records.** Criterion D2 asks
that rounds.md records each round. It misses the rounds of stage 4b, the
final sweep of the files and the tool reviews. The integrator adds them
from Sol's reviews and the records: per round the units, the items judged
and the items sent back. No number is estimated.

## 29 November 2026, the final verdict

Gate G5 holds on its fourth attempt. I ran it myself as well: all 18
lines of `validate` hold, 269 tests pass with the gate, lint is clean. I
checked the sets export against the question files with my own script,
not the tool's: 284 of 284 turns, 41 of 41 conversations, and each of the
eight `linked` questions expects the card that holds its answer.

Sol's last review holds one point: rounds.md did not record Sol's own
first review of the last fixes. The integrator added that row at the gate.
A log cannot be reviewed for recording its own last review without end, so
this point is closed (**ruling 20**).

**Verdict: the eval world is up to par as the yardstick, with the limits
below stated.**

What it is: 250 engrams and 18 files of one made-up household, 1,279
checked facts, and 243 questions (284 turns) in eleven families. Opus
wrote every item and Sol judged every item. I read all 243 questions and
a sample of the engrams. The questions are ones a person asks; the notes
read like notes.

What it can show today, with a search by words alone: 75% of the turns
are found in the first five. The room for the memory engine is in
`cross_language` (8% found), `file` (60%), `paraphrase` (68%), the second
turn of a `follow_up` (14 of 26), the card of a `linked` question (2 of
8), and in first place: 46 of 81 single-note questions have their answer
on top.

Its limits:

1. `linked` has eight questions. One question is 12.5 points. A result on
   spreading from this family alone is a hint, not a proof.
2. In the first five, six families are already above 80% with words
   alone. A change that reorders results has to be read at first place,
   not only in the first five.
3. Many single-note questions ask two things in one sentence. That is
   natural, but it is more frequent here than in real use, and it gives a
   word search more to hold on to.
4. The world is in Dutch and English, one household, 17 months. It says
   nothing about a memory of thousands of engrams or about many people.
5. B6 was measured without embeddings and without the reranker, because
   no embedding service runs locally. The rates in production will be
   higher.
6. The checking tool is 10,400 lines of code and tests. It works and it
   caught real slips, but it is more machinery than a data set of this
   size needs. It should not grow further.

Criteria I changed along the way, each with its reason in the rulings
above: B1 and B6 early on (they could not be met as worded), `paraphrase`
(redefined, 40 to 20, ruling 9), `linked` (12 to 8, ruling 10), and C1
(the sets export, ruling 18). In rulings 10 and 15 I did not follow Sol.
The owner can overturn any of these.

## 2 December 2026, a family for typed codes (RUG-104)

**Ruling 21: the world opens for one new family, `code`.** Search can keep
an engram that holds a code typed in the question first, behind the
switch "Typed codes first" (`REEF_SEARCH_CODES_FIRST`, design
`docs/specs/2026-12-02-codes-keep-their-place-design.md`). No question of
the world types a code: the `identifier` family asks for one. So the
switch cannot be measured.

- A `code` question types a code Elke has in front of her (a letter, an
  e-mail, a screen) and asks about something else in the note that holds
  it. Example: "Er kwam een brief over dossier hs-26-07731, wat was dat
  ook weer?"
- The code is a word that `reef.codes` recognises, and it stands in the
  expected engram or file. The answer is not the code itself.
- At least 15 questions. Slots in a new batch, `Q0-9`.
- Engrams, files, facts, manifests and the other families stay frozen
  (ruling 17). Only the new slots, drafts, questions and their review
  records are added.
- Lighter than the first build: one slot batch with one review sitting of
  up to two rounds, one question unit with one review sitting of up to
  three rounds. Claude Opus 5.5 writes, GPT-6.2 Sol reviews, and I read
  every question before the family counts.
