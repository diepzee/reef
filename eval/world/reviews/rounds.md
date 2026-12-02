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

## 2026-11-29 · G3 closed

Command: `world.py validate --stage world --items`. Snapshot:
`reviews/snapshots/47ebd327ce9f186411a6007c4c00a4847c16b533897ff98189c21fe501676aba.json`.

```
schema fails problems=1 need=0
  reviews/X-b-r4.toml [personal/file/copenhagen-2026-02-itinerary.txt]: names: 'pl-brussels-airport' is no roster id
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 stale good=266/268 fix=0 bad=0 missing=0 stale=2 need fix=0 bad=0
  personal/file/copenhagen-2026-02-itinerary.txt: review is out of date
  personal/file/peilnet-2-2-changelog.txt: review is out of date
A4 holds problems=0 need=0 engrams=250 need>0
A5 stale good=266/268 fix=0 bad=0 missing=0 stale=2 need fix=0 bad=0
  personal/file/copenhagen-2026-02-itinerary.txt: review is out of date
  personal/file/peilnet-2-2-changelog.txt: review is out of date
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 stale good=266/268 fix=0 bad=0 missing=0 stale=2 need good>=95% bad=0
  personal/file/copenhagen-2026-02-itinerary.txt: review is out of date
  personal/file/peilnet-2-2-changelog.txt: review is out of date
```

### What is left

No item has a `fix` or `bad` verdict. Two items have a stale record.
Both were changed after their round 4 review, on the advice of the
G3 close check (`G3-close-sol.md`, verdict "revise"):

- `personal/file/peilnet-2-2-changelog.txt` (X-a). Issue 402 promised
  that no readings are missed. It now says the gateway resends what is
  still in its buffer, as ADR-004 says. The file needs a new review.
- `personal/file/copenhagen-2026-02-itinerary.txt` (X-b). The flights
  named "Brussels Airport", a real brand. They now use a place
  description instead. The file needs a new review.

The schema line fails because the X-b round 4 record still names
`pl-brussels-airport`, a roster id that the same change removed. A new
X-b review of the itinerary will replace that record.

### Gate status

G3 does not hold yet. Schema fails (1 problem). A3, A5 and A11 are
stale (2 items). All other lines hold. Next: review the two changed
files again in X-a and X-b.


## 2026-11-29 · G4 pilot

Writer for every unit: Claude Opus 5.5 (`claude-opus-5.5`). Reviewer for
every unit: OpenAI GPT-6.2 Sol (`gpt-6.2-sol`). Counts use each item's
latest verdict across the unit's records (worst point). No world content
changed in this step.

### `validate --stage questions --items`

Exit code 1.

```
schema fails problems=86 need=0
  reviews/F-work-a-r1.toml [work-065]: names no item of the world
  reviews/L0-r1.toml [l-08]: names no item of the world
  reviews/L0-r1.toml [l-17]: names no item of the world
  reviews/L0-r2.toml [l-08]: names no item of the world
  reviews/L0-r2.toml [l-17]: names no item of the world
  reviews/X-b-r4.toml [personal/file/copenhagen-2026-02-itinerary.txt]: names: 'pl-brussels-airport' is no roster id
  reviews/cross_language-r1.toml [cross_language-02]: names no item of the world
  reviews/cross_language-r1.toml [cross_language-05]: names no item of the world
  reviews/follow_up-a-r1.toml [follow_up-a-01]: names no item of the world
  reviews/follow_up-a-r1.toml [follow_up-a-03]: names no item of the world
  reviews/follow_up-a-r1.toml [follow_up-a-04]: names no item of the world
  reviews/follow_up-b-r1.toml [follow_up-b-01]: names no item of the world
  reviews/follow_up-b-r1.toml [follow_up-b-02]: names no item of the world
  reviews/follow_up-b-r1.toml [follow_up-b-05]: names no item of the world
  reviews/follow_up-b-r2.toml [follow_up-b-07]: names no item of the world
  reviews/follow_up-b-r2.toml [follow_up-b-08]: names no item of the world
  reviews/linked-r1.toml [linked-02]: names no item of the world
  reviews/linked-r1.toml [linked-07]: names no item of the world
  reviews/linked-r1.toml [linked-09]: names no item of the world
  reviews/linked-r1.toml [linked-12]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-01]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-02]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-03]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-04]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-05]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-06]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-07]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-08]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-09]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-10]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-11]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-12]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-13]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-14]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-15]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-16]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-17]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-18]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-19]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-20]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-21]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-22]: names no item of the world
  reviews/paraphrase-a-r1.toml [paraphrase-a-23]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-02]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-03]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-04]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-05]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-07]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-08]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-09]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-10]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-11]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-13]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-14]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-15]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-16]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-17]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-18]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-19]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-20]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-22]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-23]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-24]: names no item of the world
  reviews/paraphrase-a-r2.toml [paraphrase-a-25]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-04]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-05]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-08]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-09]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-15]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-16]: names no item of the world
  reviews/plain-a-r1.toml [plain-a-22]: names no item of the world
  reviews/plain-a-r2.toml [plain-a-22]: names no item of the world
  reviews/plain-b-r1.toml [plain-b-02]: names no item of the world
  reviews/plain-b-r1.toml [plain-b-05]: names no item of the world
  reviews/plain-b-r2.toml [plain-b-02]: names no item of the world
  reviews/plain-b-r2.toml [plain-b-07]: names no item of the world
  reviews/replaced-r1.toml [replaced-01]: names no item of the world
  reviews/replaced-r1.toml [replaced-02]: names no item of the world
  reviews/replaced-r1.toml [replaced-06]: names no item of the world
  reviews/replaced-r2.toml [replaced-06]: names no item of the world
  reviews/two_engrams-r1.toml [two_engrams-01]: names no item of the world
  reviews/two_engrams-r1.toml [two_engrams-04]: names no item of the world
  reviews/two_engrams-r1.toml [two_engrams-06]: names no item of the world
  reviews/updated-r1.toml [updated-02]: names no item of the world
  reviews/updated-r1.toml [updated-04]: names no item of the world
  reviews/updated-r2.toml [updated-08]: names no item of the world
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 stale good=266/268 fix=0 bad=0 missing=0 stale=2 need fix=0 bad=0
  personal/file/copenhagen-2026-02-itinerary.txt: review is out of date
  personal/file/peilnet-2-2-changelog.txt: review is out of date
A4 holds problems=0 need=0 engrams=250 need>0
A5 stale good=266/268 fix=0 bad=0 missing=0 stale=2 need fix=0 bad=0
  personal/file/copenhagen-2026-02-itinerary.txt: review is out of date
  personal/file/peilnet-2-2-changelog.txt: review is out of date
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 stale good=266/268 fix=0 bad=0 missing=0 stale=2 need good>=95% bad=0
  personal/file/copenhagen-2026-02-itinerary.txt: review is out of date
  personal/file/peilnet-2-2-changelog.txt: review is out of date
B1 holds turns=96 problems=0 need=0
B2 holds turns=96 problems=0 need=0
B3 holds cap=3 need<=4 (minima not checked; add --complete)
B4 holds turns=96 with a relative day=0 need=0
B5 fails good per family: plain 18/23; cross_language 6/6; identifier 6/6; updated 5/5; replaced 4/6; follow_up 8/9; change_of_subject 6/6; linked 5/8; file 6/6; two_engrams 5/6 need>=95%
  plain-a-11: B5 fix: B5 True. The review gives 12 June 2025, the 3% raise and the main pilot objective. It explicitly says the other objectives still had to be written up.
  plain-a-20: B5 fix: B5 True. Removing the obsolete standing-order fact fixes the grounding error. The recorded €21,380 balance is still from 31 August 2026, and the question asks how much is in the account at the time of asking.
  plain-a-21: B5 fix: B5 True. The facts identify the pension savings and childcare boxes and the online deadline for income year 2025. The question leaves the entries, income year and filing method unspecified. Removing the service-voucher fact does not resolve that scope mismatch.
  plain-a-24: B5 fix: B5 True and plan §§3 and 5. Removing choir-014 brings the grounding within the slot pool. The draft still asks what the meeting said about the finances and members, and the removed €110 membership fee was a financial decision voted on at that meeting.
  plain-b-08: B5 fix: B5 True and plan §3. The facts give the race date and finish time. The question asks how the race went, and the race note also says Elke ran evenly and finished without cramps. Neither part of that account of her performance is grounded. The Leuven and Heverlee notes give results for other races.
  replaced-03: B5 bad: B5 True. The file dak-offerte-2026-05-details.html gives the same €16,900 for the latest quote, LD 26/287. The separate roof work plan independently gives the €4,225 deposit and €12,675 remainder, which sum to €16,900.
  replaced-04: B5 bad: B5 True. The stored file zonnedauw-contractvoorwaarden.txt independently gives the active contract rate of €0.101 per kWh for gas.
  follow_up-b-11: B5 fix: B5 No assumption, turn 1. The dishwasher log records streaks in February and the change to rinse-aid setting 4. The turn asserts that streaks have since returned. Turn 2 depends on the dishwasher context and the log gives six weeks. Plan §§3 and 7: the warranty and vacuum notes give no competing rinse-aid setting. For turn 2 the water softener is a different appliance with the same six-week answer, and the vacuum note is about filter cleaning.
  linked-04: B5 fix: B5 Fits (plan §4). With the contract decision engram removed, the Contract link on Nathalie's card still ties her and her extension to Elke's new contract by its path. Have E-people remove that link and rerun the removal test.
  linked-06: B5 fix: B5 Fits (plan §4). With the roof plan engram removed, Koen's card still links to its path under 'Wat er gepland is'. The signed May quote links to the same path, tying Koen's card to the family's roof work. Have E-people remove the link from the card and rerun the removal test.
  linked-14: B5 fix: B5 Fits (plan §4). With the training plan engram removed, the 'The plan for October' link on Jens's card still points by name to Elke's half-marathon training plan. That link and the running-club context identify the coach's card. Have E-people remove the link from the card and rerun the removal test.
  two_engrams-02: B5 fix: B5 Stable. Both premiums are needed for the €8.60 increase. “Vorig jaar” picks the comparison year relative to when the question is asked. Nothing in the question anchors it to the 2025 and 2026 premiums.
```

