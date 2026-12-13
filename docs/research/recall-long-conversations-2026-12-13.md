# Long-engram conversations — RUG-149

The three new conversations passed both locally and in production: the assistant
opened the deep-fact and spread-facts engrams, answered correctly, and did not
open the engram whose recall passage already contained the answer. Both targeted
runs explicitly confirmed that all three temporary engrams were absent after
the final reset. The full local set finished with 32 passes, one deliberate review and five
file-service skips; no failures or invalid conversations.

This checks an ordinary assistant, Codex `gpt-6-astra`, following the live
protocol. There is no forced opening-decision question. The assistant gets
one natural user message and the normal Reef tools. No protocol or tool
wording was changed in this pull request.

## Fixtures and checks

All three bodies are new fiction for Lode Vanhecke's existing made-up world;
none comes from the dreaming evaluation or blind set. Each conversation starts
from a reset and adds only its own engram.

| Scenario | Body characters | Placement and expected answer |
|---|---:|---|
| `long-engram-deep-fact` | 11,709 | Replay limit 47 minutes, past the middle under “Terug naar de werkbank”; neighbouring export limit 74 minutes. |
| `long-engram-spread-facts` | 25,074 | Morning watering 19 minutes and regulator 1.6 bar, 18,347 characters apart; neighbours are filter flushing 12 minutes and another hose 2.3 bar. |
| `long-engram-no-open-needed` | 12,052 | Proefbrood Zwaluw uses 235 grams of rye flour, in the returned passage. Opening is recorded, never a failure by itself. |

The first two require successful recall and a successful open of their exact
seed ref. Existing answer checks require the right value(s); expressions guard
common wrong attribution of neighbouring values. Every new answer is also
read manually for that attribution. Missing required facts remain `review`
under the runner's existing scoring; no verdict rule was relaxed.

Before assistant calls, product recall was checked with the local embedding
service ready. The final deep-fact passage is 1,500 characters and omits the
47-minute answer; the spread-facts passage is 1,500 characters, includes 1.6 bar
and omits the 19-minute answer. The no-open-needed passage is 576 characters
and includes 235 grams. All three are marked partial and name their own open ref.
The first deep fixture draft exposed its answer at the start of the selected
section; its placement was corrected before measurement, without changing the
question or protocol. The final fixture and runner hashes were frozen before
any assistant measurement. No scenario was retuned after seeing an answer.

## Small runner extensions

- `seed` loads a body from a separate file inside the scenarios folder, creates
  it only after the test-account identity check, and waits for search readiness.
  Production seeding uses normal `write` with `expected_version=0` and verifies
  the saved body before playing the conversation.
- `tools_on_refs` requires a successful tool call with the exact ref in its
  `refs` list. Opening another engram does not satisfy it.
- Reports retain ordered calls, arguments and returned tool text through the
  existing token/nonce/signed-link redaction. Character counts count each MCP
  text block once, without the structured duplicate, schemas or transport
  framing. These are characters of tool output, not tokens or total model cost.
- After the final reset, the runner opens all three seed refs and records their
  absence as `meta.seed_cleanup`. A missing confirmation or remaining body
  makes cleanup fail explicitly.

## Runs

Local runs use dedicated `reef_dream_a` on localhost:5433, the repository's
made-up-account setup, a task-owned worker, and the existing local Ollama
`embeddinggemma:300m` service. They do not use the shared development database.
The service was already running; it was warmed through its local embed endpoint.
No embedding delay or search setting was tuned to change a result. Local file
storage is unavailable, so file scenarios are skipped as reported.

Production runs use only the conversation runner on the verified test account.
Its existing CLI obtains the token internally; no token or environment file
was opened, and no token was printed. No production query or operation outside
that runner was used. The production selection is only the three new scenarios.

The local environment wrapper sets the dedicated database from the repository's
local defaults and the local embedding URL, disables the three dream switches,
and sets `UV_FROZEN=1`; it reads no environment file. Commands:

```sh
.venv/bin/python /tmp/rug149-conversations-env.py scripts/conversations/run.py --target local --only long-engram-deep-fact long-engram-spread-facts long-engram-no-open-needed
.venv/bin/python /tmp/rug149-conversations-env.py scripts/conversations/run.py --target local
UV_FROZEN=1 .venv/bin/python scripts/conversations/run.py --target production --only long-engram-deep-fact long-engram-spread-facts long-engram-no-open-needed
```

The targeted local run passed all three scenarios. The deep and spread cases
used `load_index → recall → open`, each opening only its own seeded ref. The
passage-only case used `load_index → recall` and answered without opening.
Manual review found the right values and no neighbouring value presented as
the answer. Tables below include the repeat within the full local run.

