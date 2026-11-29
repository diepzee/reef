# Plan for the eval world

Decisions for every worker. Ids such as A1 and B6 are criteria in
`ACCEPTANCE.md`. Examples are not part of the world. Paths are under
`eval/world/` unless they start with `scripts/`, `src/` or `tests/`.

## 1. The world in one page

**Elke Vervaet**, 39, product manager at Kwelwater NV in Leuven, lives in
Kessel-Lo. Dutch at home, English at work, both in her notes.

People. Roster ids are `p-` plus the first name in lower case.

- Family: Elke Vervaet; Joris Lambrecht, partner, history teacher at Lyceum
  Ter Beke; Mila Lambrecht, daughter, born 2017; Tuur Lambrecht, son, born
  2019; Rita Vervaet, Elke's mother, Aalst.
- Work: Hilde Verhaegen, manager until 31 March 2026; Bram Coppens, manager
  from 1 April 2026; Yusuf Demir, data lead; Lotte Peeters, designer; Arno
  De Smet, engineer (no card); Nathalie Goossens, HR. Cards in personal.
- Household, cards in gezin: Koen De Paepe, roofer, Dakwerken De Paepe;
  Stijn Maes, plumber; Femke Claes, adviser, Spaarbank IJzerberg; Sarah
  Hermans, Mila's teacher in third year, 2025–26; Leen Vandamme,
  paediatrician.
- Own life, cards in personal: Ann Smets, physiotherapist; Jens Raes,
  running coach, AC Molenveld; Marc Theunis, choir conductor; Ilse Wauters,
  choir pianist; Tom Vanhove, mechanic, Garage Vanhove.

Organisations: Kwelwater NV (product **Peilnet**, water-level monitoring),
customers Waterschap Dender-Oost and Polderbestuur Vlaamse Kreken,
Dakwerken De Paepe, Lumina Energie, Verzekeringen Hoeksteen, Spaarbank
IJzerberg, Basisschool De Linde, Lyceum Ter Beke, Zwemclub De Otters,
Muziekacademie Vijverhof, AC Molenveld, Koor Vijfklank, Garage Vanhove.
Places: `pl-home` (Kapeldreef 14, Kessel-Lo), `pl-gerardmer-house`
(rental, Chemin des Sapins 3), Leuven, Heverlee, Aalst, Porto, Gérardmer,
Copenhagen, Durbuy.

**Shared space `gezin`** (Elke and Joris): house, money, children, family
trips, and cards of people and firms the family deals with. The rest is
`personal`.

**Timeline** to 30 November 2026. 2025: Jun yearly review, first 10 km,
school reports; Sep Mila to third year, Tuur to first, Peilnet
v2 starts; Oct Durbuy weekend, Elke joins Koor Vijfklank; Dec Christmas
concert, budget 2026. 2026: Jan Lumina contract, Peilnet pilot at
Dender-Oost; Feb Copenhagen trip, first roof quote, tax return 2025; Mar
car sold and bought, Hilde leaves; Apr reorganisation, Bram, new contract;
May Porto, second roof quote replaces the first; Jun spring concert, school
report meetings; Jul Gérardmer; Sep new school year, Mila's new teacher,
Peilnet live at Vlaamse Kreken; Oct half marathon in Heverlee, mortgage
offers; Nov mortgage refinanced, budget 2027. Plans: concert 20 Dec 2026, roof
work and ski trip Feb 2027. Non-plan facts: June 2025 to 27 November
2026 at most, 17 months.

## 2. Domains

Kinds are A7's seven, in its order.