### Review: sitting S16, after round 3

"Items" are the entries in the question set now. "Dropped" are entries
that a record reviewed but that are no longer in the set (taken out,
moved or renumbered). Their old records cause most of the "names no
item of the world" lines above.

| Unit | Rounds | Items | Good | Fix | Bad | Dropped | Left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| plain-a | 3 | 17 | 13 | 4 | 0 | 7 | `fix`: plain-a-11, -20, -21, -24 (B5 True) |
| paraphrase-a | 2 | 0 | 0 | 0 | 0 | 25 | every draft fits plain; all held out as comments |
| plain-b | 3 | 6 | 5 | 1 | 0 | 3 | `fix`: plain-b-08 (B5 True) |
| paraphrase-b | 0 | 0 | 0 | 0 | 0 | 0 | no question, no record |
| cross_language | 2 | 6 | 6 | 0 | 0 | 2 | 0 |
| identifier | 1 | 6 | 6 | 0 | 0 | 0 | 0 |
| updated | 2 | 5 | 5 | 0 | 0 | 3 | 0 |
| replaced | 3 | 6 | 4 | 0 | 2 | 3 | `bad`: replaced-03, replaced-04 (a file gives the same answer) |
| follow_up-a | 1 | 3 | 3 | 0 | 0 | 3 | 0 |
| follow_up-b | 3 | 6 | 5 | 1 | 0 | 5 | `fix`: follow_up-b-11 (No assumption) |
| change_of_subject | 1 | 6 | 6 | 0 | 0 | 0 | 0 |
| file | 2 | 6 | 6 | 0 | 0 | 1 | 0 |
| two_engrams | 3 | 6 | 5 | 1 | 0 | 3 | `fix`: two_engrams-02 (Stable) |

Totals: 73 items, 64 good, 7 `fix`, 2 `bad`, 55 dropped. Linked (8
items: 5 good, 3 `fix`) belongs to S13 and is not in these totals.

### Pilot: `world_load.py pilot`

Run on 2026-11-29 on the local test database (`reef_test`), with the
test-suite lock held. It loaded 250 engrams and 18 files and searched
88 turns: every question of the twelve S16 units above. Linked was not
searched. Output: `build/pilot.json`.

Settings read back: `search_engrams(principal, text, limit=5,
semantic=False, rerank=False, files=True)`, `REEF_FILE_TEXT` on,
`REEF_SEARCH_FILES_IN_FIVE` 3, `REEF_FILE_TEXT_PAGE_CHARS` 20,000,
embedding URL empty, `REEF_SEARCH_MAX_RESULTS` 50, effective limit 5.

"Found" means an expected engram or file is in the first five results.

| Family | Turns | Found | Rate |
| --- | --- | --- | --- |
| plain | 23 | 20 | 87.0% |
| paraphrase | 0 | 0 | none measured |
| cross_language | 6 | 1 | 16.7% |
| identifier | 6 | 4 | 66.7% |
| updated | 5 | 5 | 100% |
| replaced | 6 | 4 | 66.7% |
| follow_up | 18 | 13 | 72.2% |
| change_of_subject | 12 | 9 | 75.0% |
| linked | 0 | 0 | not in the pilot |
| file | 6 | 2 | 33.3% |
| two_engrams | 6 | 6 | 100% |
| **All** | **88** | **64** | **72.7%** |

Plain turns not found: plain-a-02, plain-b-03, plain-b-06. Paraphrase
turns found: none, because there are no paraphrase turns.

Against B6:

- Plain, at least 70%: 87.0%. Holds.
- Paraphrase, at most 40%: not measured. The set holds no paraphrase
  question, so this bound cannot be checked.
- All turns, between 35% and 80%: 72.7%. Holds.

### Gate status

The pilot does not pass. Plain and all turns are inside B6's bounds,
but paraphrase has no question to measure. Two pilot questions have a
`bad` verdict (replaced-03, replaced-04), and seven have a `fix`
verdict. Validate also fails on the schema line (86 problems) and on
B5; A3, A5 and A11 are stale for two files.

## 2026-11-29 · G4 count 1

Ruling 13 applied. I ran `validate --stage questions --items` and read the
latest review record of all 234 questions and conversations, point by
point. Each record is up to date, has the current snapshot, and is good
on all five points. The three `linked` questions of ruling 10 (linked-04,
-06, -14) carry a "fix" on Fits; ruling 14 sets that point aside in
`overrides.toml`, so they count as good.

Dropped: none. No question file changed.

Count after ruling 13. Conversation families count conversations.

| Family | Good in the set | At least | Short |
| --- | --- | --- | --- |
| plain | 59 | 40 | 0 |
| paraphrase | 19 | 20 | 1 |
| cross_language | 26 | 20 | 0 |
| identifier | 19 | 15 | 0 |
| updated | 19 | 20 | 1 |
| replaced | 11 | 12 | 1 |
| follow_up | 26 | 25 | 0 |
| change_of_subject | 15 | 12 | 0 |
| linked | 8 | 8 | 0 |
| file | 20 | 15 | 0 |
| two_engrams | 12 | 12 | 0 |

Three families are one short: `paraphrase`, `updated` and `replaced`.

Validate, `--stage questions`:

```
B1 holds turns=275 problems=0 need=0
B2 holds turns=275 problems=0 need=0
B3 holds cap=3 need<=4 (minima not checked; add --complete)
B4 holds turns=275 with a relative day=0 need=0
B5 holds good per family: plain 59/59; paraphrase 19/19; cross_language 26/26; identifier 19/19; updated 19/19; replaced 11/11; follow_up 26/26; change_of_subject 15/15; linked 8/8; file 20/20; two_engrams 12/12 need>=95% points set aside by a ruling=3
```

With `--complete`, B3 checks the smallest sizes:

```
B3 fails cap=3 need<=4 expected=183/250 (73.2%) need>=50% clustered turns=190/275 (69.1%) need>=40% families short=3
```

Other lines in the same run: the schema line fails (6 problems: five
review entries name items that no longer exist, `work-065`, `l-08` and
`l-17`; one X-b record names `pl-brussels-airport`, which is no roster
id). A3, A5 and A11 are stale for two files
(`copenhagen-2026-02-itinerary.txt`, `peilnet-2-2-changelog.txt`).

## 2026-11-29 · G4 count 2

Ruling 13 applied again. I ran `validate --stage questions --items`. B5
lists no failing item: all 243 questions and conversations have a latest
record that is up to date, has the current snapshot, and is good on all
five points. The three `linked` questions of ruling 10 (linked-04, -06,
-14) count as good on Fits through `overrides.toml` (ruling 14).

Dropped: none. No question file changed.

Count after ruling 13. Conversation families count conversations.

| Family | Good in the set | At least | Short |
| --- | --- | --- | --- |
| plain | 59 | 40 | 0 |
| paraphrase | 22 | 20 | 0 |
| cross_language | 26 | 20 | 0 |
| identifier | 19 | 15 | 0 |
| updated | 22 | 20 | 0 |
| replaced | 14 | 12 | 0 |
| follow_up | 26 | 25 | 0 |
| change_of_subject | 15 | 12 | 0 |
| linked | 8 | 8 | 0 |
| file | 20 | 15 | 0 |
| two_engrams | 12 | 12 | 0 |

No family is short. `linked` and `two_engrams` are exactly at their
smallest size.

Validate, `--stage questions`:

```
B1 holds turns=284 problems=0 need=0
B2 holds turns=284 problems=0 need=0
B3 holds cap=3 need<=4 (minima not checked; add --complete)
B4 holds turns=284 with a relative day=0 need=0
B5 holds good per family: plain 59/59; paraphrase 22/22; cross_language 26/26; identifier 19/19; updated 22/22; replaced 14/14; follow_up 26/26; change_of_subject 15/15; linked 8/8; file 20/20; two_engrams 12/12 need>=95% points set aside by a ruling=3
```

With `--complete`, B3 checks the smallest sizes:

