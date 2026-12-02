# Typed codes on the eval world (2 December 2026)

RUG-104. Measured on the made-up test account in production, through the
product code, in one-off processes. Settings were changed inside the
measuring process only. Numbers only, nothing logged.

**Finding: on the eval world, the switch "Typed codes first" changes
nothing, and a lower merge constant costs typed codes nothing.** The new
`code` family (21 questions that type a code) finds its note at first place
18 times and in the first five 21 times, at every setting.

## Result

Answers in the first five, and at first place, per family.

| Variant | All @5 (305) | All @1 | Code @1 / @5 (21) | Cross-language @5 (26) | Linked @5 (8) | Follow-up, second @5 (26) |
|---|---:|---:|---:|---:|---:|---:|
| Today: `rrf_k` 20, switch off | 274 | 199 | 18 / 21 | 16 | 5 | 16 |
| `rrf_k` 20, switch on | 274 | 199 | 18 / 21 | 16 | 5 | 16 |
| `rrf_k` 10, switch off | 282 | 202 | 18 / 21 | 23 | 6 | 15 |
| `rrf_k` 10, switch on | 282 | 202 | 18 / 21 | 23 | 6 | 15 |
| `rrf_k` 5, switch off | 280 | 206 | 18 / 21 | 23 | 6 | 13 |
| `rrf_k` 5, switch on | 280 | 206 | 18 / 21 | 23 | 6 | 13 |
| Meaning only | 275 | 216 | 18 / 21 | 23 | 6 | 11 |

The other families are equal across the switch; their numbers are in the
raw file beside this report.

## Why the switch changes nothing here

- In this world the model already places the note that holds a typed code
  high by meaning. The case the switch guards against, a code note that
  the model places low among many notes close in meaning, does not occur
  in these 21 questions. The test
  `test_the_engram_with_the_exact_words_is_not_pushed_out` still builds that
  case on purpose, and the switch passes it at every `k`.
- The three questions not at first place (`code-03`, `code-06`, `code-11`)
  ask about a note that a newer note **replaced**: the 2025 energy contract,
  the first roof quote, the swimming lessons of last school year. Search
  moves a replaced engram behind current ones after the merge, so the
  switch cannot help. Checked: each code stands in its note, the stored
  search vector matches it, and the switch was on for the account.

## What this means

- Lowering `rrf_k` from 20 to 10 gains 8 answers in the first five on this
  world (274 → 282), 7 of them across languages, and loses one second
  question of a follow-up. Typed codes lose nothing.
- On the benchmark slice and the private set, `rrf_k` 10 lost nothing
  against 60 (report of 1 December).
- The switch is cheap insurance for the case this world does not hold.

## Open

1. Should a typed code also overrule "replaced engrams step back"? Somebody
   who types the number of the old contract probably wants the old
   contract. That changes how replaced engrams behave and is a separate
   decision.
2. The full benchmark (470 questions) at the chosen `k`.

## Method

Production commit `ab55fa5`; frozen world, 250 engrams and 18 files in the
flagged test account; questions from `world.py export` on branch
`feat/eval-world-code-family` (305 turns). Every question searched by
itself, five results, priming and spreading off, file reading and
embeddings on. One run per variant; earlier runs of this world were the
same across three repetitions. Script: `scripts/eval/world_fusion.py`.