| Domain | Space | Engrams | NL / EN | ref | log | how | meet | dec | proj | list |
|---|---|---|---|---|---|---|---|---|---|---|
| work | personal | 44 | 0 / 44 | 8 | 2 | 0 | 14 | 8 | 8 | 4 |
| career | personal | 20 | 6 / 14 | 5 | 2 | 2 | 6 | 3 | 0 | 2 |
| house | gezin | 28 | 28 / 0 | 8 | 3 | 4 | 2 | 4 | 5 | 2 |
| money | gezin 14, personal 8 | 22 | 22 / 0 | 6 | 3 | 3 | 0 | 3 | 3 | 4 |
| kids | gezin | 18 | 18 / 0 | 4 | 3 | 0 | 5 | 1 | 2 | 3 |
| running | personal | 26 | 10 / 16 | 4 | 10 | 4 | 0 | 2 | 4 | 2 |
| choir | personal | 22 | 22 / 0 | 2 | 8 | 1 | 3 | 0 | 4 | 4 |
| travel | gezin 10, personal 12 | 22 | 12 / 10 | 4 | 2 | 1 | 0 | 2 | 7 | 6 |
| everyday | personal | 33 | 20 / 13 | 5 | 4 | 14 | 0 | 2 | 2 | 6 |
| people | gezin 5, personal 10 | 15 | 8 / 7 | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | gezin 75, personal 175 | **250** | **146 / 104** | **61** | **37** | **29** | **30** | **25** | **35** | **33** |

Three firm cards are ref slots of their own domain: the Hoeksteen card
(house), the IJzerberg card (money), the rental card (travel).

Per domain: clusters (size); clustered, replaced, updated, files, over
600, under 80 words.

- work: peilnet-sync (10), adr (8), project-brief (5), customer (5), release-notes (4); 32, 3, 4, 3, 8, 3
- career: one-on-one (6), contract (3), review (3); 12, 2, 3, 2, 2, 2
- house: offerte (5), energy-contract (3), insurance-policy (4), maintenance (3), room (3); 18, 3, 4, 3, 3, 4
- money: yearly-budget (3), mortgage (4), tax-return (3), savings (3); 13, 2, 4, 2, 3, 3
- kids: school-meeting (5), activity (4), doctor-visit (3); 12, 1, 3, 2, 1, 3
- running: training-month (10), race (4), physio (3), training-plan (3); 20, 1, 3, 1, 5, 3
- choir: rehearsal (8), concert (4), repertoire (4); 16, 1, 3, 1, 2, 3
- travel: trip (7), packing-list (4), booking (3); 14, 1, 2, 2, 3, 3
- everyday: recipe (8), appliance (6), car (3), gift-list (3); 20, 1, 4, 2, 3, 4
- people: person-card (15); 15, 0, 0, 0, 0, 2
- Total: 172, 15, 30, 18, 30, 30

**Against section A** (need in brackets): 250 engrams (240), 75 shared
(40), 18 files, six per format (12), 17 months (14), seven kinds of 25 or
more (six of 15), NL 58% and EN 42% (25%), 30 over 600 and 30 under 80
words (25). The other 190 **must** be 150–300 words, which fixes the
median. 172 clustered (150), 15 replaced (12), 30 updated (20).

**Links.** Two named linkless engrams per domain, 20 in all (15). The
world averages at least 1.7 links (1.5). Logs, meeting notes and plans
carry most links; cards few. No link exists only for a count. A8 counts
body links after the relation block is taken out. Shared engrams link
only to shared ones; personal ones may link as `[[gezin:path.md]]`.

**Clusters must confuse.** Members are about the same kind of thing and
share the words of a fact whose value differs between them: the supplier
and scope across quotes, a rate in adjacent periods, the phone line on
each card. The outline names it as `competes`, with one concrete competing
pair. Titles and templates vary as real notes do. Every replaced pair and
updated engram sits in a cluster. A cluster counts for A9 and B3 only
with three or more members.

## 3. Formats

Data files are TOML. T1-schema writes `examples/`, one valid file per
format below, both export files included; validator, exporter, tests and
README (C4) are built from them. `validate` rejects bad schema, duplicate
or unknown ids and refs, empty anchors, reversed periods, and items
without a manifest entry or the reverse.

**Timeline — `timeline.toml`.** `[[event]]`: `id` (`t-NN`), `date` or
`period` `[from, to]`, `summary`, `plan` (default false).

**Fact — `facts/<unit>.toml`.** `[[fact]]`:

- `id`: `<domain>-NNN`, never reused: F batch a (or lone F) 001–249, b
  250–499, E batches 500–599 and 600–699, X 700–799.
- Required: `domain`, `statement` (English, one fact), `about` (roster
  ids), `origin` (writing unit), and one of `date` or `period`.