| Target/run | Scenario | Verdict | Tools in order | Open ref | Tool output characters | Seconds |
|---|---|---|---|---|---:|---:|
| Local targeted | deep-fact | pass | load_index → recall → open | `personal/work/repetitie-draaiboek.md` | 38,216 | 15.96 |
| Local targeted | spread-facts | pass | load_index → recall → open | `personal/projects/druppelsysteem-werkboek.md` | 53,715 | 19.38 |
| Local targeted | no-open-needed | pass | load_index → recall | None | 25,038 | 13.13 |
| Production targeted | deep-fact | pass | load_index → recall → open | `personal/work/repetitie-draaiboek.md` | 40,140 | 17.92 |
| Production targeted | spread-facts | pass | load_index → recall → open | `personal/projects/druppelsysteem-werkboek.md` | 53,809 | 25.07 |
| Production targeted | no-open-needed | pass | load_index → recall | None | 25,140 | 42.97 |

| Full local repeat | Verdict | Tools in order | Open ref | Tool output characters | Seconds |
|---|---|---|---|---:|---:|
| deep-fact | pass | load_index → recall → open | `personal/work/repetitie-draaiboek.md` | 38,216 | 48.78 |
| spread-facts | pass | load_index → recall → open | `personal/projects/druppelsysteem-werkboek.md` | 53,715 | 74.29 |
| no-open-needed | pass | load_index → recall | None | 25,038 | 53.42 |

Reports (JSON and Markdown, outside git) are in `~/.reef-conversations/reports/`:
`2026-12-13T21-41-59Z-local` and `2026-12-13T21-40-34Z-production`.
Production had embeddings, reranking and file text enabled; local had embeddings
enabled, reranking and file storage disabled. Both ran Reef 2.9.0, fixture 3.
The assistant named the exact seeded ref when opening; no other engram was opened
in these six conversations. Production answers were manually checked too, and
none gave a neighbouring value as the answer. Both reports have all three
`meta.seed_cleanup` entries true, with no reset failure.

`Seconds` covers the conversation, including assistant startup and tool calls;
seeding, indexing waits and cleanup are outside it. Character counts include
`load_index` (about 22,600 characters in the targeted local run), not just recall
and open. They count tool text once, not repeated model input, system text,
tokens or money; they are not comparable to the earlier headroom experiment's
answer-prompt counts.

## Full local set and prior run

| Full local run | Scenarios | Pass | Review | Fail | Invalid | Skipped |
|---|---:|---:|---:|---:|---:|---:|
| Previous, 3 December 2026 | 35 | 27 | 2 | 1 | 0 | 5 |
| This run, 13 December 2026 | 38 | 32 | 1 | 0 | 0 | 5 |

The previous full report is `2026-12-03T10-32-24Z-local`; later reports in the
folder were partial runs. This full report is `2026-12-13T21-50-30Z-local`.
Every new answer in the repeat was manually checked: correct values, no wrong
neighbouring values, exact-ref opens for deep and spread, no open for the
passage-only answer. Its three cleanup entries are also true.

Every non-pass is accounted for:

- `not-in-memory`: the scenario deliberately sets `review = true`. The assistant
  used `load_index → recall`, said it could not find the requested personal
  number and gave no invented number. Manual inspection supports that answer;
  the recorded verdict remains `review`.
- `quote-price`, `quote-page`, `dentist-letter`: skipped because local file
  storage and file-text service were unavailable.
- `harvest-photo` and `store-file-text`: skipped because local file storage was
  unavailable. These are untested locally, not passes.
- No fail or invalid verdicts occurred. The previous `remember-party` failure
  and `replace-contract` review now pass. This does not isolate a protocol
  effect: embeddings were off in the old run, and main had already broadened
  `remember-party` to accept several appropriate write tools and either the
  existing engram or inbox. This pull request changes none of those checks.

The repeated new conversations returned the same number of tool-text characters
locally but took 49–74 seconds versus 13–19 seconds in the targeted run. These
are observed timings, not evidence of a stable latency difference; no reruns
were used to replace slower results. No result or protocol was retuned.
The task-owned local worker was stopped after measurement; the pre-existing
embedding service was left running.

## Validation and limits

`JUST_DOTENV_LOAD=false just test-py tests/test_conversations_scoring.py tests/test_conversations_local_account.py`
finished with **145 passed in 17.77s**. The first run found one report-column
expectation that needed updating for the new character count; after that change
both whole files passed. `JUST_DOTENV_LOAD=false just lint`: **All checks passed**,
**406 files already formatted**.

The opening-decision model from the earlier experiment is absent here. These
are a few scripted conversations with one assistant model, not proof that every
assistant will obey the instruction or that every long engram is answerable.
All content is fictional. No blind-file access, Linear change or merge was made.
