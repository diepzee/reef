# Review rounds

## 2026-11-29: G0 and G1

Stage: G0 and G1.

### Command results

Run from the worktree root. All three exited 0.

| Command | Last line |
| --- | --- |
| `just test-py tests/test_eval_world.py` | `229 passed in 16.56s` |
| `just lint` | `321 files already formatted` (ruff check: `All checks passed!`) |
| `world.py validate --stage roster --items` | `schema holds problems=0 need=0` |

`validate` printed no failing line.

### Units

| Unit | Writer | Reviewer | Rounds | Findings left |
| --- | --- | --- | --- | --- |
| T1 | Claude Opus 5.5 (`claude-opus-5.5`) | OpenAI GPT-6.2 Sol (`gpt-6.2-sol`) | 3 | 17 (16 blocking, 1 minor) |
| R1 | Claude Opus 5.5 (`claude-opus-5.5`) | OpenAI GPT-6.2 Sol (`gpt-6.2-sol`) | 3 | 15 (15 blocking) |

Notes:

- T1, round 1: Sol could not read the files. Its one finding was about
  access, and Opus rejected it (`T1-responses.md`).
- T1, round 2: 17 findings (16 blocking). Opus answered all 17 as fixed.
- T1, round 3 (`T1-r3-sol.md`): verdict `revise`, 17 findings (16
  blocking, 1 minor). No response yet.
