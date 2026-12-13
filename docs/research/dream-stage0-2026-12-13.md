# RUG-146 stage 0 — 13 December 2026

**A2 passes: 8 of 20 questions fail before and pass with the oracle; the bar
is 6.** Every qualifying case is 0/3 before and 3/3 with the oracle. Four
already have all right engrams among the first five; four miss some. There is
room to improve the information returned to the answerer. This does not establish that
a rewrite job is the best solution. Neither tested control produces an
attributable gain. Production counts remain for Wouter after merging.

No dream job was built or enabled. The time job and draft evidence pull
request remain parked; no production or Linear access was used.

## A1: counts

Measured in dedicated local `reef_dream_a`, using the non-superuser `reef`
role and stored whole-engram `embeddinggemma:300m` vectors. The frozen world
has 250 engrams plus the product's standard persona. The combined memory adds
all 79 scenario engrams: 229 personal and 101 shared, in two spaces.

| Count | World personal | World shared | World total | With scenarios |
|---|---:|---:|---:|---:|
| Engrams | 176 | 75 | 251 | 330 |
| Spaces | 1 | 1 | 2 | 2 |
| Nearest neighbour ≥0.95 | 0 | 0 | 0 | 0 |
| ≥0.90, <0.95 | 2 | 6 | 8 | 8 |
| ≥0.85, <0.90 | 41 | 25 | 66 | 68 |
| ≥0.80, <0.85 | 31 | 13 | 44 | 64 |
| <0.80 | 102 | 31 | 133 | 190 |
| Missing vectors / no comparable neighbour | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Equal normalized-title pairs | 1 | 0 | 1 | 2 |
| Engrams in those title pairs, nearest <0.80 | 2 | 0 | 2 | 4 |
| Whitespace-normalized exact-body pairs | 0 | 0 | 0 | 0 |
| >1,500 characters | 28 | 9 | 37 | 43 |
| >6,000 characters | 0 | 0 | 0 | 1 |
| >20,000 characters | 0 | 0 | 0 | 0 |
| >80 lines | 8 | 4 | 12 | 15 |
| ≥5 level-2 headings | 24 | 12 | 36 | 42 |

Bands count engrams by their nearest other engram **in the same space**;
they are observations, not duplicate thresholds. Similarity cannot distinguish
copies from the same topic with different facts. All other title-match bands
and all exact-body bands are zero. No matching-title neighbour exists for 249
world engrams (326 combined); no exact-body neighbour exists for any.

The count CLI prints numeric leaves only and is read-only. FORCE RLS also
constrains the table owner; the app role cannot obtain whole-database totals.
Only the per-person way is supplied, as allowed by the task. No small-group
operator breakdown or bypass-role access is exposed. Do not add per-person
outputs together: shared spaces would repeat.

## Judge check and protocol

The existing isolated Codex hook (`gpt-6.2-sol`) passed all 30 calibration
answers: **10/10 correct accepted, 10/10 wrong rejected, 10/10 vague rejected**.
The sample is the first ten questions in file order. No condition answer was
requested until this gate passed. The complete run made 300 answer calls and
30 judge calls, including calibration; no Gemini call was made.

All scenarios share one memory on top of the frozen world. Before uses the
product's default first five `recall` results. Local semantic search succeeded;
330 engrams is below the product's 1,000-engram reranker threshold. No lexical
fallback was substituted. Oracle supplies complete labelled right engrams,
including all six for s0-04 and s0-16. Its advantage therefore includes passage
length and context capacity, as well as which engrams are found. It also removes
distractors; this run does not isolate those contributions.

Control a uses the [protocol fixed before reading scenarios](../../eval/dream/headroom/PROTOCOL.md):
Unicode token-set Jaccard ≥0.95, preserve numbers, drop near-copies and refill
from further product results. It changes **0/20** inputs. Control b adds only
labelled duplicate links and old/new links in stale-copy scenarios, following
the owner's final clarification. It changes **12/20** inputs. It assumes
perfect labels: an upper bound for links only. Complete engram rows remain
unchanged. No rule was tuned after seeing a result.

## A2 and A3: every question

Numbers are passes out of three. A condition passes by majority (at least
two). A2 counts only majority-fail-before plus majority-pass-oracle. “Right”
shows how many labelled right engrams were among the original first five;
the [committed measurement](../../eval/dream/headroom/measurement-v1.json)
contains the individual path flags.