```
B3 holds cap=3 need<=4 expected=188/250 (75.2%) need>=50% clustered turns=198/284 (69.7%) need>=40% families short=0
```

Other lines in the same run are as in count 1: the schema line fails (6
problems: five review entries name `work-065`, `l-08` and `l-17`, which
no longer exist; one X-b record names `pl-brussels-airport`, which is no
roster id; 62 records of dropped questions are accepted under ruling 12).
A3, A5 and A11 are stale for two files
(`copenhagen-2026-02-itinerary.txt`, `peilnet-2-2-changelog.txt`).

## 2026-11-29 · G5, attempt 1

No world content changed in this step. I wrote the B6 record, ran
`validate --items`, `stats`, `export`, the tests and lint.

### B6 record: `build/b6.json`

Written by `test_b6_on_the_real_world` through `just test-py`, which holds
the test-suite lock and runs on Reef's test database (`reef_test`). The
world was loaded with `world_load.load_export` as the test's `graph`
fixture person, with `personal` and shared `gezin`. Every turn was
searched by itself.

Settings read back: `search_engrams(principal, text, limit=5,
semantic=False, rerank=False, files=True)`, `REEF_FILE_TEXT` on,
`REEF_SEARCH_FILES_IN_FIVE` 3, `REEF_FILE_TEXT_PAGE_CHARS` 20,000,
embedding URL empty, `REEF_SEARCH_MAX_RESULTS` 50, effective limit 5.
Input digest of `eval/world/`: `6d30fef77aaf…`.

"Found" means an expected engram or file is in the first five results.

| Family | Turns | Found | Rate |
| --- | --- | --- | --- |
| plain | 59 | 54 | 91.5% |
| paraphrase | 22 | 15 | 68.2% |
| cross_language | 26 | 2 | 7.7% |
| identifier | 19 | 17 | 89.5% |
| updated | 22 | 21 | 95.5% |
| replaced | 14 | 13 | 92.9% |
| follow_up | 52 | 36 | 69.2% |
| change_of_subject | 30 | 25 | 83.3% |
| linked | 8 | 6 | 75.0% |
| file | 20 | 12 | 60.0% |
| two_engrams | 12 | 12 | 100% |
| **All** | **284** | **213** | **75.0%** |

Against B6: `plain` at least 70% (42 of 59): 54. Holds. All turns
between 35% and 80% (100 to 227 of 284): 213. Holds. Ruling 9 sets no
bound on `paraphrase`.

Not found, for the record:

- plain: paraphrase-a-03, paraphrase-b-15, plain-b-03, plain-b-06,
  plain-b-15.
- paraphrase: paraphrase-a-05, -11, -14, -20, -24, paraphrase-b-22,
  plain-a-02.
- cross_language: 24 of 26; only cross_language-08 and -14 are found.
  A search by words alone rarely crosses languages.
- file: file-01, -02, -03, -06, -07, -10, -18, -21.
- identifier: identifier-03, -04. linked: linked-14, -18. replaced:
  replaced-17. updated: updated-11.
- change_of_subject: -02-1, -04-1, -05-2, -07-1, -08-1.
- follow_up: a-05-2, a-06-1, a-06-2, b-09-2, b-11-1, b-11-2, b-17-2,
  b-20-2, b-21-2, b-22-2, b-25-2, b-26-1, b-26-2, b-29-2, b-33-1,
  b-33-2.

### `validate --items`

Exit code 1. The 243 lines "review is out of date" under B5 are shortened
here to one line.

```
schema fails problems=8 need=0 review items of dropped questions=62
  reviews/F-work-a-r1.toml [work-065]: names no item of the world
  reviews/L0-r1.toml [l-08]: names no item of the world
  reviews/L0-r1.toml [l-17]: names no item of the world
  reviews/L0-r2.toml [l-08]: names no item of the world
  reviews/L0-r2.toml [l-17]: names no item of the world
  reviews/X-a-r9.toml [personal/file/peilnet-2-2-changelog.txt]: 'reason' must be a string that is not empty
  reviews/X-b-r10.toml [personal/file/copenhagen-2026-02-itinerary.txt]: 'reason' must be a string that is not empty
  reviews/X-b-r4.toml [personal/file/copenhagen-2026-02-itinerary.txt]: names: 'pl-brussels-airport' is no roster id
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A4 holds problems=0 need=0 engrams=250 need>0
A5 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need good>=95% bad=0
B1 holds turns=284 problems=0 need=0
B2 holds turns=284 problems=0 need=0
B3 holds cap=3 need<=4 expected=188/250 (75.2%) need>=50% clustered turns=198/284 (69.7%) need>=40% families short=0
B4 holds turns=284 with a relative day=0 need=0
B5 stale good per family: plain 0/59; paraphrase 0/22; cross_language 0/26; identifier 0/19; updated 0/22; replaced 0/14; follow_up 0/26; change_of_subject 0/15; linked 0/8; file 0/20; two_engrams 0/12 need>=95% points set aside by a ruling=0
  (243 lines: every question and conversation, "review is out of date")
B6 holds plain=54/59 need>=42 all=213/284 need 100-227
```

### Family sizes (`stats`)

`stats` exits 0. Conversation families count conversations; turns in
brackets.

| Family | In the set | At least |
| --- | --- | --- |
| plain | 59 | 40 |
| paraphrase | 22 | 20 |
| cross_language | 26 | 20 |
| identifier | 19 | 15 |
| updated | 22 | 20 |
| replaced | 14 | 12 |
| follow_up | 26 (52 turns) | 25 |
| change_of_subject | 15 (30 turns) | 12 |
| linked | 8 | 8 |
| file | 20 | 15 |
| two_engrams | 12 | 12 |

243 entries, 284 turns. World: 250 engrams (personal 175, gezin 75), 18
files, 1,279 facts.

`export` exits 0 and wrote `build/export.json` and `build/questions.json`.

### Tests and lint

- `just test-py tests/test_eval_world.py`: 258 passed.
- With `EVAL_WORLD_GATE=G5`, as gate G5 requires: 257 passed, 1 failed.
  `test_the_real_world_validates` fails because the schema line and B5
  do not hold.
- `just lint`: passes (ruff check and format).

### What does not hold, and why

1. **schema: 8 problems.** Six were known at G4: five review entries name
   `work-065`, `l-08` and `l-17`, which no longer exist, and one X-b
   record names `pl-brussels-airport`, which is no roster id. Two are new:
   the latest records `X-a-r9.toml` (peilnet-2-2-changelog.txt) and
   `X-b-r10.toml` (copenhagen-2026-02-itinerary.txt) have an empty
   `reason`.
2. **B5: stale for all 243 questions and conversations.** Every question
   record carries snapshot `47ebd327…`. The current snapshot is
   `9fd8bb4e…`. `stats --diff` between them gives one change:
   `personal/file/copenhagen-2026-02-itinerary.txt`. Four questions that
   expect that file or name it as `near` also changed revision: file-18,
   file-21, plain-b-16, updated-13. The final sweep of section 7 has not
   run: Sol has not judged the questions against the final snapshot.
3. **Gate test.** `test_the_real_world_validates` fails at G5 for the two
   reasons above.

B6 holds, and so does every other line. Gate G5 does not pass.

## 2026-11-29 · G5, attempt 2

No world content changed in this step. I wrote the B6 record, ran
`validate --items`, `stats`, `export`, the tests and lint.

### B6 record: `build/b6.json`

Written by `test_b6_on_the_real_world` through `just test-py` (with
`EVAL_WORLD_GATE=G5`), which holds the test-suite lock and runs on Reef's
test database (`reef_test`). The world was loaded with
`world_load.load_export` as the test's `graph` fixture person, with
`personal` and shared `gezin`, and every turn was searched by itself with
`world_load.search_turns`. The test passed: B6 holds. The full test run
below wrote the same record again.

Settings read back: `search_engrams(principal, text, limit=5,
semantic=False, rerank=False, files=True)`, `REEF_FILE_TEXT` on,
`REEF_SEARCH_FILES_IN_FIVE` 3, `REEF_FILE_TEXT_PAGE_CHARS` 20,000,
embedding URL empty, `REEF_SEARCH_MAX_RESULTS` 50, effective limit 5.
Input digest of `eval/world/`: `6d30fef77aaf…`, the same as in attempt 1.

"Found" means an expected engram or file is in the first five results.

| Family | Turns | Found | Rate |
| --- | --- | --- | --- |
| plain | 59 | 54 | 91.5% |
| paraphrase | 22 | 15 | 68.2% |
| cross_language | 26 | 2 | 7.7% |
| identifier | 19 | 17 | 89.5% |
| updated | 22 | 21 | 95.5% |
| replaced | 14 | 13 | 92.9% |
| follow_up | 52 | 36 | 69.2% |
| change_of_subject | 30 | 25 | 83.3% |
| linked | 8 | 6 | 75.0% |
| file | 20 | 12 | 60.0% |
| two_engrams | 12 | 12 | 100% |
| **All** | **284** | **213** | **75.0%** |

Against B6: `plain` at least 70% (42 of 59): 54. Holds. All turns
between 35% and 80% (100 to 227 of 284): 213. Holds. Ruling 9 sets no
bound on `paraphrase`.

