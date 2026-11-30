# The eval world

One made-up world that every part of Reef's memory engine is judged on:
search by words and by meaning, follow-up questions, links, replaced
engrams, files, and later associations and dreaming.

Everything in it is invented. No real person, company, address or number.

## Why it exists

Reef's other test data cannot carry this:

- The public benchmark (`scripts/eval/README.md`) is chat sessions. It has
  no links, no files and no conversations with follow-ups.
- The made-up test account (`src/reef/testaccount/`) has 34 short engrams.
  Plain search finds nearly everything in it, so nothing can show a gain.
- A real person's own engrams are private and are not test material.

## How it is built, and why that way

Three earlier attempts at test questions failed in the same way: a model
read some notes and wrote questions about them. The results were riddles
nobody would ask, questions that asserted things the notes did not say, and
"hard" questions made hard by stuffing in odd words.

So this world is built the other way round:

1. **Facts first.** The world starts as a list of made-up facts, each with
   an id.
2. **Engrams from facts.** Every engram is written from facts and records
   which ones it states.
3. **Questions from facts.** Every question names the facts it asks about,
   so its answer is known by construction. No model guesses an answer from
   a text.
4. **The writer never judges its own work.** Two models take part, from two
   providers: Claude Opus 5.5 and OpenAI GPT-6.2 Sol. What one writes, the
   other reviews.
5. **Machines check before models do.** `scripts/eval/world.py validate`
   checks everything that can be checked without judgement.

`ACCEPTANCE.md` is the bar. The work loops until every line of it holds.

## Rules for anyone, person or model, who works on it

- Write what this made-up person would write for themselves. No note
  explains itself to a reader; no question is bent to make a test harder.
- A question is something a person would say to their assistant, in those
  words. If you would not say it, do not write it.
- Never assert in a question something the engrams do not say.
- Nothing real. Phone numbers look like `000 00 00 NN`; e-mail addresses
  end in `.example`.
- The world is frozen on **30 November 2026**. Nothing depends on the real
  date.
- Read and write only inside this repository's checkout. Never read
  `~/.reef-eval-private` or `~/.reef-conversations`. No production.

## Where things are

Every data file is TOML, except engrams (Markdown) and stored files.
`examples/` holds one small, valid file of each kind. Copy from there.
The full rules are section 3 of `plan/PLAN.md`; the code that checks them
is `scripts/eval/world_schema.py`.

| Path | What it holds |
|---|---|
| `roster.toml` | Every person, organisation and place, and capitalised words that are not names |
| `timeline.toml` | What happened when, as events `t-NN` |
| `links/pairs.toml` | Linked pairs: a role engram, the card it points to, and the question |
| `facts/<unit>.toml` | The facts, one `[[fact]]` each, with an id such as `house-002` |
| `outline/<unit>.toml` | The engrams and files a unit plans, before they are written |
| `engrams/<space>/<folder>/<name>.md` | The engrams, with `+++` front matter |
| `files/<space>/<name>` | Stored files: `.md`, `.txt` or `.html` |
| `manifest/<unit>.toml` | Per engram and file: the facts it states, each with an anchor |
| `slots/<batch>.toml` | Questions still to write: a brief, a pool of facts, the expected items |
| `drafts/<unit>.toml` | Questions as first written from the brief alone |
| `questions/<unit>.toml` | The finished questions and conversations |
| `reviews/<unit>-r<round>.toml` | The other model's verdict per item |
| `reviews/overrides.toml` | The owner's rulings that set a reviewer's point aside (ruling 14) |
| `reviews/history.toml` | Ids dropped or renamed after a review, so old records still pass (ruling 16) |

A ref names an engram as `<space>/<folder>/<name>.md`, such as
`gezin/huis/dak-offerte-2026-05.md`, and a file as
`<space>/file/<name>`. The spaces are `personal` and `gezin`.

## How to add to the world

Work in this order. Each step builds on the one before.

1. **A name.** Add every new person, organisation or place to
   `roster.toml`. Phone numbers look like `000 00 00 NN`; e-mail addresses
   end in `.example`.
2. **A fact.** Add it to your unit's `facts/<unit>.toml`. Use the next free
   number in your unit's range (section 3 of the plan). Give the value in
   its plain form: `1250`, not `1.250` or `1,250`; dates as `2026-05-08`.
   When a fact changes an earlier one, give `supersedes` and `change`.