| Question | Before | Oracle | Control a | Control b | Right in first five |
|---|---:|---:|---:|---:|---:|
| s0-01 | 3 | 3 | 3 | 3 | 2/2 |
| s0-02 | 0 | 3 | 0 | 0 | 1/1 |
| s0-03 | 0 | 0 | 0 | 0 | 1/1 |
| s0-04 | 0 | 1 | 0 | 0 | 0/6 |
| s0-05 | 3 | 3 | 3 | 3 | 2/2 |
| s0-06 | 3 | 3 | 3 | 3 | 1/1 |
| s0-07 | 0 | 0 | 0 | 0 | 1/1 |
| s0-08 | 0 | 3 | 0 | 0 | 1/4 |
| s0-09 | 3 | 3 | 3 | 3 | 2/2 |
| s0-10 | 3 | 3 | 3 | 3 | 1/1 |
| s0-11 | 0 | 3 | 0 | 0 | 1/1 |
| s0-12 | 0 | 3 | 0 | 0 | 1/4 |
| s0-13 | 3 | 3 | 3 | 3 | 2/2 |
| s0-14 | 3 | 3 | 3 | 3 | 1/1 |
| s0-15 | 0 | 3 | 0 | 0 | 1/1 |
| s0-16 | 0 | 3 | 0 | 0 | 3/6 |
| s0-17 | 1 | 0 | 2 | 1 | 2/2 |
| s0-18 | 3 | 3 | 3 | 3 | 1/1 |
| s0-19 | 0 | 3 | 0 | 0 | 1/1 |
| s0-20 | 0 | 3 | 0 | 0 | 2/4 |
| Majority passes | **8/20** | **16/20** | **9/20** | **8/20** | |

The eight qualifying questions are **02, 08, 11, 12, 15, 16, 19, 20**:
one crowding, one stale-copy, three long-engram and three scattered cases.
All right engrams were already found for **02, 11, 15, 19**; their gain involves
reading more or different text. The other four lacked some right engrams.
Control a's apparent extra majority pass, s0-17, has exactly the same input as
before. It is answer/judge variation, not evidence that deduplication helped.
Control b matches every baseline pass count.

### Separate scattered-status link variant

This adds the scattered old/new status links too; it does not enter A2.
It passes **8/20** questions by majority and changes only two inputs relative
to control b. All other questions have the same input; the one score difference
there is variation on s0-17.

| Question | Control b | With scattered links | Input changed? |
|---|---:|---:|---|
| s0-14 | 3/3 | 3/3 | Yes |
| s0-16 | 0/3 | 0/3 | Yes |
| s0-17 | 1/3 | 0/3 | No |

For the remaining 17 questions both the input and pass count match control b.
The changed inputs show no gain from this variant.

## Broken scenarios and scoring limits

No scenario failed structural validation or loading; none was edited, dropped
or reordered. The owner supplied the s0-16 oracle correction before model calls.
The final file was copied unchanged, SHA-256
`73f37e739d099490612a8d72f1ea8ce4c7e06d933b5cc5938288b55081ad4aa4`.

Four questions fail with the oracle by majority. For **s0-03 and s0-04**, the
answerer gives the recorded facts but explicitly doubts their current validity;
the judge rejects that qualification. **s0-07** omits the required “third” trial
ordinal despite giving its duration. **s0-17** describes the gift as two hotel
nights; the judge requires “weekend”, although the source describes the gift
using both. This last distinction also explains the apparent control-a gain.
These are scoring caveats, not evidence of broken loading. The calibration
covers clear errors and vague answers; it does not settle these borderline
interpretations. All verdicts are retained without retrospective overrides.

The result establishes headroom under this protocol, not production prevalence
or a benefit from rewriting. Production counts are still unmeasured, and no
comparison against opening a found engram or returning more passages was run.

## Reproduction and artifacts

[Commands and prerequisites](../../eval/dream/headroom/README.md) include the
local database, local embedding service and existing Codex sign-in. No
credential or environment files were inspected. The first combined load stopped
before model calls because frozen file keys already belonged to the A1 copy;
`--reuse-world` now verifies and reuses that copy without changing its content.

| Command/check | Last summary |
|---|---|
| `scripts/eval/dream_headroom.py --world-only --output eval/dream/results/rug146-world-01` | Exit 0; 251 engrams, 2 spaces |
| `scripts/eval/dream_headroom.py --reuse-world eval/dream/results/rug146-world-01 --output eval/dream/results/rug146-stage0-02` | Exit 0; complete, headroom 8/20 |
| `scripts/duplicate_counts.py --email PERSON` on the fictional owner | One numeric JSON object; final CLI counts match the saved 330-engram measurement |
| `JUST_DOTENV_LOAD=false just test-py tests/test_duplicate_counts.py tests/test_dream_headroom.py tests/test_dream_openai.py tests/test_world_measure.py` | `33 passed in 13.28s` |
| `JUST_DOTENV_LOAD=false just test-py tests/test_duplicate_counts.py` after line-ending/zero-vector guards | `8 passed in 11.81s` |
| `JUST_DOTENV_LOAD=false just lint` | `398 files already formatted` |

One earlier test command named nonexistent `tests/test_world_load.py`; it ran
no tests and was corrected to `tests/test_world_measure.py`. The final counter
handles CR/CRLF and undefined zero-vector cosine distances; measured counts
are unchanged.

Full local inputs, raw answers, criteria and verdicts:
`eval/dream/results/rug146-stage0-02/`. The folder is ignored by Git; the
committed measurement above preserves the protocol, counts and all scores.