The turns not found are the same 71 as in attempt 1.

### `validate --items`

Exit code 1. The 243 lines "review is out of date" under B5 are shortened
here to one line.

```
schema fails problems=6 need=0 review items of dropped questions=62
  reviews/F-work-a-r1.toml [work-065]: names no item of the world
  reviews/L0-r1.toml [l-08]: names no item of the world
  reviews/L0-r1.toml [l-17]: names no item of the world
  reviews/L0-r2.toml [l-08]: names no item of the world
  reviews/L0-r2.toml [l-17]: names no item of the world
  reviews/X-b-r4.toml [personal/file/copenhagen-2026-02-itinerary.txt]: names: 'pl-brussels-airport' is no roster id
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A4 holds problems=0 need=0 engrams=250 need>0
A5 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need good>=95% bad=0
B1 holds turns=284 problems=0 need=0
B2 holds turns=284 problems=0 need=0
B3 holds cap=3 need<=4 expected=188/250 (75.2%) need>=50% clustered turns=198/284 (69.7%) need>=40% families short=0
B4 holds turns=284 with a relative day=0 need=0
B5 stale good per family: plain 0/59; paraphrase 0/22; cross_language 0/26; identifier 0/19; updated 0/22; replaced 0/14; follow_up 0/26; change_of_subject 0/15; linked 0/8; file 0/20; two_engrams 0/12 need>=95% points set aside by a ruling=0
  (243 lines: every question and conversation, "review is out of date")
B6 holds plain=54/59 need>=42 all=213/284 need 100-227
```

### Family sizes (`stats`)

`stats` exits 0. Conversation families count conversations; turns in
brackets.

| Family | In the set | At least |
| --- | --- | --- |
| plain | 59 | 40 |
| paraphrase | 22 | 20 |
| cross_language | 26 | 20 |
| identifier | 19 | 15 |
| updated | 22 | 20 |
| replaced | 14 | 12 |
| follow_up | 26 (52 turns) | 25 |
| change_of_subject | 15 (30 turns) | 12 |
| linked | 8 | 8 |
| file | 20 | 15 |
| two_engrams | 12 | 12 |

243 entries, 284 turns. World: 250 engrams (personal 175, gezin 75), 18
files, 1,279 facts.

`export` exits 0 and wrote `build/export.json` and `build/questions.json`.

### Tests and lint

- `just test-py tests/test_eval_world.py`: 258 passed.
- With `EVAL_WORLD_GATE=G5`: 257 passed, 1 failed.
  `test_the_real_world_validates` fails because the schema line and B5
  do not hold. `test_b6_on_the_real_world` passes.
- `just lint`: passes (ruff check and format).

### What does not hold, and why

1. **schema: 6 problems.** The two empty `reason` fields of attempt 1
   are gone. The six problems known since G4 remain: five review entries
   name `work-065`, `l-08` and `l-17`, which no longer exist (F-work-a-r1,
   L0-r1, L0-r2), and `X-b-r4.toml` names `pl-brussels-airport`, which is
   no roster id. Ruling 12 covers only records of dropped questions, not
   these.
2. **B5: stale for all 243 questions and conversations.** Every question
   record still carries an older snapshot (`47ebd327…`); the current one
   is `9fd8bb4e…`. Sol's final sweep notes (`final-sweep-r9-sol.md`,
   `final-sweep-r10-sol.md`, verdict "accept") are not question records
   with the final snapshot, so the tool cannot count them.
3. **Gate test.** `test_the_real_world_validates` fails at G5 for the two
   reasons above.

B6 holds, and so does every other line. Gate G5 does not pass.

## 2026-11-29 · G5, attempt 3

No world content changed in this step. `stats --snapshot` still gives
the final snapshot `9fd8bb4e…`. I wrote the B6 record, ran
`validate --items`, `stats`, `export`, the tests and lint, and checked
ACCEPTANCE.md line by line.

### B6 record: `build/b6.json`

Written by `test_b6_on_the_real_world` through
`EVAL_WORLD_GATE=G5 just test-py tests/test_eval_world.py`, which holds
the test-suite lock and runs on Reef's test database (`reef_test`). The
world was loaded with `world_load.load_export` as the test's `graph`
fixture person, with `personal` and shared `gezin`. Every turn was
searched by itself with `world_load.search_turns`.

Settings read back: `search_engrams(principal, text, limit=5,
semantic=False, rerank=False, files=True)`, `REEF_FILE_TEXT` on,
`REEF_SEARCH_FILES_IN_FIVE` 3, `REEF_FILE_TEXT_PAGE_CHARS` 20,000,
embedding URL empty, `REEF_SEARCH_MAX_RESULTS` 50, effective limit 5.
Input digest of `eval/world/`: `fd165de9e0ef…`. It differs from attempts
1 and 2 (`6d30fef77aaf…`) because `README.md` and `plan/PLAN.md` gained
the ruling 16 text and `examples/reviews/history.toml` was added. No
engram, file, fact, manifest, slot or question changed.

"Found" means an expected engram or file is in the first five results.

| Family | Turns | Found | Rate |
| --- | --- | --- | --- |
| plain | 59 | 54 | 91.5% |
| paraphrase | 22 | 15 | 68.2% |
| cross_language | 26 | 2 | 7.7% |
| identifier | 19 | 17 | 89.5% |
| updated | 22 | 21 | 95.5% |
| replaced | 14 | 13 | 92.9% |
| follow_up | 52 | 36 | 69.2% |
| change_of_subject | 30 | 25 | 83.3% |
| linked | 8 | 6 | 75.0% |
| file | 20 | 12 | 60.0% |
| two_engrams | 12 | 12 | 100% |
| **All** | **284** | **213** | **75.0%** |

Against B6: `plain` at least 70% (42 of 59): 54. Holds. All turns
between 35% and 80% (100 to 227 of 284): 213. Holds. Ruling 9 sets no
bound on `paraphrase`. The results are the same as in attempts 1 and 2.

### `validate --items`

Exit code 0. Every line holds, and no failing item is listed.

```
schema holds problems=0 need=0 review items of dropped questions=62 review entries of dropped or renamed ids=6
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A4 holds problems=0 need=0 engrams=250 need>0
A5 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need good>=95% bad=0
B1 holds turns=284 problems=0 need=0
B2 holds turns=284 problems=0 need=0
B3 holds cap=3 need<=4 expected=188/250 (75.2%) need>=50% clustered turns=198/284 (69.7%) need>=40% families short=0
B4 holds turns=284 with a relative day=0 need=0
B5 holds good per family: plain 59/59; paraphrase 22/22; cross_language 26/26; identifier 19/19; updated 22/22; replaced 14/14; follow_up 26/26; change_of_subject 15/15; linked 8/8; file 20/20; two_engrams 12/12 need>=95% points set aside by a ruling=3
B6 holds plain=54/59 need>=42 all=213/284 need 100-227
```

What the rulings let through, as the tool counts it:

- Ruling 12: 62 review items of dropped questions.
- Ruling 14: 3 points set aside (Fits of linked-04, -06 and -14, ruling
  10, in `overrides.toml`).
- Ruling 16: 6 review entries of dropped or renamed ids (`work-065`,
  `l-08`, `l-17`, `pl-brussels-airport`, listed in `history.toml`).

### Final sweep of the questions: round 12

Sol's records `*-r12.toml` all carry the final snapshot `9fd8bb4e…`,
writer `claude-opus-5.5`, reviewer `gpt-6.2-sol`. Sol's note
`final-sweep-questions-r12-sol.md`: verdict "accept", 0 findings, nothing
sent back. Of 243 entries, 7 were judged anew and 236 carried over.

| Unit | Items | Good | Fix | Bad | Judged anew | Sent back | Dropped |
| --- | --- | --- | --- | --- | --- | --- | --- |
| change_of_subject | 15 | 15 | 0 | 0 | 0 | 0 | 0 |
| cross_language | 26 | 26 | 0 | 0 | 0 | 0 | 0 |
| file | 20 | 20 | 0 | 0 | 2 | 0 | 0 |
| follow_up-a | 3 | 3 | 0 | 0 | 0 | 0 | 0 |
| follow_up-b | 23 | 23 | 0 | 0 | 0 | 0 | 0 |
| identifier | 19 | 19 | 0 | 0 | 0 | 0 | 0 |
| linked | 8 | 5 | 3 | 0 | 3 | 0 | 0 |
| paraphrase-a | 20 | 20 | 0 | 0 | 0 | 0 | 0 |
| paraphrase-b | 27 | 27 | 0 | 0 | 0 | 0 | 0 |
| plain-a | 17 | 17 | 0 | 0 | 0 | 0 | 0 |
| plain-b | 17 | 17 | 0 | 0 | 1 | 0 | 0 |
| replaced | 14 | 14 | 0 | 0 | 0 | 0 | 0 |
| two_engrams | 12 | 12 | 0 | 0 | 0 | 0 | 0 |
| updated | 22 | 22 | 0 | 0 | 1 | 0 | 0 |