- With a number, date, amount, name or code: `value`, `type` (`amount`,
  `number`, `date`, `name`, `code`, `text`) and `attribute` (what the
  value is of, such as `roof-quote-total`).
- `supersedes` and `change` (`replaced` or `updated`): both or neither.
- `plan = true` after 30 November 2026. `event`: optional timeline id.

**Roster — `roster.toml`.** `[[person]]`, `[[org]]`, `[[place]]`: `id`
(`p-`, `o-`, `pl-`), `name`, `aliases`, `roles` (both languages), optional
`phone` (`000 00 00 NN`), `email` (`.example`), `address`, and `card`, the
exact card ref, such as `gezin/people/koen-de-paepe.md`. `[[word]]`:
capitalised words that are not names (Peilnet, Python, months). R1 owns
the roster; card refs freeze at G1.

**Engram — `engrams/<space>/<path>.md`.** Ref `<space>/<path>.md`. Path:
lower case ASCII joined by `-`, one folder per domain (`huis/`, `geld/`,
`kinderen/`, `lopen/`, `koor/`, `reizen/`, `thuis/`, else the domain
name), dates in series names, unchanged by `normalize_path`. `+++`
front matter with `title` and `tags`, as in
`src/reef/testaccount/person/engrams/`. Wiki links have no labels. A
replacing engram starts with the relation block
`reef.relations.take_block` parses; the old one is not edited. An update in place is a line `**Update 2026-11-15:** …` below the
old value.

**Manifest — `manifest/<unit>.toml`.** `[[engram]]`: `ref`, `kind`,
`language` (`nl`, `en`), `cluster` (or `""`), optional `replaces`,
`updates` (fact ids), `mentions` (roster ids), `role_refs` (`{ role,
target }`), `facts` (`{ id, anchor }`, at least one). `[[file]]`: `ref`,
`attached_to` (an engram in its space), `description`, `facts`.

**Anchors** match literally, white-space runs as one space, inside the
title alone or the body alone (no front matter, relation block or HTML
tags).

**File — `files/<space>/<filename>`.** `.md`, `.txt` or `.html`, UTF-8,
unique names. Ref `<space>/file/<filename>`. Holds facts no engram states
in full: line items, terms, schedules.

**Outline — `outline/<unit>.toml`**, one per F unit. `[[engram]]`: ref,
kind, language, cluster and its `competes`, length band (`short`, `middle`
150–300, `long`), links or none, replaced or updated role, fact ids.
`[[file]]`: ref, format, `attached_to`, fact ids.

**Slot — `slots/<batch>.toml`.** `[[slot]]`: `id`, `family`, `unit`,
`expect` (refs), `pool` (three or more candidate facts), `near` (refs).
All slot files together are the ledger.

**Question — `questions/<unit>.toml`.** `[[question]]`: `id`, `family`,
`language`, `text`, `why` (what Elke is doing), `facts` (all the answer
needs), `check` (one string, literally in an expected item), `near` (refs
of neighbours a word search may return that do not answer; required when
an expected engram is clustered), and one `[[question.expect]]` per item:
`ref` and the `facts` that item states by the manifest; the lists
together cover `facts`. `linked`: [role engram with the bridge fact, card
with the asked fact], `check` in the card.

```toml
[[question]]
id = "plain-001"
family = "plain"
language = "nl"
text = "Hoeveel vroeg De Paepe in de tweede offerte voor het dak?"
why = "Joris vraagt of het dak in het budget past."
facts = ["house-044"]
check = "19 200 euro"
near = ["gezin/huis/dak-offerte-2026-02.md"]
[[question.expect]]
ref = "gezin/huis/dak-offerte-2026-05.md"
facts = ["house-044"]
```

**Conversation** (`follow_up`, `change_of_subject`): `id`, `family`,
two `[[conversation.turn]]` with every question field but `family`, ids
`<id>-1` and `<id>-2`. It counts once toward its family; each turn is a
question for B1, B3, B4 and B6.

**How B1 is read.** Each expected item states the facts its `expect`
entry lists. Word for word, B1 makes `linked` and `two_engrams`
impossible; that is an open point for the owner.