3. **An engram.** Write `engrams/<space>/<folder>/<name>.md` with a title
   and tags in the front matter. Then add its `[[engram]]` entry to your
   unit's `manifest/<unit>.toml`, with every fact it states and an anchor:
   words that stand in the engram exactly as written.
   - To **replace** an engram, start the new one with
     `---`, `replaces: [[<folder>/<name>.md]]`, `---`, and leave the old one
     as it is.
   - To **update** a value in place, add one line below the old value:
     `**Update 2026-05-20:** …`, and list it under `updates` in the
     manifest.
4. **A file.** Put it in `files/<space>/` and add a `[[file]]` entry to
   the manifest, attached to an engram in the same space.
5. **A question.** Pick a slot, read only its brief, and write the draft in
   `drafts/<unit>.toml`. Then open the expected items, and write the
   question in `questions/<unit>.toml` with the facts it asks about and a
   check phrase. The question's text stays the draft's text.

## How to run the checks

From the repository root:

```sh
uv run python scripts/eval/world.py validate              # every machine-checked line
uv run python scripts/eval/world.py validate --stage facts  # only what exists by then
uv run python scripts/eval/world.py validate --items      # also list the failing items
uv run python scripts/eval/world.py stats                 # counts and spreads
uv run python scripts/eval/world.py stats --usage         # B3 needs and the ledger
uv run python scripts/eval/world.py export                # build/: export.json, questions.json, recall_sets.json (sets and sessions, ruling 18)
just test-py tests/test_eval_world.py                     # the tests, B6 included
just lint
```

At gate G5, run the tests with the gate set, so the real world must hold
every line and B6 must hold its bounds:

```sh
EVAL_WORLD_GATE=G5 just test-py tests/test_eval_world.py
```

Without it, the tests on the real world only print what they find.

The stages are `roster`, `facts`, `world` and `questions`, in the order the
world is built. A stage checks its own files and those of the stages before
it. At `roster`, only the form of a ref is checked. At `facts`, an outline
or `links/pairs.toml` must declare it. From `world` on, the engram or file
must exist.

`validate` exits with 0 only when every line holds. A line that fails says
what it measured and what it needs, such as
`A9 fails clustered=148/250 (59.2%) need>=60%`. A third status, `stale`,
means a review record or the B6 record was made before something it rests
on changed. A stale line does not hold: review again, or run the tests
again for B6. A file that has the wrong form fails the `schema` line and
the lines that read it; `validate` still prints every line.

### Rules the tools add to the acceptance criteria

The plan (`plan/PLAN.md`, sections 3 and 6) makes some criteria exact.
The checks follow the plan, so these hold besides `ACCEPTANCE.md`:

- **Values.** An `amount` or `number` is written one way: digits, an
  optional `-`, and an optional decimal point with no trailing zero.
  `1250` and `1.25` pass. `1.250` is refused, because a Dutch text means
  1250 by it; so are `1,250` and `1250.0`.
- **A1.** The shared space is `gezin`. Only `.md`, `.txt` and `.html` files
  count.
- **A2.** Every stored file gives exactly one page.
- **A4.** Files are checked too. `mentions` names exactly the roster
  entries in the text. A name matches with the case of each word's first
  letter as the roster writes it; the other letters may differ. Wiki
  links and e-mail addresses are not names. A review record of an engram
  or file has a `names` list, even an empty one, with each name as written
  and its roster id.
- **A6.** `plan = true` exactly when a fact starts after 30 November 2026.
- **A7.** A `log` counts as a log only with two lines that start with a
  date. A language label counts only when the note's Dutch-only and
  English-only common words do not point to the other language. Words are
  counted without HTML entities, tags and Markdown marks.
- **A8.** Links have no labels. A link to the engram itself does not
  count. A shared engram writes its links without a space name.
- **A9.** Each clustered engram names a `competes` partner. The two
  differing facts' anchors share a word. A cluster under three engrams
  does not count, but does not fail A9 either.
- **A10.** The manifest and the relation block name the same pairs. A
  replacing engram is dated after the one it replaces. The old and new
  fact have the same type. An update line inside a code block does not
  count.
- **B1.** Texts compare without regard to case and white space. A linked
  question expects [role engram with the bridge fact, card with the asked
  fact].
- **B2.** Every expected item is checked: each fact of an `updated`
  question is a new value, each item of a `replaced` question replaces
  another, a `cross_language` question expects engrams only, and a `file`
  question expects a file. A `linked` role engram does not name the
  target, and its bridge anchor is a role term, then the link to the card.
  `plain`, `paraphrase` and `follow_up` compare words as section 6 of the
  plan says.
- **B3.** A `file` question counts toward its family only when it expects
  a file.
- **Loading.** The loader checks the export before it writes anything. It
  never overwrites: an engram or file that is there already must equal
  the export, or the load stops.
