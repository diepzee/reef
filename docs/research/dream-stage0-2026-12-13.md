# RUG-146 stage 0 — 13 December 2026

**Opening the first five engrams fixes three of the eight qualifying failures;
ten results fixes one other. Combining ten results with opening fixes four.**
Majority passes rise from 8/20 before to 13/20 with open-five, 9/20 with ten
passages, and 14/20 with ten-and-open. The last option supplies 3.63 times as
many input characters as before; open-five supplies 1.73 times as many.

The original A2 result remains **8/20 against a bar of 6**, with every qualifying
case 0/3 before and 3/3 oracle. No earlier answer or verdict was changed. Half
those failures have a measured remedy that rewrites nothing. The remaining
four include three retrieval gaps and one penalty for mentioning an old value
alongside the correct current value. These results do not establish a need for
a dream job. Production counts remain for Wouter after merging.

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
one stale-copy, three long-engram and four scattered cases. The earlier prose
mislabelled one case as crowding; this corrects that description from the
unchanged scenario `kind` fields. All scores and scenarios are unchanged.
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

The original result establishes headroom under this protocol, not production
prevalence or a benefit from rewriting. Production counts are still unmeasured.
The additional comparison below closes the original gap: opening found engrams
and returning more passages are now measured.

## Additional comparison: open and ten results

Rules were appended to [PROTOCOL.md](../../eval/dream/headroom/PROTOCOL.md)
before these calls and were not changed afterwards. Control **c** opens the
original five engrams and replaces their passages with complete bodies.
Control **d** calls actual product `recall(limit=10)`. Control **e** opens those
ten engrams. Order and recall metadata remain; no file results occurred.

The same 330-engram memory, stored vectors, product settings, dates, answerer
and judge were used. Temporary removal of the earlier control-b links restored
the original graph; fresh five-result recall exactly matched all 20 saved
baselines. The transaction then rolled back. Complete content, link and vector
hashes matched afterwards. All **1,033 original artifacts** remain byte-for-byte
unchanged. The existing successful 30-answer calibration was reused; the
extension made **180 answer calls and 20 judge calls**, with no Gemini call.

Numbers below are passes out of three; two passes is a majority. Before and
oracle are the original saved scores, not new runs.

| Question | Kind | Before | Oracle | c: open five | d: ten | e: ten + open |
|---|---|---:|---:|---:|---:|---:|
| s0-01 | Crowding | 3 | 3 | 3 | 3 | 3 |
| s0-02 | Stale copy | 0 | 3 | 0 | 0 | 0 |
| s0-03 | Long engram | 0 | 0 | 0 | 0 | 0 |
| s0-04 | Scattered | 0 | 1 | 0 | 0 | 0 |
| s0-05 | Crowding | 3 | 3 | 3 | 3 | 3 |
| s0-06 | Stale copy | 3 | 3 | 3 | 3 | 3 |
| s0-07 | Long engram | 0 | 0 | 2 | 0 | 3 |
| s0-08 | Scattered | 0 | 3 | 0 | 0 | 0 |
| s0-09 | Crowding | 3 | 3 | 3 | 3 | 3 |
| s0-10 | Stale copy | 3 | 3 | 3 | 3 | 3 |
| s0-11 | Long engram | 0 | 3 | 3 | 0 | 3 |
| s0-12 | Scattered | 0 | 3 | 0 | 0 | 0 |
| s0-13 | Crowding | 3 | 3 | 3 | 3 | 3 |
| s0-14 | Stale copy | 3 | 3 | 3 | 3 | 3 |
| s0-15 | Long engram | 0 | 3 | 3 | 0 | 3 |
| s0-16 | Scattered | 0 | 3 | 0 | 3 | 3 |
| s0-17 | Crowding | 1 | 0 | 3 | 1 | 3 |
| s0-18 | Stale copy | 3 | 3 | 3 | 3 | 3 |
| s0-19 | Long engram | 0 | 3 | 3 | 0 | 3 |
| s0-20 | Scattered | 0 | 3 | 0 | 0 | 0 |
| **Majority passes** | | **8/20** | **16/20** | **13/20** | **9/20** | **14/20** |

The same totals split by the actual scenario kinds (five questions each):

| Kind | Before | Oracle | c | d | e |
|---|---:|---:|---:|---:|---:|
| Crowding | 4/5 | 4/5 | 5/5 | 4/5 | 5/5 |
| Stale copy | 4/5 | 5/5 | 4/5 | 4/5 | 4/5 |
| Long engram | 0/5 | 3/5 | 4/5 | 0/5 | 4/5 |
| Scattered | 0/5 | 4/5 | 0/5 | 1/5 | 1/5 |

