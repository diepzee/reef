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