The three `fix` verdicts in `linked` are the Fits points of ruling 10;
ruling 14 counts them as good. Sol's review of the ruling 16 tool change
(`tool-ruling-16-r1-sol.md`): verdict "accept", 2 minor findings.

### Family sizes (`stats`)

`stats` exits 0. Conversation families count conversations; turns in
brackets.

| Family | In the set | At least |
| --- | --- | --- |
| plain | 59 | 40 |
| paraphrase | 22 | 20 |
| cross_language | 26 | 20 |
| identifier | 19 | 15 |
| updated | 22 | 20 |
| replaced | 14 | 12 |
| follow_up | 26 (52 turns) | 25 |
| change_of_subject | 15 (30 turns) | 12 |
| linked | 8 | 8 |
| file | 20 | 15 |
| two_engrams | 12 | 12 |

243 entries, 284 turns. World: 250 engrams (personal 175, gezin 75), 18
files (html 6, md 2, txt 10), 1,279 facts.

`export` exits 0 and wrote `build/export.json` (format
`reef-eval-world`, schema 2; personal 175 engrams and 10 files, gezin 75
engrams and 8 files) and `build/questions.json` (284 turns with `id`,
`text`, `expected`, `kind`).

### Tests and lint

- `EVAL_WORLD_GATE=G5 just test-py tests/test_eval_world.py`: 265
  passed. `test_the_real_world_validates` and `test_b6_on_the_real_world`
  both ran and passed.
- `just test-py tests/test_eval_world.py`: 265 passed.
- `just lint`: passes (ruff check: all checks passed; ruff format: 321
  files already formatted).

### ACCEPTANCE.md, line by line

| Line | Holds | Evidence |
| --- | --- | --- |
| A1 | yes | validate: 250 engrams, gezin 75, 18 files |
| A2 | yes | validate: anchors 1490/1490, facts stated 1279/1279 |
| A3 | yes | validate: 268/268 good, current records |
| A4 | yes | validate: 0 problems |
| A5 | yes | validate: 268/268 good |
| A6 | yes | validate: 17 months, last 2026-11-30 |
| A7 | yes | validate: 7 kinds; nl 58.4%, en 41.6%; median 191; 12.0% over 600, 12.0% under 80 |
| A8 | yes | validate: average 2.11, 21 without links, 0 broken |
| A9 | yes | validate: 172/250 (68.8%) |
| A10 | yes | validate: 15 replaced, 31 updated |
| A11 | yes | validate: 268/268 good, 0 bad |
| B1 | yes | validate: 284 turns, 0 problems |
| B2 | yes | validate: 0 problems |
| B3 | yes | validate: cap 3; 188/250 (75.2%) expected; 198/284 (69.7%) clustered; no family short |
| B4 | yes | validate: 0 |
| B5 | yes | validate: every family 100% good with the final snapshot; 3 points set aside by ruling 14 |
| B6 | yes | validate and gate test: plain 54/59, all 213/284 |
| C1 | yes | validate prints one line per (M) line; `stats` prints counts; `export` writes both files; `seed.py` reads the format marker through `world_load`, `measure_recall.py` reads the question list |
| C2 | yes | `test_the_real_world_validates` and `test_b6_on_the_real_world` exist and pass |
| C3 | yes | 265 passed with and without the gate; lint passes |
| C4 | yes | README has "How to add to the world" and "How to run the checks" |
| D1 | yes | 153 review records, every one writer `claude-opus-5.5`, reviewer `gpt-6.2-sol`; every unit (plan, tool, roster, pairs, facts, engrams, files, slots, questions) has records; `history.toml` and `overrides.toml` are the owner's lists, not reviews |
| D2 | no | see below |
| D3 | yes | dropped drafts stay in `drafts/` with the reason in their header or records (361 drafts, 243 entries kept); items that went past four rounds are reported: two files (rounds 9 and 10, ruling 7 and G3 closed) and linked-04, -06, -14 (rulings 10 and 14) |

### What does not hold, and why

1. **D2: rounds.md misses some rounds.** It records the plan and tool
   rounds, G0 to G3, the pilot (question rounds 1 to 3), the two counts
   of ruling 13 and now round 12. It has no entry for question rounds 4,
   5 and 7 (sittings S17 to S23: for example `paraphrase-b-r4/r5/r7`,
   `replaced-r7`, `updated-r7`), for X-a round 9 and X-b rounds 9 and 10,
   or for the tool reviews of rulings 9 to 16 (`tool-rulings-r1/r2`,
   `tool-ruling-16-r1`). For those rounds, the per-unit counts of what
   was sent back are only in the review records, not in this file. The
   tool does not check D2, so validate still holds.

Every line of `validate` holds, B6 included, the tests pass with and
without the gate, and lint passes. Gate G5 passes on the tool's lines.
D2 is a gap in the records, not in the world.

## 2026-11-29 · rounds completed (ruling 19)

This section adds every review round that rounds.md did not record yet.
No world content changed. Every number comes from a file in `reviews/`.

Already in rounds.md, so not repeated here: T1 and R1, rounds 1 to 3
(G0 and G1); the final sweep of the questions (round 12). The G3 close
check is in the table: the section "G3 closed" names only the two files
it sent back, not the whole round.

How to read the table:

- **Record round** is the `round` field of the `*-r<n>.toml` records the
  review wrote. "None" means the review wrote no record.
- **Judged** is the number of items in each unit's record for that round.
  For the first round of S5 to S8, the record lists only items with a
  comment, so the number comes from its header line "Reviewed … facts and
  … outlines".
- **Sent back** is, per unit, the number of blocking findings in Sol's
  note. In brackets: the items with `fix` or `bad` on any point in the
  record, where that number differs. One finding can cover more than one
  item, and some records mark minor findings as `fix`. Where the writer's
  responses state how many items went back, and the record agrees, that
  number leads and the blocking findings go in brackets. This holds for
  two_engrams in S16 round 1, paraphrase-b in S19 round 4 and updated in
  S20 round 4.
- **Sol's verdict line** is the header of Sol's note: verdict, findings,
  blocking.