**Review — `reviews/<unit>-r<round>.toml`.** `unit`, `round`, `writer`,
`reviewer`, `date`; per `[[item]]`: `id`, `revision`, `verdicts`
(criterion to `good`, `fix`, `bad`), `reason`, `rewrite`,
`unlisted_names`; for questions, B5's five `points` per turn.

**Revision**: sha256 of the item and what its judgement rests on: for an
engram or file, its text, manifest entry and facts; for a question, its
fields, facts, and the text of every engram in its expected items'
domains, files included. A judgement counts only while it matches.

## 4. Linked pairs, made honestly

A **role engram** names a person or firm only by a role word, followed by
a link to the **card**, whose path holds the name. The bridge anchor is
role plus link: `de dakwerker [[people/koen-de-paepe.md]]`. The card names them and never
uses that role word. The asked fact stands in the card and nowhere else.

Candidates (role; source; card; asked fact):

1. my manager; one-on-one after April 2026; Bram; phone
2. the data lead; Peilnet sync; Yusuf; working days
3. our designer; project brief; Lotte; e-mail
4. HR; contract decision; Nathalie; extension
5. my old manager; reference note, May 2026; Hilde; new employer
6. de dakwerker; roof plan (not a quote); Koen; mobile
7. de loodgieter; maintenance log; Stijn; hourly rate
8. de verzekeraar; water-damage claim; Hoeksteen card; claims number
9. onze adviseur; mortgage meeting; Femke; direct line
10. de bank; savings list; IJzerberg card; office hours
11. de juf van het derde leerjaar; report meeting June 2026; Sarah; school e-mail
12. de kinderarts; doctor visit; Leen; consulting hours
13. my physio; physio log; Ann; address
14. the coach; training plan; Jens; phone
15. de dirigent; rehearsal; Marc; e-mail
16. de pianiste; concert; Ilse; phone
17. het vakantiehuis; Gérardmer trip; rental card; key-box code
18. de garagist; car service; Tom; phone

Each source is dated while the role holds; the role points to one card. All 18 cards have a slot in section 2: 15 questions,
three in reserve, 12 needed.

**L0.** During G2 the linked writer drafts one question per pair; F
outlines take each pair's source, card and facts from them.

**Removal test.** The reviewer removes the role engram, then the card, and
each time searches the rest of the corpus, titles, reverse links and
aliases included. If either finds the answer, the pair is rejected.

## 5. Work units and order

Opus = Claude Opus 5.5, Sol = OpenAI GPT-6.2 Sol; the other model always
reviews. No batch exceeds 120 facts, 22 engrams, 30 turns or 60 slots.
Each unit writes only its own files.

Written by Opus, reviewed by Sol:

- T1-schema: `examples/`, format checks, README section (C4).
- T1-check: `validate` and `stats` in `scripts/eval/world.py`, with tests.
- T1-load: `export`, the loader, the `seed.py` change, round trip and B6
  test, `.gitignore` for `build/`.
- Facts and outline: F-work-a/b (100 facts each), F-money (~110), F-kids
  (~80), F-travel (~100), F-everyday-a/b (70 each).
- Engrams and manifest: E-career (20), E-house-a/b (14 each),
  E-running-a/b (13 each), E-choir (22), E-people (15).
- X-a: 10 files for work, career, house, money.
- L0; Q0-a, slots for Opus's families.
- Questions: plain-a/b (23 each), replaced (15), follow_up-a/b (15 and 14
  conversations), linked (15), two_engrams (15).
- Integrator: merges, runs `validate`, writes `reviews/rounds.md`,
  changes no content.

Written by Sol, reviewed by Opus:

- R1: `roster.toml` (~50 entries), `timeline.toml` (~28 events).
- Facts and outline: F-career (~90), F-house-a/b (65 each), F-running
  (~120), F-choir (~90), F-people (~75).
- Engrams and manifest: E-work-a/b (22 each), E-money (22), E-kids (18),
  E-travel (22), E-everyday-a/b (17 and 16).
- X-b: 8 files for kids, running, choir, travel, everyday.
- Q0-b, slots for Sol's families.
- Questions: paraphrase-a/b (23 each), cross_language (24), identifier
  (18), updated (24), change_of_subject (14 conversations), file (18).