- R1, round 1: 20 findings (17 blocking). Opus fixed 17 and rejected 3.
- R1, round 2: 20 findings (18 blocking). Opus fixed 19 and rejected 1
  (the plan's sections 1 and 4 need a name sync by the plan owner).
- R1, round 3 (`R1-r3-sol.md`): verdict `revise`, 15 findings, all
  blocking. No response yet. Finding 1 repeats the plan sync.

### Gate status

The commands hold, but neither gate is closed yet. Section 7 lets T1 and
R1 pass only with no `fix` or `bad`. Both units still have blocking
findings from round 3.

## 2026-11-29 — G2 facts

Stage: G2 facts.

### validate result

Command: `uv run --frozen python scripts/eval/world.py validate --stage facts --items`

```
schema holds problems=0 need=0
A1 holds planned engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds planned facts=1261/1261
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds planned kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; long=12.0% short=12.0% need>=10%
A8 holds planned links=529 need>=425 none=20 need>=15
A9 holds planned clustered=172/250 (68.8%) need>=60%
A10 holds planned replaced=15 need>=12 updated=31 need>=20
```

`validate` printed no failing line.

### Units

Writer for every unit: Claude Opus 5.5 (`claude-opus-5.5`). Reviewer for
every unit: OpenAI GPT-6.2 Sol (`gpt-6.2-sol`). "Findings left" counts the
`fix` and `bad` verdicts in the unit's last round file.

| Unit | Rounds | Findings left |
| --- | --- | --- |
| L0 | 3 | 4 `fix` (all blocking: l-04, l-10, l-11, l-12) |
| F-career | 3 | 0 |
| F-choir | 2 | 0 |
| F-everyday-a | 2 | 1 `fix` (minor: everyday-079) |
| F-everyday-b | 2 | 0 |
| F-house-a | 3 | 0 |
| F-house-b | 3 | 0 |
| F-kids | 3 | 2 `fix` (blocking: choir-087; minor: kids-129) |
| F-money | 3 | 0 |
| F-people | 2 | 1 `fix` (minor: tom-lievrouw.md) |
| F-running | 2 | 0 |
| F-travel | 2 | 0 |
| F-work-a | 3 | 0 |
| F-work-b | 3 | 0 |

Notes:

- No unit has a `bad` verdict.
- The four L0 findings need changes in other units: l-04 in F-career
  (career-241 and the contract decision say bare "HR"), l-10 in F-money
  (direct links between the savings log and the IJzerberg card), l-11 and
  l-12 in F-kids (kids-001 names Sarah; kids-065 and kids-068 name Leen,
  and the March visit links her card).
- The F-kids blocking finding is about choir-087 in `facts/F-choir.toml`:
  29 October falls outside the 2–8 November autumn break.

### Gate status

`validate` holds. G2 is not closed: section 7 lets F and L0 pass only
with no `fix` or `bad`, and L0, F-kids, F-everyday-a and F-people still
have `fix` verdicts.


## 2026-11-29 · G3 engrams and files

Writer for every unit: Claude Opus 5.5 (`claude-opus-5.5`). Reviewer for
every unit: OpenAI GPT-6.2 Sol (`gpt-6.2-sol`). Counts use each item's
latest verdict across the unit's records (worst of A3, A5, A11).

### `validate --stage world --items`

```
schema fails problems=2 need=0
  reviews/E-kids-r3.toml: missing field 'item'
  reviews/E-work-a-r3.toml: missing field 'item'
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1488/1488 facts stated=1277/1277
A3 fails good=266/268 fix=1 bad=0 missing=0 stale=1 need fix=0 bad=0
  personal/work/customer-vlaamse-kreken.md: review is out of date
  personal/file/copenhagen-2026-02-itinerary.txt: A3 fix: A3: The revised route gives Belgium as the outbound origin and return destination, but travel-055 and travel-056 only establish the Copenhagen end and the departure times. A11: The booked itinerary still leaves the outbound departure airport and the return arrival airport unidentified.
A4 holds problems=0 need=0 engrams=250 need>0
A5 stale good=267/268 fix=0 bad=0 missing=0 stale=1 need fix=0 bad=0
  personal/work/customer-vlaamse-kreken.md: review is out of date
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 stale good=258/268 fix=9 bad=0 missing=0 stale=1 need good>=95% bad=0
  personal/work/customer-vlaamse-kreken.md: review is out of date
  gezin/huis/offerte-badkamer-2026.md: A11 fix: Stijn's hourly-rate card still links back to the bathroom quote that names him for the same shower repair, so a reverse link still bypasses the l-07 role note.
  personal/career/expense-claims.md: A11 fix: Under A11, the note and career-084 still give €412.60 as the total of the 16 February claim, while the expense log records €386.40 as the original submission and travel-500 places the resubmission on 17 February.
  personal/geld/onkosten-indienen.md: A11 fix: The revised note tells Elke to convert foreign receipts herself, while personal/reizen/how-to-book-work-travel.md now says the portal converts them from the original currency.
  personal/geld/onkosten-werk-2026.md: A11 fix: The log has the initial €386.40 claim on 16 February and the corrected €412.60 claim on 17 February, but money-103 and career-084 still date those amounts to 17 and 16 February respectively.
  personal/reizen/copenhagen-2026-02-expenses.md: A11 fix: A11: The log dates the original claim to 16 February and the corrected claim to 17 February, but money-103 dates the original €386.40 to the 17th and career-084 dates the corrected €412.60 to the 16th.
  personal/reizen/how-to-book-work-travel.md: A11 fix: A11 and plan §3: The guide says the portal converts foreign receipts while onkosten-indienen.md says to convert them by hand, and travel-067 and its anchor give a general €45 cap that the guide limits to domestic trips.
  personal/file/copenhagen-2026-02-itinerary.txt: A11 fix: A3: The revised route gives Belgium as the outbound origin and return destination, but travel-055 and travel-056 only establish the Copenhagen end and the departure times. A11: The booked itinerary still leaves the outbound departure airport and the return arrival airport unidentified.
  personal/file/peilnet-2-2-changelog.txt: A11 fix: Under A11 and plan §3, the issue 402 anchor omits who failed to resend the readings, which work-312 attributes to the sensors even though ADR-004 assigns buffering and replay to the gateway.
  personal/file/wasmachine-factuur-2026-08.txt: A11 fix: A11: The file still presents itself as an issued invoice without identifying the business that issued it.
```

### Units

| Unit | Items | Good | Fix | Bad | Rounds | Left |
| --- | --- | --- | --- | --- | --- | --- |
| E-career | 20 | 19 | 1 | 0 | 3 | 1 `fix`: expense-claims.md (claim dates and totals) |
| E-choir | 22 | 22 | 0 | 0 | 2 | 0 |
| E-everyday-a | 17 | 17 | 0 | 0 | 3 | 0 |
| E-everyday-b | 16 | 16 | 0 | 0 | 3 | 0 |
| E-house-a | 14 | 13 | 1 | 0 | 3 | 1 `fix`: offerte-badkamer-2026.md (reverse link to Stijn's card) |
| E-house-b | 14 | 14 | 0 | 0 | 3 | 0 |
| E-kids | 18 | 18 | 0 | 0 | 3 | 0; round 3 record has no items, fails the schema |
| E-money | 22 | 20 | 2 | 0 | 3 | 2 `fix`: onkosten-werk-2026.md, onkosten-indienen.md |
| E-people | 15 | 15 | 0 | 0 | 3 | 0 |
| E-running-a | 13 | 13 | 0 | 0 | 2 | 0 |
| E-running-b | 13 | 13 | 0 | 0 | 3 | 0 |
| E-travel | 22 | 20 | 2 | 0 | 3 | 2 `fix`: copenhagen-2026-02-expenses.md, how-to-book-work-travel.md |
| E-work-a | 22 | 22 | 0 | 0 | 3 | 0; round 3 record has no items, fails the schema |
| E-work-b | 22 | 21 | 0 | 0 | 3 | 1 stale: customer-vlaamse-kreken.md changed after its review |
| X-a | 10 | 9 | 1 | 0 | 3 | 1 `fix`: peilnet-2-2-changelog.txt (who failed to resend) |
| X-b | 8 | 6 | 2 | 0 | 3 | 2 `fix`: copenhagen-2026-02-itinerary.txt, wasmachine-factuur-2026-08.txt |

Totals: 268 items, 258 good, 9 `fix`, 0 `bad`, 1 stale.

### Gate status

G3 does not hold. The schema line fails: the round 3 records of E-kids
and E-work-a have no `[[item]]`. A3, A5 and A11 fail or read stale:
9 `fix` verdicts in 7 units, and one stale record in E-work-b.
