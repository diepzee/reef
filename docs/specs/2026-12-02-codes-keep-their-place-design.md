# A typed code keeps its place, then a smaller merge constant (2 December 2026)

**Status, 8 December 2026:** `REEF_SEARCH_RRF_K` is 10 and typed codes come
first by default (`REEF_SEARCH_CODES_FIRST` on; each account can turn it off
in Memory settings). See `docs/memory/search.md`. The status below is history.

**Status, 2 December 2026:** `REEF_SEARCH_RRF_K` is 20 (PR #217). Steps 1 to 3
are built behind the flag `REEF_SEARCH_CODES_FIRST`, off. Steps 4 and 5 are
not done yet. Where this document says a rule ships on with no switch of its
own, that is replaced: it ships behind the flag.

Design for RUG-104. It builds on `docs/specs/memory-engine.md`, section
2.2, and on the report `docs/eval/2026-12-01-fusion-eval-world.md`.

## Intent

Search merges a ranking by words and a ranking by meaning with reciprocal
rank fusion. Its constant `REEF_SEARCH_RRF_K` is 60. Measured on 1 December:

- A smaller constant finds far more of what only meaning can find. On the
  eval world, a question in one language about a note in the other is found
  in the first five 10 times in 26 at 60, and 23 times at 10.
- The same smaller constant lets a **typed code** fall behind engrams that
  are close in meaning. Somebody who types `RUG-35` or `hk-310452` wants the
  engram that holds it, first. A test guards this and fails below 20.

Today the large constant protects codes by accident. This design protects
them by a rule of their own, so the constant can go down for the rest.

In this design a **code** is what a person copies or types exactly: a
ticket, customer, policy or file number, a number plate, a meter number,
an e-mail address.

## What changes for a person

- Typing a code finds the engram that holds it first, whatever the model
  makes of the other words. Today that holds while the model places it
  within about the first 60; with the rule it holds always.
- After step 3, a question asked in Dutch about a note in English, or the
  reverse, is found far more often. So is a note found only by meaning.

## Design

### 1. Which words of a question are codes

Decided in Python, on the question as typed. Split on white space and strip
punctuation at both ends of each word (`?`, `,`, `.`, `!`, `:`, `;`,
brackets, quotes). A word is a code when:

- it holds `@` with a letter on both sides (an e-mail address), or `://`;
  or
- it holds a digit, and also a letter or one of `-`, `_`, `.`, `/` inside
  it, or it is at least five characters long.

It is **not** a code when it is only:

- a year or a period: `2026`, `2025-26`, `2025-2026`;
- a date: `17/11`, `17-11-2026`, `17.11.2026`;
- a number with a short unit or ordinal ending of at most three letters:
  `10km`, `5ml`, `30min`, `3de`, `2nd`.

Examples that are codes: `RUG-35`, `2027-031`, `hk-310452`, `1SAG4471203`, `2HNV952`,
`mv-25-0418`, `VK-044`, `kw-pn2-2025`, `22914`,
`hilde.verhaegen@hydrolune.example`.

Not caught, on purpose: a number of four digits or fewer (`2316`, `4172`),
which is too often an amount or a year; a phone number written with spaces;
a word in capitals without a digit (`ADR`, `SLA`). A person searching for
those still has the search by words, as today.

### 2. Which results hold the code

A word hit **holds a code** when its search vector matches that code, parsed
the way the search vector was built: `websearch_to_tsquery` in English or
Dutch. Postgres splits `RUG-35` into `rug` followed by `-35`, so the match is
a phrase match, and `RUG 35` written elsewhere matches too. That is wanted.

For a file, its own row and its pages count, as for any word hit.

The flag is computed in the same statement as `sure` (`_RANKING_SQL`),
from one extra parameter: the codes of the question, or none. A question
without a code runs the statement it runs today.

### 3. What holding a code is worth in the merge

In `search.fuse`, a hit that holds a code counts in the meaning ranking at
its place by words, or at its real place by meaning if that is better:

```
by_meaning = rank if by_meaning is None else min(by_meaning, rank)
```

So the best word hit that holds the code scores `(1 + weight) / (k + 1)`,
the most any result can score. It comes first at any `k`, unless another
result is first in both rankings. Several results that hold the code keep
the order of the word ranking among them.

What does not change:

- The other kinds of `sure` hit (an engram not embedded yet; in a short
  query, an engram that holds every word, and a file) keep today's rule:
  their word place counts only when they are missing from the meaning
  ranking.
- A question with a quoted phrase or an exclusion is still searched by
  words only.
- Replaced engrams still step back, and files keep their share of the
  first five.
- The reranker (1,000 engrams or more) still reorders the first 15. See
  "Left open".

### 4. Questions that type a code, in the eval world

The eval world has no question in which a code is typed. Its `identifier`
family asks for a code ("Wat is ons klantnummer bij de verzekering?"); it
never types one. So the measurements could not see this cost.

A new family, `code`: Elke has a letter, an e-mail or a screen in front of
her with a code on it, and asks about the note that holds that code. For
example: "Er kwam een brief over dossier hs-26-07731, wat was dat ook
weer?" The answer is something else in the note than the code itself.

- At least 15 questions, from the codes the world already holds (at least
  19, see the `identifier` family). No engram, file or fact changes.
- Each question names a code that step 1 recognises, and the code stands in
  the expected engram or file. The checking tool checks both (criterion
  B2).
- `near` names the notes closest in subject that do not hold the code:
  the other insurance notes for a policy number, the other cars for a
  number plate.
- Written and reviewed as the other families were: Claude Opus 5.5 writes
  from a brief, GPT-6.2 Sol reviews on the five points of B5, and I read
  every question before the family counts. The world itself stays frozen
  (ruling 17); a ruling in `eval/world/reviews/RULINGS.md` opens it for
  this one family.

### 5. Measuring, then choosing the constant

With the rule in place, measured on the eval world (in the made-up test
account), the benchmark slice and the private set (locally), at `k` 60, 20,
10 and 5. Numbers only, as on 1 December.

The rule passes when, at `k` 60:

- no family of any set loses an answer in the first five, and
- the `code` family is at least as good at first place as without the
  rule.

Then the constant. A value of `k` qualifies when:

- `test_the_engram_with_the_exact_words_is_not_pushed_out` passes at it;
- the `code` family at first place is at least what it is at 60;
- the benchmark slice and the private set lose nothing in the first five
  against 60.

Of the values that qualify, the one with the most answers in the first five
on the eval world is proposed. On a tie, the larger one, which is closer to
today. Before the default changes, the full benchmark (470 questions,
18,239 engrams) runs once at that value and at 60.

## Rollout

- **The rule ships on, with no switch of its own.** At `k` 60 it changes
  only a code hit that the model places below 61, which step 5 measures.
  If it misbehaves, the change is reverted.
- **The constant is the switch.** The default changes in its own pull
  request, with the measured table in the comment beside the setting.
  `REEF_SEARCH_RRF_K=60` on Railway puts today's behaviour back without a
  deploy.
- The constant's pull request carries a changelog line; the rule's does
  not, because at 60 nobody would notice it.
- Switching the default is Wouter's decision, from the numbers.

## Tests

- The word list of step 1: every example above, each way.
- `fuse`: a code hit at word place 1 and meaning place 50 comes first at
  `k` 5 against fifty results close in meaning; two code hits keep their
  word order; without a code the result is what it is today.
- The existing test `test_the_engram_with_the_exact_words_is_not_pushed_out`
  passes at `k` 5, 10, 20 and 60.
- A question without a code gives the same results as today (compare the
  merged ranking with and without the new parameter).
- The `code` family in `tests/test_eval_world.py`, as the other families.

## Documentation

- `docs/specs/memory-engine.md`, section 2.2: the rule for codes, under
  "Three more rules"; the new value of `k` once chosen.
- The same section says today that in a short question "an engram that
  holds every word keeps its place whatever the meaning ranking says". The
  code does that only when the engram is missing from the meaning ranking.
  That sentence is corrected to what the code does; the behaviour stays.
- `docs/eval/2026-12-01-fusion-eval-world.md` gets the measurements of
  step 5, or a new report beside it.
- The comment beside `rrf_k` in `src/reef/config.py` gets the new table.

## Left open, for Wouter

1. **The word list.** Is step 1 the right line? The main choice is
   leaving out numbers of four digits or fewer: it keeps years and amounts
   out, and also lets a short house or bib number fall back to the search by
   words.
2. **The reranker.** Above 1,000 engrams the reranker reads the first 15
   again and may move a code hit down. Proposal: leave it for now. Nobody
   is above 1,000 engrams, and the reranker reads the code in the text, so
   it is likely to keep it high. Measure it when the first memory gets
   there.
3. **How heavy the review of the `code` family is.** Proposal: one writing
   unit and one review sitting with up to three rounds, not the whole
   pipeline of the eval world.

## Out of scope

- First place across languages. With `k` 10, 6 of 26 cross-language
  answers come first, against 16 with meaning alone. A constant does not
  fix that.
- Follow-up questions searched without their first question.
- Priming and spreading (off, RUG-38).