| Sitting or review | Record round | Units | Judged | Sent back | Sol's verdict line | File |
| --- | --- | --- | --- | --- | --- | --- |
| Plan, round 1 | none | the plan | not recorded: the note has no count | not recorded: the note has no blocking or sent-back line | revise, 15 findings | `plan-round-1-sol.md` |
| Plan, round 2 | none | the plan | not recorded: the note has no count | not recorded: the note has no blocking or sent-back line | revise, 13 findings | `plan-round-2-sol.md` |
| Plan, round 3 | none | the plan | not recorded: the note has no count | not recorded: the note has no blocking or sent-back line | revise, 12 findings | `plan-round-3-sol.md` |
| Plan, round 4 | none | the plan | not recorded: the note has no count | 7 | revise, 7 findings, 7 blocking | `plan-round-4-sol.md` |
| S4, round 1 | 1 | L0 | 18 | L0 8 (10) | revise, 11 findings, 8 blocking | `S4-r1-sol.md`, `L0-r1.toml` |
| S4, round 2 | 2 | L0 | 18 | L0 6 | revise, 6 findings, 6 blocking | `S4-r2-sol.md`, `L0-r2.toml` |
| S4, round 3 | 3 | L0 | 4 | L0 4 | revise, 5 findings, 4 blocking | `S4-r3-sol.md`, `L0-r3.toml` |
| S5, round 1 | 1 | F-work-a, F-work-b, F-career | 371: F-work-a 125, F-work-b 125, F-career 121 | F-work-a 8, F-work-b 2, F-career 5 | revise, 18 findings, 15 blocking | `S5-r1-sol.md`, `F-*-r1.toml` |
| S5, round 2 | 2 | F-work-a, F-work-b, F-career | 17: F-work-a 8, F-work-b 3, F-career 6 | F-work-a 1, F-work-b 1, F-career 1 | revise, 3 findings, 3 blocking | `S5-r2-sol.md`, `F-*-r2.toml` |
| S5, round 3 | 3 | F-work-a, F-work-b, F-career | 3: one per unit | none | accept, 0 findings, 0 blocking | `S5-r3-sol.md`, `F-*-r3.toml` |
| S6, round 1 | 1 | F-house-a, F-house-b, F-money, F-kids | 433: F-house-a 94, F-house-b 81, F-money 143, F-kids 115 | F-house-a 1 (7), F-money 2 (6), F-kids 3 (4); F-house-b 0 (2) | revise, 20 findings, 6 blocking | `S6-r1-sol.md`, `F-*-r1.toml` |
| S6, round 2 | 2 | F-house-a, F-money, F-kids | 6: F-house-a 1, F-money 2, F-kids 3 | F-kids 2 | revise, 2 findings, 2 blocking | `S6-r2-sol.md`, `F-*-r2.toml` |
| S6, round 3 | 3 | F-kids | 4 | F-kids 1 (2) | revise, 2 findings, 1 blocking | `S6-r3-sol.md`, `F-kids-r3.toml` |
| S7, round 1 | 1 | F-running, F-choir, F-travel | 404: F-running 147, F-choir 113, F-travel 144 | F-running 4 (18), F-choir 1 (11), F-travel 1 (8) | revise, 21 findings, 6 blocking | `S7-r1-sol.md`, `F-*-r1.toml` |
| S7, round 2 | 2 | F-running, F-choir, F-travel | 11: F-running 9, F-choir 1, F-travel 1 | none | accept, 1 finding, 0 blocking | `S7-r2-sol.md`, `F-*-r2.toml` |
| S8, round 1 | 1 | F-everyday-a, F-everyday-b, F-people | 289: F-everyday-a 100, F-everyday-b 99, F-people 90 | F-everyday-a 11 (14), F-everyday-b 4 (6), F-people 2 (5) | revise, 26 findings, 17 blocking | `S8-r1-sol.md`, `F-*-r1.toml` |
| S8, round 2 | 2 | F-everyday-a, F-everyday-b, F-people | 17: F-everyday-a 11, F-everyday-b 4, F-people 2 | none (F-everyday-a 1, F-people 1) | accept, 2 findings, 0 blocking | `S8-r2-sol.md`, `F-*-r2.toml` |
| G2 close check | none | not named in the note | not recorded: the note is a header only | none | accept, 0 findings, 0 blocking | `G2-close-sol.md` |
| S9, round 1 | 1 | E-work-a, E-work-b, E-career, X-a | 74: E-work-a 22, E-work-b 22, E-career 20, X-a 10 | E-work-a 6, E-work-b 14, E-career 8, X-a 9 | revise, 37 findings, 37 blocking | `S9-r1-sol.md`, `*-r1.toml` |
| S9, round 2 | 2 | E-work-a, E-work-b, E-career, X-a | 38: E-work-a 7, E-work-b 14, E-career 8, X-a 9 | E-career 2 (3), X-a 3 | revise, 6 findings, 5 blocking | `S9-r2-sol.md`, `*-r2.toml` |
| S9, round 3 | 3 | E-work-b, E-career, X-a | 9: E-work-b 1, E-career 5, X-a 3 | E-career 1, X-a 1 | revise, 2 findings, 2 blocking | `S9-r3-sol.md`, `*-r3.toml` |
| S10, round 1 | 1 | E-house-a, E-house-b, E-money, E-kids | 68: E-house-a 14, E-house-b 14, E-money 22, E-kids 18 | E-house-a 5, E-house-b 3, E-money 6, E-kids 5 | revise, 19 findings, 19 blocking | `S10-r1-sol.md`, `*-r1.toml` |
| S10, round 2 | 2 | E-house-a, E-house-b, E-money, E-kids | 24: E-house-a 6, E-house-b 5, E-money 8, E-kids 5 | E-house-a 2, E-house-b 1, E-money 2 | revise, 5 findings, 5 blocking | `S10-r2-sol.md`, `*-r2.toml` |
| S10, round 3 | 3 | E-house-a, E-house-b, E-money | 6: E-house-a 2, E-house-b 1, E-money 3 | E-house-a 1, E-money 2 | revise, 3 findings, 3 blocking | `S10-r3-sol.md`, `*-r3.toml` |
| S11, round 1 | 1 | E-running-a, E-running-b, E-choir, E-travel | 70: E-running-a 13, E-running-b 13, E-choir 22, E-travel 22 | E-running-a 3, E-running-b 6, E-choir 3, E-travel 6 | revise, 18 findings, 18 blocking | `S11-r1-sol.md`, `*-r1.toml` |
| S11, round 2 | 2 | E-running-a, E-running-b, E-choir, E-travel | 28: E-running-a 3, E-running-b 7, E-choir 7, E-travel 11 | E-running-b 1, E-travel 4 | revise, 5 findings, 5 blocking | `S11-r2-sol.md`, `*-r2.toml` |
| S11, round 3 | 3 | E-running-b, E-travel | 6: E-running-b 2, E-travel 4 | E-travel 2 | revise, 2 findings, 2 blocking | `S11-r3-sol.md`, `*-r3.toml` |
| S12, round 1 | 1 | E-everyday-a, E-everyday-b, E-people, X-b | 56: E-everyday-a 17, E-everyday-b 16, E-people 15, X-b 8 | E-everyday-a 7, E-everyday-b 10, E-people 7, X-b 7 | revise, 31 findings, 31 blocking | `S12-r1-sol.md`, `*-r1.toml` |
| S12, round 2 | 2 | E-everyday-a, E-everyday-b, E-people, X-b | 36: E-everyday-a 9, E-everyday-b 11, E-people 9, X-b 7 | E-everyday-a 1, E-everyday-b 2, X-b 4 | revise, 7 findings, 7 blocking | `S12-r2-sol.md`, `*-r2.toml` |
| S12, round 3 | 3 | E-everyday-a, E-everyday-b, E-people, X-b | 13: E-everyday-a 5, E-everyday-b 3, E-people 1, X-b 4 | X-b 2 | revise, 2 findings, 2 blocking | `S12-r3-sol.md`, `*-r3.toml` |
| G3 close check | 4 | E-career, E-house-a, E-money, E-people, E-travel, E-work-b, X-a, X-b | 11: E-career 1, E-house-a 1, E-money 2, E-people 1, E-travel 2, E-work-b 1, X-a 1, X-b 2 | X-a 1, X-b 1 | revise, 2 findings, 2 blocking | `G3-close-sol.md`, `E-*-r4.toml`, `X-*-r4.toml` |
| S13, round 1 | 1 | linked | 12 | linked 7 | revise, 7 findings, 7 blocking | `S13-r1-sol.md`, `linked-r1.toml` |
| S13, round 2 | 2 | linked | 3 | linked 3 | revise, 3 findings, 3 blocking | `S13-r2-sol.md`, `linked-r2.toml` |
| S13, round 3 | 3 | linked | 3 | linked 3 | revise, 3 findings, 3 blocking | `S13-r3-sol.md`, `linked-r3.toml` |
| S14 and S15, round 1 | none | Q0-1 to Q0-6 (slot ledgers) | not recorded: slot reviews write no record, and the note gives no count | Q0-1 5, Q0-2 4, Q0-3 3, Q0-4 2, Q0-5 3, Q0-6 5 | revise, 34 findings, 22 blocking | `S14-S15-r1-sol.md` |
| S14 and S15, round 2 | none | Q0-1, Q0-2, Q0-3, Q0-5 | not recorded: as round 1 | Q0-1 1, Q0-2 1, Q0-3 1, Q0-5 2 | revise, 6 findings, 5 blocking | `S14-S15-r2-sol.md` |
| S14 and S15, round 3 | none | Q0-1 to Q0-6 | not recorded: as round 1 | none | accept, 0 findings, 0 blocking | `S14-S15-r3-sol.md` |
| S16, round 1 | 1 | plain-a, paraphrase-a, plain-b, cross_language, identifier, updated, replaced, follow_up-a, follow_up-b, change_of_subject, file, two_engrams | 106: plain-a 23, paraphrase-a 23, plain-b 6, and 6 in each of the other nine units | plain-a 11, paraphrase-a 23, plain-b 3, cross_language 1 (3), updated 2 (3), replaced 5, follow_up-a 3, follow_up-b 3, file 1 (2), two_engrams 4 (3 blocking findings) | revise, 60 findings, 55 blocking | `S16-r1-sol.md`, `*-r1.toml` |
| S16, round 2 | 2 | plain-a, paraphrase-a, plain-b, cross_language, updated, replaced, follow_up-b, file, two_engrams | 50: plain-a 6, paraphrase-a 21, plain-b 3, cross_language 3, updated 3, replaced 5, follow_up-b 3, file 2, two_engrams 4 | plain-a 5 (4), paraphrase-a 21 (2), plain-b 2, updated 1, replaced 3, follow_up-b 2; two_engrams 0 (1) | revise, 40 findings, 34 blocking | `S16-r2-sol.md`, `*-r2.toml` |
| S16, round 3 | 3 | plain-a, plain-b, replaced, follow_up-b, two_engrams | 13: plain-a 4, plain-b 2, replaced 4, follow_up-b 2, two_engrams 1 | plain-a 4, plain-b 1, replaced 2, follow_up-b 1; two_engrams 0 (1) | revise, 12 findings, 8 blocking | `S16-r3-sol.md`, `*-r3.toml` |
| S17, round 1 | none | Q0-7 (slot ledger) | not recorded: slot reviews write no record, and the note gives no count | Q0-7 11 | revise, 13 findings, 11 blocking | `S17-r1-sol.md`; same review also in `Q0-7-r1-sol.md`. Check after the fixes: `validate --stage questions --items` showed nothing about `slots/Q0-7.toml` (`Q0-7-responses.md`) |
| S17, round 2 | none | Q0-7 | not recorded: as round 1 | Q0-7 2 | revise, 2 findings, 2 blocking | `S17-r2-sol.md` |
| S18, round 4 | 4 | plain-a, plain-b | 22: plain-a 8, plain-b 14 | plain-b 5 | revise, 5 findings, 5 blocking | `S18-r4-sol.md`, `plain-*-r4.toml` |
| S18, round 5 | 5 | plain-b | 5 | plain-b 2 | revise, 2 findings, 2 blocking | `S18-r5-sol.md`, `plain-b-r5.toml` |
| S18, round 6 | none | plain-a, plain-b | 0: both questions of round 5 were dropped under ruling 8 | none | accept, 0 findings, 0 blocking | `S18-r6-sol.md` |
| S19, round 4 | 4 | paraphrase-a, paraphrase-b | 36: paraphrase-a 11, paraphrase-b 25 | paraphrase-b 6 (5 blocking findings) | revise, 14 findings, 5 blocking | `S19-r4-sol.md`, `paraphrase-*-r4.toml` |
| S19, round 5 | 5 | paraphrase-b | 6 | paraphrase-b 1 | revise, 1 finding, 1 blocking | `S19-r5-sol.md`, `paraphrase-b-r5.toml` |
| S19, round 6 | none | paraphrase-a, paraphrase-b | 0: the question of round 5 was dropped under ruling 8 | none | accept, 0 findings, 0 blocking | `S19-r6-sol.md` |
| S20, round 4 | 4 | cross_language, identifier, updated, replaced, file | 70: cross_language 20, identifier 13, updated 15, replaced 8, file 14 | cross_language 2, identifier 1, updated 6 (5 blocking findings), file 3 | revise, 46 findings, 11 blocking | `S20-r4-sol.md`, `*-r4.toml` |
| S20, round 5 | 5 | cross_language, identifier, updated, file | 11: cross_language 2, identifier 1, updated 5, file 3 | none | accept, 6 findings, 0 blocking | `S20-r5-sol.md`, `*-r5.toml` |
| S21, round 4 | 4 | follow_up-b, change_of_subject, two_engrams | 41: follow_up-b 24, change_of_subject 10, two_engrams 7 | follow_up-b 7, change_of_subject 2 | revise, 35 findings, 9 blocking | `S21-r4-sol.md`, `*-r4.toml` |
| S21, round 5 | 5 | follow_up-b, change_of_subject | 2: one per unit | none | accept, 0 findings, 0 blocking | `S21-r5-sol.md`, `*-r5.toml` |
| S22, round 1 | none | Q0-8 (slot ledger) | not recorded: slot reviews write no record, and the note gives no count | Q0-8 3 | revise, 5 findings, 3 blocking | `S22-r1-sol.md`. Check after the fixes: `validate --stage questions --items` showed nothing about `slots/Q0-8.toml` (`Q0-8-responses.md`) |
| S22, round 2 | none | Q0-8 | not recorded: as round 1 | none | accept, 0 findings, 0 blocking | `S22-r2-sol.md` |
| S23, round 7 | 7 | paraphrase-b, updated, replaced | 9: 3 per unit | none | accept, 4 findings, 0 blocking | `S23-r7-sol.md`, `*-r7.toml` |
| Final sweep of the files, round 9 | 9 | X-a, X-b | 2: X-a 1, X-b 1 | X-b 1 | revise, 1 finding, 1 blocking | `final-sweep-r9-sol.md`, `X-*-r9.toml` |
| Final sweep of the files, round 10 | 10 | X-b | 1 | none | accept, 0 findings, 0 blocking | `final-sweep-r10-sol.md`, `X-b-r10.toml` |
| Tool review of rulings 9 to 15, round 1 | none | tool-rulings | not recorded: a tool review writes no record, and the note gives no count | tool-rulings 3 | revise, 4 findings, 3 blocking | `tool-rulings-r1-sol.md` |
| Tool review of rulings 9 to 15, round 2 | none | tool-rulings | not recorded: as round 1 | tool-rulings 2 | revise, 2 findings, 2 blocking | `tool-rulings-r2-sol.md` |
| Tool review of ruling 16, round 1 | none | tool-ruling-16 | not recorded: as above | none | accept, 3 findings, 0 blocking | `tool-ruling-16-r1-sol.md` |

