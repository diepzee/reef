# Plan for the eval world

> **Changed by rulings 8 to 16** (29 November 2026, `reviews/RULINGS.md`).
> Where a ruling and this plan differ, the ruling holds.
>
> - Ruling 8: a question may be redrafted once to remove a fault on True, No assumption or Stable (sections 5 and 7).
> - Ruling 9: `paraphrase` shares no word with the title or file name of an expected engram, `plain` shares one; the body no longer counts (section 6, Words).
> - Ruling 9: `plain` and `paraphrase` slots are one pool (sections 3 and 5).
> - Ruling 9: `paraphrase` needs 20, not 40 (section 5, Ledger and B3).
> - Ruling 9: B6 has no bound on `paraphrase`; the B6 record and `stats` give every family's rate (section 6, B6).
> - Ruling 10: `linked` needs 8, not 12; GL opens G4 with 8 good (sections 4 and 5).
> - Ruling 11: slots may be topped up with batch Q0-7 and later ones (section 5, Units).
> - Ruling 12: a record of a dropped question is not a schema problem; `validate` counts them (section 3).
> - Ruling 13: after the last round, a question not good on all five points is dropped (section 7).
> - Ruling 14: `reviews/overrides.toml` holds the owner's rulings on reviewed points; `validate` counts them on the B5 line (sections 3 and 6).
> - Ruling 16: `reviews/history.toml` lists ids dropped or renamed after a review; a record entry that names one is not a schema problem, and `validate` counts them on the schema line (section 3).
> - Ruling 21 (2 December 2026): a new family, `code`, needs 15; slots in batch Q0-9; the question types a code `reef.codes` finds, the code stands in an expected item, the check phrase is not the code, and the slot's brief names the code (sections 3 and 5).

Decisions for every worker. Ids such as A1 and B6 are criteria in
`ACCEPTANCE.md`. Examples are not part of the world. Paths are under
`eval/world/` unless they start with `scripts/`, `src/` or `tests/`.

## 1. The world in one page

**Elke Vervaet**, 39, product manager at Kwelwater NV in Leuven, lives in
Kessel-Lo. Dutch at home, English at work, both in her notes.

People. Roster ids are `p-` plus the first name in lower case.

- Family: Elke Vervaet; Joris Vanmaele, partner, history teacher at Lyceum
  Hazelwinde; Mila Vanmaele, daughter, born 2017; Tuur Vanmaele, son, born
  2019; Rita Vervaet, Elke's mother, Aalst.
- Work: Hilde Verhaegen, manager until 31 March 2026, then at Hydrolune
  NV; Bram Vercauteren, manager from 1 April 2026; Okan Sevindik, data
  lead; Lotte Wynendaele, designer; Arno De Smet, engineer (no card);
  Nathalie Ostyn, HR; Geert Van Laere, contact at Dender-Oost, and Sofie
  Mortelmans, contact at Vlaamse Kreken (no cards). Cards in personal.
- Household, cards in gezin: Koen De Paepe, roofer, Dakwerken Leiendal;
  Stijn Moerman, plumber; Femke Claes, adviser, Spaarbank IJzerberg; Sarah
  Verlinde, Mila's teacher in third year, 2025–26; Leen Haesaert,
  paediatrician. No cards: Wim Baert, Mila's teacher in fourth year, from
  September 2026; Karolien Pauwels, Tuur's teacher in first year, 2025–26.
- Own life, cards in personal: Ann Bauwelinck, physiotherapist; Jens Raes,
  running coach, AC Molenveld; Marc Theunis, choir conductor, and Ilse
  Wauters, choir pianist, Koor Vijfklank; Tom Lievrouw, mechanic, Garage
  Kesselberg.

Organisations, besides the firms above: Kwelwater NV (product
**Peilnet**, water-level monitoring), customers Waterschap Dender-Oost and
Polderbestuur Vlaamse Kreken, Zonnedauw Energie (Netvonk before 2026),
Verzekeringen Hoeksteen, Kredietkas Demervallei, Basisschool Het
Bramenpad, Zwemclub De Waterhoentjes, Muziekacademie Vijverhof.
Places: `pl-home` (Kwikstaartdreef 14, 3010 Kessel-Lo), `pl-gerardmer-house`
(rental, Chemin des Sapins 3), Leuven, Heverlee, Aalst, Porto, Gérardmer,
Copenhagen, Durbuy.