264 family entries, 307 turns. Slot batches follow one another against
the ledger.

**Added facts** go in the E or X unit's own file and id range.

**Gates.** Each checks finished inputs only.

1. **G0:** T1 tests pass on tiny worlds built from `examples/`.
2. **G1:** R1 passes `validate --stage roster` and review.
3. **G2:** F units and L0, started after G1, pass `--stage facts`
   (schema, A6, supersedes, outline sums) and review.
4. **G3:** E and X start per domain after G2. `--stage world`: all A
   lines, (J) from current records.
5. **G4:** Q0 after G3. **Pilot:** plain-a and paraphrase-a are written,
   reviewed and measured with the B6 test first; out of band, a repair
   round follows (section 7). Then the other question units. All pass
   `--stage questions`: B1–B5.
6. **G5:** a fresh `just test-py tests/test_eval_world.py` writes the B6
   record; `validate` with no stage holds on every line; `just lint`
   passes.

**Q0 targets:** 140 distinct expected engrams (B3 needs 125), 140 turns
expecting a clustered engram (123), at most three turns per engram, 10%
spare slots per family so writers can drop forced ones. Writers take any
unused slot of their family; other changes go through the integrator.

**Writing a question.**

1. Read the slot's engrams for the situation only; write `why`.
2. Write what Elke would say, unaided, before picking a fact.
3. Ground it: pick the fact, read the items, choose `check` and `near`.
4. If it fits another family, move it to a free slot there; if none,
   drop it. Never bend wording to fit.

About half the questions outside `cross_language` are Dutch.

## 6. The checking tool

`scripts/eval/world.py`, modern Python, ReST docstrings, no database or
network. `validate [--stage roster|facts|world|questions] [--items]`
prints the stage's lines, or all, and exits 0 only when each holds;
`--items` lists failing items. `stats [--usage]` adds the ledger, coverage
and shared distinctive words per question. `export --out DIR` defaults to
`build/`, ignored by git.

**Export.** `export.json`: `"format": "reef-eval-world"`, `schema_version`
2, spaces `personal` and `gezin`, engrams with path, title, body without
relation block, and `replaces`; files with filename, text and
`attached_to`. `questions.json`: one entry per turn with `id`, `text`,
`expected` (refs), `kind` (family), and `answer` (= `check`) on file
questions only.

**Loader.** One function loads the world for a person: both spaces;
engrams through `save_engram(..., channel="system", via=None)`, old
before new, with relations from `take_block` and
`replacements_confirmed=True`; files as ready `Attachment` rows with
`object_key = <filename>` and text in `file_pages`, as
`tests/test_search_files.py` does. `seed.py --private` uses it only for an
export with the format marker; every other export, file metadata or not,
loads as before. Refs follow `measure_recall.ref_of`.

**Words.** Tokens: lower case, split on every non-letter, non-digit.
Distinctive: three or more characters, not on the stop list frozen at
G0. Tokens match when equal,
or when one starts with the other and the shorter has four or more
letters. Reviewers judge compounds. `plain` and `paraphrase` compare the
question with the expected item's title and body.

**Phones (A4).** First take out dates: `YYYY-MM-DD`, and `D/M/YYYY` with
`/`, `.` or `-`. A candidate is a run of digits joined by single spaces,
dots, slashes or a leading `+`, eight or more digits in all. It must match
`000 00 00 NN` unless it equals a `code` or `amount` fact value.

**Names (A4).** Allowed: roster names, aliases, addresses and `[[word]]`
entries. Every capitalised token must be part of one, except a sentence,
line, heading or list start whose lower-case form occurs elsewhere in
lower case. Every `mentions` id is in the roster, its name or an alias in
the text. Lower-case names escape a machine, so E and X reviewers list
unregistered names in `unlisted_names`; A4 fails while a current record
lists one.

**Lines** read `<id> <holds|fails|stale> <measure>`, such as `A9 fails
clustered=148/250 (59.2%) need>=60%`, and check the criterion as written,
plus:

- A2: one manifest entry per item; anchors by the rule; every fact in at
  least one entry.
- (J) lines: every item has a current record, writer and reviewer the
  two different models of section 5. A3, A5: no `fix` or
  `bad`. A11, and B5 per family: 95% `good`, no `bad`.