Notes:

- No record has round 6, 8 or 11. Round 6 of S18 and S19 judged nothing
  and wrote no record. The files do not say why the record numbers skip
  8 and 11.
- The round 3 records of E-kids and E-work-a, which the G3 section names,
  are no longer in `reviews/`. So S9 and S10, round 3, list no record for
  those two units.
- `S17-r1-sol.md` and `Q0-7-r1-sol.md` hold the same review of Q0-7: the
  same header and the same 13 findings, worded slightly differently.
- The tool review of rulings 9 to 15 ends at round 2 with verdict
  "revise" and 2 blocking findings. No later note exists, and
  `tool-rulings-responses.md` answers only round 1.
- Two earlier lines in this file differ from the notes. G5, attempt 2,
  gives verdict "accept" for both final-sweep notes; `final-sweep-r9-sol.md`
  says "revise". G5, attempt 3, gives 2 minor findings for the ruling 16
  tool review; `tool-ruling-16-r1-sol.md` gives 3. Those lines are left as
  they were.

## 2026-11-29 · G5, attempt 4

This attempt follows the fixes of rulings 18 and 19. No world content
changed: no engram, file, fact, manifest, slot or question. I ran the
tests, lint, `validate --items`, `stats` and `export`, checked
`build/recall_sets.json` against `build/questions.json`, and checked
ACCEPTANCE.md line by line.

### Review rounds since the last section

Two review rounds ran on the fixes of rulings 18 and 19 after the section
"rounds completed" was written. No record (`*.toml`) was written for them.
They are recorded here so that rounds.md misses no round.

| Review | Units | Judged | Sent back | Sol's verdict line | File |
| --- | --- | --- | --- | --- | --- |
| Final fixes, round 1 | export-sets, rounds | not recorded: the note gives no count | rounds (3 blocking findings) | revise, 5 findings, 3 blocking | `final-fixes-r1-sol.md` |
| Final fixes, round 2 | rounds | not recorded: the note gives no count | rounds (1 blocking finding) | revise, 1 finding, 1 blocking | `final-fixes-r2-sol.md` |

- Round 1: the writer fixed findings 1 to 3 and left finding 4 (minor)
  as it was (`final-fixes-responses.md`). The responses do not answer
  finding 5 (minor, unit export-sets: the real-world test checks the sets
  against a flat export built from the same turn list).
- Round 2: its one blocking finding is that rounds.md did not record
  round 1. The table above records it. No response to round 2 exists,
  and no third round has run.

### B6 record: `build/b6.json`

Written by `test_b6_on_the_real_world` on Reef's test database, with the
same settings as attempt 3. The last run (without the gate variable)
wrote it. Input digest of `eval/world/`: `7ffa2583bc8c…`. The results are
the same as in attempts 1 to 3.

| Family | Turns | Found | Rate |
| --- | --- | --- | --- |
| plain | 59 | 54 | 91.5% |
| paraphrase | 22 | 15 | 68.2% |
| cross_language | 26 | 2 | 7.7% |
| identifier | 19 | 17 | 89.5% |
| updated | 22 | 21 | 95.5% |
| replaced | 14 | 13 | 92.9% |
| follow_up | 52 | 36 | 69.2% |
| change_of_subject | 30 | 25 | 83.3% |
| linked | 8 | 6 | 75.0% |
| file | 20 | 12 | 60.0% |
| two_engrams | 12 | 12 | 100% |
| **All** | **284** | **213** | **75.0%** |

Against B6: `plain` at least 42 of 59: 54. Holds. All turns between 100
and 227 of 284: 213. Holds.

### `validate --items`

Exit code 0. Every line holds, and no failing item is listed.

```
schema holds problems=0 need=0 review items of dropped questions=62 review entries of dropped or renamed ids=6
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A4 holds problems=0 need=0 engrams=250 need>0
A5 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need good>=95% bad=0
B1 holds turns=284 problems=0 need=0
B2 holds turns=284 problems=0 need=0
B3 holds cap=3 need<=4 expected=188/250 (75.2%) need>=50% clustered turns=198/284 (69.7%) need>=40% families short=0
B4 holds turns=284 with a relative day=0 need=0
B5 holds good per family: plain 59/59; paraphrase 22/22; cross_language 26/26; identifier 19/19; updated 22/22; replaced 14/14; follow_up 26/26; change_of_subject 15/15; linked 8/8; file 20/20; two_engrams 12/12 need>=95% points set aside by a ruling=3
B6 holds plain=54/59 need>=42 all=213/284 need 100-227
```

### Family sizes (`stats`)

`stats` exits 0. Conversation families count conversations; turns in
brackets.

| Family | In the set | At least |
| --- | --- | --- |
| plain | 59 | 40 |
| paraphrase | 22 | 20 |
| cross_language | 26 | 20 |
| identifier | 19 | 15 |
| updated | 22 | 20 |
| replaced | 14 | 12 |
| follow_up | 26 (52 turns) | 25 |
| change_of_subject | 15 (30 turns) | 12 |
| linked | 8 | 8 |
| file | 20 | 15 |
| two_engrams | 12 | 12 |

243 entries, 284 turns. World: 250 engrams (personal 175, gezin 75), 18
files (html 6, md 2, txt 10), 1,279 facts.

### `export` and `build/recall_sets.json`

`export` exits 0 and wrote `export.json`, `questions.json` (284 turns)
and `recall_sets.json` (243 entries).