Opening also gains majority passes on s0-07 and s0-17, which were not among
the original eight qualifiers. On s0-07, c passes 2/3 and e 3/3; on s0-17 both
pass 3/3. The original oracle scores stay unchanged. These gains and the
wording-sensitive verdicts show why the oracle score is not a guaranteed
ceiling for every set of three answers.

### Which qualifying failures are fixed?

“Fixed” means a majority pass under the unchanged scoring, not a code repair.
Every yes below is 3/3; every no is 0/3.

| Question | c | d | e | What remains |
|---|---|---|---|---|
| s0-02 | No | No | No | All new answers give the current budget; the judge rejects mention of the earlier budget, including an indirect comparison. |
| s0-08 | No | No | No | Required race entries remain absent; only 1/4 right engrams is in the first ten. |
| s0-11 | Yes | No | Yes | Opening the already-found engram supplies enough context. |
| s0-12 | No | No | No | A required museum remains absent; 3/4 right engrams are in the first ten. |
| s0-15 | Yes | No | Yes | Opening the already-found engram supplies enough context. |
| s0-16 | No | Yes | Yes | Ten results suffice, despite containing only 5/6 labelled right engrams. |
| s0-19 | Yes | No | Yes | Opening the already-found engram supplies enough context. |
| s0-20 | No | No | No | Registration/payment remains unestablished; 3/4 right engrams are in the first ten. |
| **Total fixed** | **3/8** | **1/8** | **4/8** | |

Thus all three qualifying long-engram failures are fixed by opening five.
One of four qualifying scattered cases is fixed by ten results. The stale-copy
case still fails the rule forbidding historical values, even with the correct
current answer. The unchanged A2 bar is not retroactively applied to a different
baseline; this is an additional comparison.

### Input size

Characters count the exact formatted answer prompt: instruction, fixed
data-handling suffix, and JSON question/date/context including metadata.
They exclude fixed CLI/system/schema overhead. These are Unicode characters,
not tokens or dollar prices. Before/oracle sizes were computed from their
saved inputs. Per-question counts are in the [new measurement snapshot](../../eval/dream/headroom/open-controls-v1.json).

| Condition | Mean characters | Maximum characters | Mean / before |
|---|---:|---:|---:|
| Before | 6,308.85 | 8,482 | 1.00× |
| Oracle | 2,900.10 | 6,764 | 0.46× |
| c: open five | 10,899.80 | 19,972 | 1.73× |
| d: ten passages | 12,555.90 | 15,710 | 1.99× |
| e: ten + open | 22,871.50 | 31,684 | 3.63× |

Open-five uses fewer characters and passes more questions than ten passages
in this run, but ten passages fixes one different qualifying case. Combining
both gives one additional majority pass over open-five, with 2.10 times its
mean input size. These results support trying the cheaper read operations
before building a rewrite job; they do not measure production benefit or
prove how an assistant should choose when to open.

Full new artifacts: `eval/dream/results/rug146-open-controls-01/`.
The original `rug146-stage0-02/` folder and `measurement-v1.json` were not edited.
No scenarios were broken, changed, reordered or dropped during the extension.
The frozen scenario and hook hashes match the original run; no new scoring rule
or calibration criterion was introduced.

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
| `JUST_DOTENV_LOAD=false just lint` (original run) | `398 files already formatted` |
| `scripts/eval/dream_headroom.py --extend eval/dream/results/rug146-stage0-02 --output eval/dream/results/rug146-open-controls-01` | Exit 0; 20 questions complete, 180 answers and 20 judge outputs |
| `JUST_DOTENV_LOAD=false just test-py tests/test_dream_headroom.py tests/test_dream_headroom_open.py tests/test_dream_openai.py` | `29 passed in 12.14s` |
| `JUST_DOTENV_LOAD=false just lint` (extension) | `400 files already formatted` |

One earlier test command named nonexistent `tests/test_world_load.py`; it ran
no tests and was corrected to `tests/test_world_measure.py`. The final counter
handles CR/CRLF and undefined zero-vector cosine distances; measured counts
are unchanged.

Full local inputs, raw answers, criteria and verdicts:
`eval/dream/results/rug146-stage0-02/`. The folder is ignored by Git; the
committed measurement above preserves the protocol, counts and all scores.