- A4: phones, names, and every `@` string ends in `.example`.
- A6: every `date` and both `period` ends of non-plan facts; the latest
  on or before 30 November 2026, at least 14 calendar months after the
  earliest. Plan facts start after that day.
- A7: words in the body without front matter and relation block.
- A10: a superseding fact has the same `attribute` and `about`, a later
  date, and a value that differs once normalised by `type` (numbers as
  numbers, dates as dates, codes and names without case or spacing).
  Replaced: unique `take_block` pairs equal to the manifest, old anchor in
  the old engram, new in the new. Updated: each engram once, old value
  above its update line, new below.
- B2: `linked`: role engram links to card, `check` not in the role
  engram, role word in the question. `follow_up`: turn two has no token
  matching a title token of its expected engrams, stop words included.
  `updated`: an asked fact has `change = "updated"`, stated by the
  expected engram. `cross_language`: language differs from every expected
  engram's. `two_engrams`: each item lists a fact the other does not
  state. `change_of_subject`: turns share no item and no domain.
- B4: whole words, any case.

**B6 record.** The test writes `build/b6.json` before asserting, pass or
fail: digests of the world, `src/reef` (migrations included),
`scripts/eval/` and `tests/test_eval_world.py`; search settings; the turn
ids searched; raw counts per family. `validate` fails B6 when the record
is missing or malformed, prints `stale` when a digest or the id list no
longer matches, and applies the bounds itself. Found means an expected
**engram** in the first five, as B6 says; file questions count as not
found, and file hits are printed apart. At planned sizes: `plain` ≥ 33/46,
`paraphrase` ≤ 18/46, all 108–245/307.

**Tests: `tests/test_eval_world.py`.**

- Each check, passing and failing, on a tiny world in `tmp_path`,
  including these false passes: an anchor across title and body, a date
  or update line read as a phone, one value written two ways, supersedes
  across attributes.
- Round trip: export, load through `seed.py`, search; compare refs in
  both spaces, links, replacements, file text. An ordinary schema-2
  export with file metadata loads the old way.
- `validate` on the real world: all but B6 hold. Never skipped.
- **B6:** a `graph` fixture person with `personal` and shared `gezin`,
  filled by the loader; file reading on, no embedding URL. Each turn is
  searched alone with `search_engrams(principal,
  text, limit=5, semantic=False, rerank=False)`, so Reef's ordering of
  replaced engrams applies. The test writes the record, then asserts.

## 7. The loop

Each round: writers deliver, `validate --items` failures go back, then
reviewers review and writers fix.

Reviewers check:

- **T1:** each (M) line as worded. **R1:** A5; one card per role and
  context. **F, L0:** dates, supersedes, real `competes` pairs. **Q0:**
  coverage, slots fit families.
- **E, X:** A3, A5, A11; anchors say what the fact says; section 4; added
  facts; clusters confuse; unlisted names.
- **Q:** B5 per turn; the removal test; the whole corpus for competing
  answers and premises; `near` plausible and not answering. Reject
  contrived synonyms, needless qualifiers, edits made to move B6.
- **rounds.md:** each entry matches the records and `validate`.

T1, R1, F, L0 and Q0 pass with no `fix` or `bad`; E, X and Q by the
section 6 thresholds. A conversation is `good` only when both turns are.

- **Sent back:** every `fix` or `bad` item, with its record; a `rewrite`
  is a suggestion.
- **Dropped:** an item not `good` after its fourth round is deleted, or
  kept and listed as failing with the questions that expect it. Then
  `validate` runs; below a minimum, the writer adds an item; still short
  after round four: reported failing.
- **B6 repair.** An out-of-band pilot or full run is reported with its
  counts. One repair round may follow, only for reasons a reviewer accepts
  on their own: a cluster that does not really confuse or is unreally
  alike, or a slot replaced by a new task and an unaided question.
  Wording never changes to move B6. Changed items are reviewed again; B6
  runs on the final corpus. Still out of band: reported failing.

**`reviews/rounds.md`**: per round the date, stage, `validate` result,
and per unit the writer, reviewer, items, good, fix, bad, sent back and
dropped.