| Set | Single questions | Sessions | Turns |
| --- | --- | --- | --- |
| plain | 59 | 0 | 59 |
| paraphrase | 22 | 0 | 22 |
| cross_language | 26 | 0 | 26 |
| identifier | 19 | 0 | 19 |
| updated | 22 | 0 | 22 |
| replaced | 14 | 0 | 14 |
| follow_up | 0 | 26 | 52 |
| change_of_subject | 0 | 15 | 30 |
| linked | 8 | 0 | 8 |
| file | 20 | 0 | 20 |
| two_engrams | 12 | 0 | 12 |
| **All** | **202** | **41** | **284** |

My own check, separate from the tests:

- The turn ids are exactly those of `questions.json`: 284 ids, none twice,
  the same set and the same order.
- Every session has two turns of one family. Every item has the keys
  `id`, `text`, `expected`, `answer`, `set`. Text and family match
  `questions.json`.
- Outside `linked`, `expected` equals that of `questions.json`.
- Each of the 8 `linked` questions expects one item, the person's card,
  which is one of its two items in `questions.json`. Its check phrase
  stands in that card's text.

### Tests and lint

- `EVAL_WORLD_GATE=G5 just test-py tests/test_eval_world.py`: 269 passed.
  `test_the_real_world_validates`, `test_the_real_world_recall_sets` and
  `test_b6_on_the_real_world` ran and passed.
- `just test-py tests/test_eval_world.py`: 269 passed.
- `just lint`: passes (ruff check: all checks passed; ruff format: 321
  files already formatted).

### ACCEPTANCE.md, line by line

| Line | Holds | Evidence |
| --- | --- | --- |
| A1 | yes | validate: 250 engrams, gezin 75, 18 files |
| A2 | yes | validate: anchors 1490/1490, facts stated 1279/1279 |
| A3 | yes | validate: 268/268 good, current records |
| A4 | yes | validate: 0 problems |
| A5 | yes | validate: 268/268 good |
| A6 | yes | validate: 17 months, last 2026-11-30 |
| A7 | yes | validate: 7 kinds; nl 58.4%, en 41.6%; median 191; 12.0% over 600, 12.0% under 80 |
| A8 | yes | validate: average 2.11, 21 without links, 0 broken |
| A9 | yes | validate: 172/250 (68.8%) |
| A10 | yes | validate: 15 replaced, 31 updated |
| A11 | yes | validate: 268/268 good, 0 bad |
| B1 | yes | validate: 284 turns, 0 problems |
| B2 | yes | validate: 0 problems |
| B3 | yes | validate: cap 3; 188/250 (75.2%) expected; 198/284 (69.7%) clustered; no family short |
| B4 | yes | validate: 0 |
| B5 | yes | validate: every family 100% good; 3 points set aside by ruling 14 |
| B6 | yes | validate and gate test: plain 54/59, all 213/284 |
| C1 | yes | validate prints one line per (M) line; `stats` prints counts; `export` writes `export.json`, `questions.json` and `recall_sets.json`; the sets hold one set per family, each conversation as one session, and a `linked` question expecting only its card (my check above and `test_the_real_world_recall_sets`) |
| C2 | yes | `test_the_real_world_validates` and `test_b6_on_the_real_world` exist and pass |
| C3 | yes | 269 passed with and without the gate; lint passes |
| C4 | yes | README has "How to add to the world" and "How to run the checks"; the export line names `recall_sets.json` |
| D1 | yes | 153 review records, every one writer `claude-opus-5.5`, reviewer `gpt-6.2-sol`; 70 notes by Sol (`*-sol.md`), the two final-fixes notes among them; the README names both models |
| D2 | yes, with this section | Every Sol note and every record round is in rounds.md: T1 and R1 in "G0 and G1", the pilot and counts in the G4 sections, round 12 in "G5, attempt 3", the rest in "rounds completed". Before this section, final fixes rounds 1 and 2 were missing; the table at the top of this section records them |
| D3 | yes | dropped drafts stay in `drafts/` (361 drafts, 243 entries kept); items past four rounds are reported: two files (rounds 9 and 10) and linked-04, -06, -14 (rulings 10 and 14) |

### What is still open

- Final fixes, round 2, ends with verdict "revise" and one blocking
  finding. That finding is about rounds.md, and this section answers it,
  but Sol has not seen this section.
- Finding 5 of round 1 (minor, export-sets) has no response.

Every line of `validate` holds, the tests pass with and without the gate,
lint passes, and every line of sections A to D holds. Gate G5 passes.

## 2026-12-02 · code family

This section closes the `code` family of ruling 21. No engram, file,
fact, manifest, slot batch other than `Q0-9`, or other family's question
changed.

### Ruling 13: what was taken out

I checked the latest record of every `code` question in
`questions/code.toml` against `code-r1.toml` and `code-r2.toml`.

- No question was taken out in this step. All 21 questions have a latest
  record that is good on all five points, and no record is out of date.
- code-01 and code-09 were sent back in round 1 (point No assumption).
  Both were redrafted. Their round 2 records are good on all five points.
- code-10 was already out before this step. Its round 1 record says
  "fix" on No assumption: the question says the dishwasher shows e24
  again, but the log records one e24 fault, fixed, and "fine since". The
  writer found no honest redraft (`code-responses.md`). Its draft stays
  in `drafts/code.toml`.
- No point of a `code` question is set aside in `overrides.toml`.

The `code` family has 21 questions. It needs at least 15.

### `validate --items`

`uv run --frozen python scripts/eval/world.py validate --items`, run
after the tests below. It exits with 0 and lists no failing item.

```
schema holds problems=0 need=0 review items of dropped questions=63 review entries of dropped or renamed ids=6
A1 holds engrams=250 gezin=75 personal=175 files=18 need engrams>=240 gezin>=40 files>=12
A2 holds anchors=1490/1490 facts stated=1279/1279
A3 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A4 holds problems=0 need=0 engrams=250 need>0
A5 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need fix=0 bad=0
A6 holds span=17 months (2025-06-01 to 2026-11-30) need>=14 and last<=2026-11-30
A7 holds kinds with>=15: 7 need>=6; nl=58.4% en=41.6% need>=25%; median=191 need 120-350; over600=12.0% need>=10% under80=12.0% need>=10%
A8 holds average=2.11 need>=1.5 none=21 need>=15 broken=0
A9 holds clustered=172/250 (68.8%) need>=60%
A10 holds replaced=15 need>=12 updated=31 need>=20
A11 holds good=268/268 fix=0 bad=0 missing=0 stale=0 need good>=95% bad=0
B1 holds turns=305 problems=0 need=0
B2 holds turns=305 problems=0 need=0
B3 holds cap=4 need<=4 expected=190/250 (76.0%) need>=50% clustered turns=209/305 (68.5%) need>=40% families short=0
B4 holds turns=305 with a relative day=0 need=0
B5 holds good per family: plain 59/59; paraphrase 22/22; cross_language 26/26; identifier 19/19; updated 22/22; replaced 14/14; follow_up 26/26; change_of_subject 15/15; linked 8/8; file 20/20; two_engrams 12/12; code 21/21 need>=95% points set aside by a ruling=3
B6 holds plain=54/59 need>=42 all=233/305 need 107-244
```

Before the tests, the same command printed the same lines, except
`B6 stale the record is older than eval/world, scripts/eval,
tests/test_eval_world.py`. The gated test run refreshed the record.

### B6 record: `build/b6.json`

Searched by words alone on Reef's test database:
`search_engrams(principal, text, limit=5, semantic=False, rerank=False,
files=True)`, no embeddings.

| Family | Turns | Found in first five | Share |
| --- | --- | --- | --- |
| plain | 59 | 54 | 91.5% |
| paraphrase | 22 | 15 | 68.2% |
| cross_language | 26 | 2 | 7.7% |
| identifier | 19 | 17 | 89.5% |
| updated | 22 | 21 | 95.5% |
| replaced | 14 | 13 | 92.9% |
| follow_up | 52 | 36 | 69.2% |
| change_of_subject | 30 | 25 | 83.3% |
| linked | 8 | 6 | 75.0% |
| file | 20 | 12 | 60.0% |
| two_engrams | 12 | 12 | 100.0% |
| code | 21 | 20 | 95.2% |
| all | 305 | 233 | 76.4% |

`plain` needs at least 70% (42 of 59). All questions together need 35%
to 80% (107 to 244 of 305). Both hold.

### `export` and `build/recall_sets.json`

`uv run --frozen python scripts/eval/world.py export` wrote
`build/export.json`, `build/questions.json` and `build/recall_sets.json`.
`build/recall_sets.json` holds 21 `code` questions, code-01 to code-22
without code-10.

### Tests and lint

- `EVAL_WORLD_GATE=G5 just test-py tests/test_eval_world.py`: 284 passed.
  `test_the_real_world_validates` and `test_b6_on_the_real_world` ran
  and printed `B6 holds plain=54/59 need>=42 all=233/305 need 107-244`.
  I ran the gated tests a second time to see that output. The record is
  from that run, with the same numbers.
- `just test-py tests/test_eval_world.py`: 284 passed.
- `just lint`: passes (ruff check: all checks passed; ruff format: 339
  files already formatted).