**Shared space `gezin`** (Elke and Joris): house, money, children, family
trips, and cards of people and firms the family deals with. The rest is
`personal`.

**Timeline** to 30 November 2026. 2025: Jun yearly review, first 10 km,
school reports; Sep Mila to third year, Tuur to first, Peilnet v2 starts;
Oct Durbuy weekend, Elke joins Koor Vijfklank; Dec Christmas concert,
budget 2026. 2026: Jan Zonnedauw contract, Peilnet pilot at Dender-Oost; Feb
Copenhagen trip, first roof quote, tax return 2025; Mar car sold and
bought, Hilde leaves; Apr reorganisation, Bram, new contract; May Porto,
second roof quote replaces the first; Jun spring concert, school report
meetings; Jul Gérardmer; Sep new school year, Mila's new teacher, Peilnet
live at Vlaamse Kreken; Oct half marathon in Heverlee, mortgage offers; Nov
mortgage refinanced, budget 2027. Plans: concert 20 Dec 2026, roof work and
ski trip Feb 2027. Non-plan facts: June 2025 to 27 November 2026, 17
months.

## 2. Domains

Per domain: space; engrams, NL/EN; kinds in A7's order (ref, log, how,
meet, dec, proj, list); clusters (size); clustered, replaced, updated,
files, over 600, under 80 words.

- work: personal; 44, 0/44; 8-2-0-14-8-8-4; peilnet-sync (10), adr (8), project-brief (5), customer (5), release-notes (4); 32, 3, 4, 3, 8, 3
- career: personal; 20, 6/14; 5-2-2-6-3-0-2; one-on-one (6), contract (3), review (3); 12, 2, 3, 2, 2, 2
- house: gezin; 28, 28/0; 8-3-4-2-4-5-2; offerte (5), energy-contract (3), insurance-policy (4), maintenance (3), room (3); 18, 3, 4, 3, 3, 4
- money: gezin 14, personal 8; 22, 22/0; 6-3-3-0-3-3-4; yearly-budget (3), mortgage (4), tax-return (3), savings (3); 13, 2, 4, 2, 3, 3
- kids: gezin; 18, 18/0; 4-3-0-5-1-2-3; school-meeting (5), activity (4), doctor-visit (3); 12, 1, 3, 2, 1, 3
- running: personal; 26, 10/16; 4-10-4-0-2-4-2; training-month (10), race (4), physio (3), training-plan (3); 20, 1, 3, 1, 5, 3
- choir: personal; 22, 22/0; 2-8-1-3-0-4-4; rehearsal (8), concert (4), repertoire (4); 16, 1, 3, 1, 2, 3
- travel: gezin 10, personal 12; 22, 12/10; 4-2-1-0-2-7-6; trip (7), packing-list (4), booking (3); 14, 1, 2, 2, 3, 3
- everyday: personal; 33, 20/13; 5-4-14-0-2-2-6; recipe (8), appliance (6), car (3), gift-list (3); 20, 1, 4, 2, 3, 4
- people: gezin 5, personal 10; 15, 8/7; 15-0-0-0-0-0-0; person-card (15); 15, 0, 0, 0, 0, 2
- Total: gezin 75, personal 175; 250, 146/104; 61-37-29-30-25-35-33; 172, 15, 30, 18, 30, 30

Three firm cards are ref slots of their own domain: the Hoeksteen card
(house), the IJzerberg card (money), the rental card (travel).

**Against section A** (need in brackets): 250 engrams (240), 75 shared
(40), 18 files, six per format (12), 17 months (14), seven kinds of 25+
(six of 15), NL 58%, EN 42% (25%), 30 over 600 and 30 under 80 words
(25). The other 190 **must** be 150–300 words. 172 clustered (150), 15
replaced (12), 30 updated (20).

**Links.** Two named linkless engrams per domain (20; need 15). Outlines
plan 425 or more distinct link targets (A8 needs 375). No link exists
only for a count. Shared engrams link only to shared ones; personal ones
may link as `[[gezin:path.md]]`.

**Clusters must confuse.** Members share the words of a fact whose value
differs between them: the supplier across quotes, a rate in adjacent
periods, the phone line on each card. **Every** clustered engram names a
`competes` partner in its cluster and the attribute they differ on.
Titles and templates vary as real notes do. Every replaced pair and
updated engram sits in a cluster.

