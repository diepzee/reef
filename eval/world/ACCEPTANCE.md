# Acceptance criteria for the eval world

The world is accepted when every line below holds. **(M)** lines are checked
by `scripts/eval/world.py validate`, which exits 0 only when all of them
hold. **(J)** lines are judged by the model that did not write the item, item
by item, and recorded under `eval/world/reviews/`.

## A. The world

- **A1 (M) Size.** At least 240 engrams in two spaces: `personal`, and one
  shared space with at least 40 engrams. At least 12 files in text formats
  (Markdown, plain text, HTML).
- **A2 (M) Facts first.** Every fact has an id, a statement, a domain and a
  date or period. A manifest lists, per engram and per file, the facts it
  states, each with an anchor phrase that stands literally in its text.
  Every fact is stated in at least one engram or file.
- **A3 (J) Nothing unstated.** No engram states a specific fact (a number,
  a date, a name, an amount) that is not in the fact base.
- **A4 (M) Made up.** Phone numbers match `000 00 00 NN`. E-mail addresses
  end in `.example`. Every person, organisation and place named in an
  engram is in the world's roster.
- **A5 (J) Nothing real.** No name that makes a general reader in Belgium
  think of one particular real person, company or product: somebody
  famous, a well-known firm, a brand. An ordinary name that some real
  person happens to bear is fine; every realistic name is somebody's.
  Reviewers judge this from what they know and do not search the web for
  it. Generic technology (Python, Postgres), countries, cities and
  languages are allowed.
- **A6 (M) History.** Dated facts span at least 14 months and end on or
  before 30 November 2026, except facts marked as plans.
- **A7 (M) Variety.** At least six kinds of engram, each with at least 15:
  reference note, log with dated entries, how-to, meeting note, decision
  record, project or plan, list. Dutch and English each make up at least
  25% of the engrams. Lengths: the median is between 120 and 350 words, at
  least 10% are over 600 words and at least 10% are under 80.
- **A8 (M) Links.** Every wiki link resolves. Engrams average at least 1.5
  links. At least 15 engrams have none.
- **A9 (M) Confusable neighbours.** At least 60% of the engrams belong to a
  cluster of three or more engrams about the same kind of thing (yearly
  budgets, a series of meeting notes, several trips, several contracts).
  The manifest names each engram's cluster.
- **A10 (M) Change over time.** At least 12 pairs where a newer engram
  replaces an older one, written as Reef's `replaces` block, each with a
  fact whose value changed. At least 20 engrams that were updated in place,
  where a dated update changes a value.
- **A11 (J) Realism.** Each engram reads like a note this person wrote for
  themselves: no explaining what they would know, no test-speak, in keeping
  with the world. At least 95% are judged good and none bad.

## B. The questions

Families and their smallest size:

| Family | What it is | At least |
|---|---|---|
| `plain` | Names its answer: shares a word with the title or file name of its answer | 40 |
| `paraphrase` | Asks by description: shares no word with the title or file name of its answer (numbers and stop words such as "de" or "the" aside) | 20 |
| `cross_language` | Asked in Dutch, answered in an English engram, or the reverse | 20 |
| `identifier` | Looks up an exact code, number or name | 15 |
| `updated` | The answer is the value after an update in place | 20 |
| `replaced` | The answer stands in the engram that replaced another | 12 |
| `follow_up` | Two questions in one conversation; the second only makes sense after the first and does not name the subject | 25 |
| `change_of_subject` | Two questions in one conversation about unrelated things | 12 |
| `linked` | One engram says who or what is meant, by a role; the fact stands in a linked engram under that person's or thing's own name. Neither is enough alone | 8 |
| `file` | The answer stands inside a file | 15 |
| `two_engrams` | The answer needs two engrams; both are expected | 12 |
| `code` | Types a code the person has in front of them, such as a file or customer number, and asks about the note that holds it; the code is not the answer | 15 |

No question is reworded to enter or leave a family: the family follows from
the question as a person would ask it (rulings 8 to 10 of 29 November 2026
in `reviews/RULINGS.md` say why `paraphrase` and `linked` changed).

- **B1 (M) Traceable.** Every question has an id, a family, a language, its
  text, the facts it asks about, the engrams or files expected, and a check
  phrase. Each expected item is given the facts it must supply, and states
  them in the manifest. Together the expected items state every fact the
  question asks about. In every family except `linked` and `two_engrams`,
  each expected item states all of them by itself. The check phrase stands
  literally in an expected item. Ids are unique and no text occurs twice.
- **B2 (M) Family rules.** `linked`: the two engrams are joined by a wiki
  link, and the check phrase does not stand in the first. `follow_up`: the
  second question holds no word of the expected engram's title.
  `replaced`: the expected engram replaces another. `updated`: the facts
  asked about have an earlier value. `cross_language`: the question's
  language differs from the expected engram's. `two_engrams`: exactly two
  expected engrams, each stating a fact the other does not. `code`: the
  question holds a word that `reef.codes` recognises as a code, that word
  stands in an expected item, the check phrase is not the code, and the
  brief of the question's slot names the code.
- **B3 (M) Counts and spread.** Every family has its smallest size. No
  engram is expected by more than four questions. At least half of the
  engrams are expected by at least one question. At least 40% of the
  questions expect an engram that has confusable neighbours (A9).
- **B4 (M) Stable.** No question holds "vandaag", "gisteren", "morgen",
  "today", "yesterday" or "tomorrow".
- **B5 (J) Worth asking.** Each question is judged on five points:
  1. **Natural:** a person would ask this, in these words.
  2. **True:** the facts answer it, and no engram that is not expected
     answers it as well.
  3. **Fits:** it meets its family's definition above.
  4. **No assumption:** it asserts nothing the engrams do not say.
  5. **Stable:** its answer does not depend on the real date.

  In every family at least 95% are judged good and none bad.
- **B6 (M) Not too easy, not impossible.** With the world loaded in the
  test database, every question is searched by words alone. Each question
  of a conversation is searched by itself, without the one before it. An
  answer counts as found when an expected engram or file is in the first
  five results. `plain`: at least 70% found. All questions together: between
  35% and 80%. The rate of every family is recorded.

## C. The tooling

- **C1.** `scripts/eval/world.py validate` checks every (M) line and prints
  one line per criterion with its number and whether it holds. `stats`
  prints the counts and distributions. `export` writes the world in the
  format `scripts/eval/seed.py --private` loads, and the questions in the
  format `scripts/measure_recall.py` reads. It also writes them as sets and
  sessions (`build/recall_sets.json`): one set per family, each conversation
  as one session, and a `linked` question expecting only the item that
  holds its answer (ruling 18).
- **C2.** `tests/test_eval_world.py` runs the validation, and the check of
  B6 against the test database.
- **C3.** `just test-py tests/test_eval_world.py` and `just lint` pass.
- **C4.** `eval/world/README.md` says how to add to the world and how to
  run the checks.

## D. The process

- **D1.** Everything one model wrote has a review by the other model under
  `eval/world/reviews/`, naming both.
- **D2.** `eval/world/reviews/rounds.md` records each round of the loop:
  what the validation said and how many items each review sent back.
- **D3.** An item that still fails after four rounds is dropped or reported
  as failing. It is never passed in silence.