## 3. Formats

Data files are TOML. T1-schema writes `examples/`, one valid file per
format, both export files included; validator, exporter, tests and README
(C4) are built from them. `validate` rejects bad schema, duplicate or
unknown ids and refs, empty anchors, reversed periods, and items without
a manifest entry or the reverse. At stages `roster` and `facts`, a ref is
valid when an outline or `links/pairs.toml` declares it; from `world` on,
it must name an existing file.

**Timeline — `timeline.toml`.** `[[event]]`: `id` (`t-NN`), `date` or
`period` `[from, to]`, `summary`, `plan` (default false).

**Fact — `facts/<unit>.toml`.** `[[fact]]`:

- `id`: `<domain>-NNN`, never reused: F batch a (or lone F) 001–249, b
  250–499, E batches 500–599 and 600–699, X 700–799, L 800–849.
- Required: `domain`, `statement` (English, one fact), `about` (roster
  ids), `origin` (writing unit), and `date` or `period`. A fact's
  **start** is its `date` or its period's `from`.
- With a number, date, amount, name or code: `value`, `type` (`amount`,
  `number`, `date`, `name`, `code`, `text`) and `attribute` (such as
  `roof-quote-total`).
- **Canonical values:** `amount` and `number` match `-?\d+(\.\d+)?`
  (`1250`, `1.25`); `date` is ISO; any other form is rejected. Texts write
  values as Elke would; checks compare `value`s, never numbers read from
  text.
- `supersedes` and `change` (`replaced` or `updated`): both or neither.
- `plan = true` when it starts after 30 November 2026. `event`: optional
  timeline id.

**Roster — `roster.toml`.** `[[person]]`, `[[org]]`, `[[place]]`: `id`
(`p-`, `o-`, `pl-`), `name`, `aliases`, `roles` (both languages), optional
`phone` (`000 00 00 NN`), `email` (`.example`), `address`, and `card`, the
exact card ref. `[[word]]`: capitalised words that are not names (Peilnet,
Python, months). Card refs freeze at G1.

**Linked pairs — `links/pairs.toml`.** `[[pair]]`: `id`, `role` (as
written), `role_terms` (every form and synonym), `language`, `source`
(planned role engram ref), `card`, `bridge` and `asked` (fact ids),
`brief` (as for slots), `question` (written from the brief before the
pair's role engram and card exist), `context` (why the role means this
card at the source's date).

**Engram — `engrams/<space>/<path>.md`.** Ref `<space>/<path>.md`. Path:
lower case ASCII joined by `-`, unchanged by `normalize_path`, one folder
per domain (`huis/`, `geld/`, `kinderen/`, `lopen/`, `koor/`, `reizen/`,
`thuis/`, else the domain name). `+++` front matter with `title` and
`tags`, as in `src/reef/testaccount/person/engrams/`. Wiki links have no
labels. A replacing engram starts with the relation block `take_block`
parses; the old one is not edited. An **update in place** is one line,
`**Update 2026-11-15:** …`, below the old value.

**Manifest — `manifest/<unit>.toml`.** `[[engram]]`: `ref`, `kind`,
`language` (`nl`, `en`), `date` (written on), `cluster` (or `""`),
`competes` (`{ ref, attribute }`), optional `replaces`, `updates`
(`{ old, new, line }`: fact ids and the update line's date), `mentions`
(roster ids), `facts` (`{ id, anchor }`, at least one). `[[file]]`: `ref`,
`attached_to` (an engram in its space), `description`, `date`, `facts`.

**Anchors** match literally, white-space runs as one space: in an
engram, inside the title alone or the body alone (no front matter or
relation block); in a file, inside its page text (section 6).

**File — `files/<space>/<filename>`.** `.md`, `.txt` or `.html`, UTF-8,
unique names. Ref `<space>/file/<filename>`. Holds facts no engram states
in full: line items, terms, schedules.

**Outline — `outline/<unit>.toml`**, one per F unit. `[[engram]]`: ref,
kind, language, cluster, `competes`, length band (`short`, `middle`
150–300, `long`), planned link targets, replaced or updated role, fact
ids. `[[file]]`: ref, format, `attached_to`, fact ids.

**Slot — `slots/<batch>.toml`.** `[[slot]]`: `id`, `family`, `brief`,
`pool`, `near` (refs); a single question has `expect` (refs); a
conversation has two `[[slot.turn]]`, each with `brief`, `expect` and
`pool`. Pools: `updated`, `replaced`, `linked` at least the changed or
asked fact; `two_engrams` one fact per engram; others three or more. All
slot files together are the ledger.

**Brief.** One to three plain sentences: who asks, what Elke is doing,
and the expected engram's subject in everyday words. `validate` checks
that it quotes no anchor and names no fact value. A `code` brief also
names the code Elke has in front of her, exactly as it stands in the
expected item; the code is not the answer, so it gives nothing away.
`validate` checks that the brief holds a code `reef.codes` finds, and B2
that the question types one of the brief's codes (ruling 21).

**Draft — `drafts/<unit>.toml`.** `[[draft]]`: `slot` (or `slot` and
`turn`), `from` (the slot, turn or pair whose brief the writer read),
`brief` (that brief, verbatim), `why`, `text`. Saved before grounding.
When a draft moves, only `slot` changes. `validate` checks that `brief`
equals the brief of `from`.

**Question — `questions/<unit>.toml`.** `[[question]]`: `id`, `slot`,
`family`, `language`, `text` (equal to its draft), `why`, `facts` (all
the answer needs), `check` (one string, literally in an expected item),
`near` (neighbours a word search may return that do not answer; required
when an expected engram is clustered), and one `[[question.expect]]` per
item: `ref` and the `facts` it supplies.

**Conversation** (`follow_up`, `change_of_subject`): `id`, `slot`,
`family`, two `[[conversation.turn]]` with the other question fields, ids
`<id>-1` and `<id>-2`. It counts once toward its family; each turn is a
question for B1, B3, B4 and B6.

**B1, as it now reads.** Each expected item states, by its manifest
entry, every fact its `expect.facts` lists. The lists together equal
`facts`. Outside `linked` and `two_engrams`, every list equals `facts`.
`linked`: [role engram with the bridge fact, card with the asked fact],
`check` in the card. `two_engrams`: two items, each with a fact the other
does not state.

**Review — `reviews/<unit>-r<round>.toml`.** `unit`, `round`, `writer`
(`claude-opus-5.5`), `reviewer` (`gpt-6.2-sol`), `date`, `snapshot`; per
`[[item]]`: `id`, `revision`, `verdicts` (criterion to `good`, `fix`,
`bad`), `reason` (always), `suggestion` (optional), `names` (E and X:
every name found, `{ text, roster }`, `roster = ""` when unlisted); for
questions, B5's five `points` per turn, `premises`, and for `follow_up`
`alone` and `together`.

**Revision**: sha256 of the item and what its judgement rests on: for an
engram or file, its text, manifest entry and facts; for a question, its
fields, facts, draft, and every item it expects or names as `near`.
**Snapshot**: before each sitting, `stats --snapshot` writes
`reviews/snapshots/<digest>.json`, sha256 per engram, file, manifest
entry, fact, roster and pairs file. Corpus-wide judgements (B5 True,
removal test, `near`) bind to its digest.

## 4. Linked pairs, made honestly

A **role engram** names a person or firm only by a role word, followed by
a link to the **card**, whose path holds the name. The bridge anchor is
role plus link: `de dakwerker [[people/koen-de-paepe.md]]`. The card names
them and holds no role term. The asked fact stands in the card and nowhere
else.

Candidates (role; source; card; asked fact):

1. my manager; one-on-one after April 2026; Bram; phone
2. the data lead; Peilnet sync; Okan; working days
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

**Isolation, by machine** (B2 line): no item but the role engram holds
both a role term and the target's name, alias or card link; the card
holds no role term; no role term points to two cards; the question holds
a role term and not the target's name or alias. So "het vakantiehuis"
means Gérardmer only; Durbuy is "het huisje in Durbuy".

**Removal test, by review.** Sol removes the role engram, then the card,
and each time searches the rest (titles, paths, reverse links, aliases,
files) with `world.py find`. If either finds the answer, the pair fails.

**Gates for pairs.**

- **L0** (at G2): 18 rows of `links/pairs.toml`, from roster and timeline
  only; per pair the `brief` first, then the `question` from it. Sol
  checks that each question is natural and the role means the card at
  that date. F outlines take source, card and facts from it.
- **GL** (after G3, before other question units): the `linked` unit
  copies each pair's `question` verbatim as its draft (`slot` and `from`
  = pair id, `brief` = the pair's) and grounds it (section 5). A draft
  that does not ground fails its pair, unreworded. Sol reviews as for any
  question. G4 opens only when **12 or more** are `good`.
- **Replacements, owned by the `linked` unit.** For a failed pair it
  first has the domain's E unit remove the leak. Else it adds a pair as
  unit E-patch, in two fresh sessions: one, given roster, timeline and
  the domain's facts but no engrams, writes the row, brief before
  question; two writes facts 800–849, card and role engram. After review,
  the draft is copied and grounded as in GL.

## 5. Work units, sittings and order

**Who.** Claude Opus 5.5 (`claude-opus-5.5`) writes every unit; OpenAI
GPT-6.2 Sol (`gpt-6.2-sol`) reviews every unit; every record names both
(D1). Sol states each defect in `reason`; a `suggestion` is only that.
Opus rewrites in its own words.

**Caps.** No batch over 120 facts, 22 engrams, 30 turns or 60 slots. A
unit writes only its own files, in a fresh session given its inputs only.

**Units** (writes; size).

- T1-schema: `examples/`, `scripts/eval/world_schema.py`, README
  section (C4).
- T1-check: `validate`, `stats`, `find` in `scripts/eval/world.py`; check
  tests in `tests/test_eval_world.py`.
- T1-load: `export` in `world.py`; `scripts/eval/world_load.py` (loader,
  search, pilot); `seed.py` change; round trip and B6 tests;
  `.gitignore` for `build/`.
- R1: `roster.toml`, `timeline.toml`; ~50, ~28. L0: `links/pairs.toml`; 18.
- F-work-a/b, F-career, F-house-a/b, F-money, F-kids, F-running,
  F-choir, F-travel, F-everyday-a/b, F-people: facts and outline; 100,
  100, 90, 65, 65, 110, 80, 120, 90, 100, 70, 70, 75 facts.
- E-work-a/b, E-career, E-house-a/b, E-money, E-kids, E-running-a/b,
  E-choir, E-travel, E-everyday-a/b, E-people: engrams, manifest, added
  facts; 22, 22, 20, 14, 14, 22, 18, 13, 13, 22, 22, 17, 16, 15.
- X-a (work, career, house, money), X-b (the rest): files; 10, 8.
- linked: GL drafts and questions, pair replacements, E-patch; 15.
- Q0-1 … Q0-6: slots with briefs; plain 51; paraphrase 51;
  cross_language 27, identifier 20; updated 27, replaced 17; follow_up
  32, change_of_subject 16; file 20, two_engrams 17.
- plain-a/b, paraphrase-a/b, cross_language, identifier, updated,
  replaced, follow_up-a/b, change_of_subject, file, two_engrams: drafts
  and questions; 23, 23, 23, 23, 24, 18, 24, 15, 15 and 14
  conversations, 14 conversations, 18, 15.
- Integrator: merges, runs `validate`, takes snapshots, writes
  `reviews/rounds.md`; no content.

T1 units run in order; T1-load touches `world.py` and the test file only
after T1-check passes review. `linked` questions use their pair id as
slot; Q0 holds no linked slots. 264 family entries, 307 turns. Slots
carry 10% spare per family, rounded up (278, plus 18 pairs). Added facts
go in the E or X unit's own file and id range.

**Review sittings**, each under 60,000 words of material, measured with
`stats --words <units>` by the integrator, who splits any that is over.

- S1–S3: each T1 unit alone. S4: R1 and L0.
- F, by domain groups: S5 work, career; S6 house, money, kids; S7
  running, choir, travel; S8 everyday, people.
- E and X, same groups: S9 with X-a, S10, S11, S12 with X-b.
- S13: linked (GL). S14: Q0-1 to Q0-3. S15: Q0-4 to Q0-6. S16: the pilot.
- S17–S22: the other 11 question units, two per sitting. Later rounds:
  sent-back items of one stage together. Then the final sweep (section 7).

Sol gets the units, their expected and `near` items, and `world.py
find`.

**Gates.** Each checks finished inputs only.

1. **G0:** T1 tests pass on tiny worlds built from `examples/`.
2. **G1:** R1 passes `validate --stage roster` and review.
3. **G2:** F and L0 pass `--stage facts` (schema, A6, supersedes, outline
   sums, 425 links, `competes`) and review.
4. **G3:** E and X, per domain. `--stage world`: all A lines.
5. **GL:** section 4.
6. **G4:** Q0 batches in turn, then the **pilot**: plain-a, paraphrase-a
   and the first six entries of every other question unit, written,
   reviewed and measured (section 6). Then the rest. To close, all pass
   `--stage questions --complete`: B1–B5 on the delivered set.
7. **G5:** the final sweep is done; a fresh `just test-py
   tests/test_eval_world.py` writes the B6 record; `validate` holds on
   every line; `just lint` passes.

**Ledger and B3.** Q0 aims at 140 distinct expected engrams, 140 turns
expecting a clustered engram, at most three planned turns per engram.

- **The cap** (four turns per engram) holds after every unit, swap and
  spare taken; `validate --stage questions` always checks it.
- **The minima** (family sizes; 125 distinct and 123 clustered at 307
  turns, scaled to the actual count) are progress while G4 is open;
  `stats --usage` prints each deficit. A spare may be taken whenever the
  cap holds, preferring one that shrinks a deficit. Drops are always
  allowed (D3). `--stage questions --complete`, used at G4's close and by
  plain `validate`, adds the minima.

**Writing a question.**

1. Read the brief only. Write `why` and the question Elke would say.
   Save the draft with `from` and `brief`. Open no engram before this.
2. Ground it: open the expected items, pick the pool fact that answers
   the draft, and set `facts`, `check` and `near`. `text` stays the draft.
3. If no pool fact answers it, or it fits another family, move it to a
   free slot that fits; if none, drop it and draft afresh from a spare
   slot's brief. Never edit wording to fit.

About half the questions outside `cross_language` are Dutch.

## 6. The checking tool

`scripts/eval/world.py`, modern Python, ReST docstrings, no database or
network. `validate [--stage roster|facts|world|questions] [--items]`
prints the stage's lines, or all, exits 0 only when each holds, and
lists failing items with `--items`. `stats [--usage] [--words UNITS]
[--snapshot] [--diff OLD NEW] [--watch]` prints the ledger, B3 deficits,
coverage, sitting size, snapshot changes and watch hints. `find WORDS`
lists every item, path, title, alias and file holding them. `export
--out DIR` defaults to `build/`, ignored by git.

**Export, one schema.** `export.json`: `"format": "reef-eval-world"`,
`schema_version` 2, `digest`. `spaces`: `alias`, `engrams` with `path`,
`title`, `tags`, `date`, `body` (relation block taken out) and
`relations` (`{"replaces": [targets]}`); `files` with `filename`,
`description`, `date`, `text` (as written), `attached_to`.
`questions.json`: per turn `id`, `text`, `expected` (refs as
`measure_recall.ref_of` writes them), `kind` (family), and `answer` (=
`check`) on file questions only.

**Page text.** A file's pages are what Reef's worker makes of it:
`reef.reading.kinds.likely_kind(data, filename)`, then
`reef.reading.formats.text_parts(data, kind, 20_000)`, Reef's default
page size; HTML keeps its visible text only. Every world file gives
exactly one page; `validate` checks this and matches file anchors in it.

**Loader** (`world_load.py`), one function for the test and `seed.py`:

- Person: the test's fixture person; in `seed.py --private`,
  `world-<digest 12>@reef.local`, printed for `measure_recall.py
  --email`. A loaded digest is skipped.
- Order: by `date`, then path, so replacements come later and ties
  repeat.
- Engrams through `save_engram(..., tags=tags, channel="system",
  via=None, relations=Relations({LinkKind.SUPERSEDES: refs}),
  replacements_confirmed=True)`.
- Files as ready `Attachment` rows with `engram_id` of `attached_to`,
  `description`, `filename`, `object_key = world-<digest 12>/<filename>`
  (unique across loads). Pages: the page text, numbered from 1, `reader`
  the kind's value, as `filetext` stores a text read. `questions.json`
  writes file refs with that key.
- `seed.py --private` uses it only for an export with the format marker;
  every other export loads as before.

**Words.** Tokens: lower case, split on every non-letter, non-digit.
Distinctive: three or more characters, not on the stop list frozen at
G0. Tokens match when equal, or when one starts with the other and the
shorter has four or more letters. Reviewers judge compounds. `plain` and
`paraphrase` compare with the expected item's title and body.

**Phones (A4), by occurrence.** First take out dates: `YYYY-MM-DD`, and
`D/M/YYYY` with `/`, `.` or `-`. A candidate is a run of digit groups
joined by one space, dot, slash or hyphen, or led by `+`, with eight or
more digits. It must match `000 00 00 NN`. One exception: it lies inside
the anchor of a `code`, `amount` or `number` fact of the same item, that
anchor holds a word besides digits (`Dossiercode: 0471-23-45-67`) and
occurs exactly once in the item. Only that occurrence is exempt. A fact
with a phone attribute must match the pattern itself.

**Names (A4).** Allowed: roster names, aliases, addresses and `[[word]]`
entries. Every capitalised token must be part of one, except a sentence,
line, heading or list start whose lower-case form occurs elsewhere in
lower case. `mentions` holds exactly the roster entries whose name or
alias is in the text. The record's `names` must hold every capitalised
name the machine finds; the reviewer adds lower-case ones. A4 fails while
a current record misses one, or lists one with `roster = ""`.

**Lines** read `<id> <holds|fails|stale> <measure>` (`A9 fails
clustered=148/250 (59.2%) need>=60%`) and check the criterion, plus:

- A2: one manifest entry per item; anchors by the rule; every fact in at
  least one entry.
- (J) lines: every item has a current record, writer `claude-opus-5.5`
  and reviewer `gpt-6.2-sol`. A3, A5: no `fix` or `bad`. A11, and B5 per
  family: 95% `good`, no `bad`. A B5 record counts only with the final
  snapshot (section 7).
- A4: phones, names, and every `@` string ends in `.example`.
- A6: all dates and period ends of non-plan facts; the latest on or
  before 30 November 2026, 14 or more calendar months after the earliest.
  Plan facts start after that day.
- A7: words in the body, without front matter and relation block.
- A8: per engram, distinct `reef.indexfields.reference_targets` of the
  body after `take_block`, resolved with `resolve_references` in its
  space; each names an existing engram, and the average counts them.
- A9: a member counts when its `competes` partner is in its cluster and
  both state a fact with the same `attribute` and different values.
- A10: a superseding fact has the same `attribute` and `about`, a later
  start, and a different `value`: decimals or ISO dates by type; `code`
  and `name` case-folded without spaces or hyphens; `text` case-folded,
  white space collapsed. Replaced: unique `take_block` pairs equal to the
  manifest, old anchor in the old engram, new in the new. Updated: per
  `updates` entry, the `new` anchor stands on the `**Update <line>:**`
  line itself and the `old` anchor above it; `line` equals the new
  fact's start.
- B1: section 3.
- B2: `linked`: role engram links to card, `check` not in the role
  engram, isolation (section 4). `follow_up`: turn two has no token
  matching a title token of its expected engrams, stop words included.
  `updated`: an asked fact is the `new` of a checked A10 update of the
  expected engram. `replaced`: the expected engram is the newer of a
  checked A10 replaced pair. `cross_language`: language differs from
  every expected engram's. `two_engrams`: each item lists a fact the
  other does not state. `change_of_subject`: turns share no item and no
  domain.
- B3: section 5. B4: whole words, any case.

**B6.** Found means an expected engram **or file** in the first five
results. At the planned sizes the bounds are: `plain` 33 or more of 46,
`paraphrase` 18 or fewer of 46, all turns 108 to 245 of 307. `validate`
computes the bounds from the actual counts.

**Pinned settings.** Test, pilot and record use exactly
`search_engrams(principal, text, limit=5, semantic=False, rerank=False,
files=True)`; `REEF_FILE_TEXT` on; `REEF_SEARCH_FILES_IN_FIVE` 3 (Reef's
default); `REEF_SEARCH_MAX_RESULTS` 5 or more, so the effective limit is
5; `REEF_FILE_TEXT_PAGE_CHARS` 20,000; embedding URL empty. The test sets
each itself, never inheriting the environment.

**B6 record, `build/b6.json`.** Written before asserting, pass or fail:

- `inputs`: sha256 of `eval/world/` without `reviews/` and `build/`;
  `src/reef/` (migrations included); `scripts/eval/`;
  `tests/test_eval_world.py`; `pyproject.toml`. Never generated files.
- `settings`: the call, each pinned value as read back from Reef's
  settings at run time, and the effective limit.
- `turns`: per turn its id, family and the first five hits, each as kind
  and world ref (files by filename).

`validate` fails B6 on a missing or malformed record or other settings;
prints `stale` when a digest or the turn ids differ; else recomputes
found per turn from the current questions and applies the bounds.

**Pilot.** `world_load.py pilot TURNS`, a diagnostic: on the local
database only, it loads the world and searches the chosen turns with the
B6 code and pinned settings, writing `build/pilot.json` in the record's
shape with per-family rates projected to planned sizes. `validate` never
reads it.

**Tests: `tests/test_eval_world.py`.**

- Each check, passing and failing, on a tiny world in `tmp_path`, with
  these false passes: anchor across title and body; date or update line
  as phone; `0471-23-45-67`, `+32 471 23 45 67`, `0471.23.45.67`; a code
  anchor whose digits also follow "Bel"; a name missing from `names`;
  amount `1.250`; supersedes across attributes; a new value under a
  later update line; repeated or code-fenced link; B2 `updated` and
  `replaced` on the wrong engram; a role term beside the target's name
  elsewhere; a draft `brief` unlike its `from`; other B6 settings.
- Round trip on the test database, through the function `seed.py`
  calls: refs in both spaces, tags, links, replacement edges, attachment
  parents, descriptions; pages equal `text_parts` of each file, an HTML
  page holds no tag; a second load writes nothing. An ordinary schema-2
  export loads the old way.
- `validate` on the real world: all but B6 hold. Never skipped; required
  at G5 only.
- **B6:** a `graph` fixture person with `personal` and shared `gezin`,
  filled by the loader. The test pins and asserts the settings, then
  searches each turn alone, so Reef's ordering of replaced engrams
  applies. It writes the record, then asserts.

## 7. The loop

Each round: writers deliver, `validate --items` failures go back, Sol
reviews, Opus fixes. Sol checks:

- **T1:** each (M) line as worded. **R1:** A5. **F, L0:** dates,
  supersedes, a real `competes` per clustered engram, briefs leak no
  answer. **Q0:** coverage, fit, briefs leak no answer.
- **E, X:** A3, A5, A11; anchors say what the fact says; section 4;
  added facts; clusters confuse; every name in `names`.
- **Q, in two passes.** First the draft's `brief` and `text` only:
  Natural, and every premise into `premises`. Then True, Fits, No
  assumption, Stable; the removal test; competing answers; each `near`
  shares the question's wording or subject and answers differently.
  `updated`, `replaced`: it clearly asks the current value. `follow_up`:
  turn two alone is unclear (`alone`), clear after turn one
  (`together`). Reject contrived synonyms, needless qualifiers, edits
  made to move B6.
- **rounds.md:** each entry matches the records and `validate`.

T1, R1, F, L0 and Q0 pass with no `fix` or `bad`; E, X and Q by the
section 6 thresholds. A conversation is `good` only when both turns are.

- **Sent back:** every `fix` or `bad` item, with its record.
- **Watch hints:** `stats --watch` lists question records where a
  changed item shares words, names or role terms with the question, for
  an early recheck. Hints decide nothing.
- **Dropped:** an item not `good` after round four is deleted, or kept
  and listed as failing. Below a minimum, Opus adds an item; still short
  after round four: reported failing.
- **B6 repair.** An out-of-band run is reported with its counts. One
  repair round may follow, only for reasons Sol accepts on their own: a
  cluster that does not confuse, or a slot given a new brief and draft.
  Wording never changes to move B6. Still out of band: reported failing.
- **Freeze and final sweep.** After the last change to engrams, files,
  manifests, facts, roster or pairs, the integrator freezes the corpus
  and takes the final snapshot. Each question record with an older one
  is `stale`. `stats --diff <old> <final>` lists every item changed or
  added since, in full, whatever its words or language. Sol judges True,
  the removal test and each `near` against them and writes a record with
  the final snapshot; a second answer makes the question `bad`. A later
  corpus change voids the freeze.

**`reviews/rounds.md`**: per round the date, stage, `validate` result,
and per unit the writer, reviewer, items, good, fix, bad, sent back,
rechecked and dropped.
