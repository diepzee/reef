# Time dream: broad candidates, model decisions

This updates selection on [PR #228](https://github.com/diepzee/reef/pull/228).
The earlier [review report](2026-12-04-dream-time-review.md) records the
previous 29/47 result; it is superseded for candidate selection by this report.

The planner now excludes only stored files, replaced notes and paths with a
day or month. A bare event year never marks a dated record; a school-year
range such as 2026-27 is not mistaken for a month. Every other paragraph or
list item containing a past calendar reference is a candidate, regardless
of its title, tense, historical wording, checked status or validity wording.
Calendar references inside links qualify too. Partial months and years use
their first day as a selection bound, not an asserted event date. The model
receives the whole note and must resolve the date and temporal meaning.

The model confirms whether the whole note describes the present, then
returns a decision per candidate: unchanged, planned, or happened with
supplied evidence. Unchanged text must match exactly. Mixed decisions can
repair one clause while preserving another. Both the assessed input version
and a successfully applied output version are remembered, so fine clauses
and validated rewrites do not cause another paid pass. A later external edit
remains eligible. Fact, evidence, scope, cost and concurrency checks remain.

## Selection results

| Measure | Result |
| --- | --- |
| Defects among candidates | **43/45 (95.6%)** |
| Protected clauses among candidates | **44/125** |
| Candidate spans / notes | **530 / 156** |
| Candidate notes without a known time defect | **126** |
| Held-out current notes among candidates | **10/10** |
| Held-out records among candidates | **7/10** |
| Held-out dated paths excluded before the model | **3/3** |

Candidates are not edits. The protected candidates must remain unchanged
after model assessment; no real-model precision result is claimed here.
Fake-model regressions cover unchanged decisions, mixed decisions,
whole-note record refusal, exact preservation and version-based reuse.
The unchanged 80% independently judged repair bar is still unmeasured.

## Every remaining defect

| Defect | Note | Why it is not a candidate |
| --- | --- | --- |
| time-070 | gezin/kinderen/beslissing-oren-tuur-2026-10.md | The path contains October 2026, so the hard month-path rule excludes the whole note, including its live follow-up list. |
| time-142 | personal/work/project-brief-battery-life-2026-05.md | The May battery brief has a month in its path, not a bare year, so the hard month-path rule excludes it. |

Under [ruling 5](../../eval/dream/RULINGS.md), dated 4 December 2026,
time-003 and time-024 move to protected clauses because their note is
marked as replaced. They remain outside the candidate set. The inventory
now has 45 defects and 125 protected clauses, retaining all 170 originals.
The two month-dated defects above still count as misses; those misses are
accepted rather than weakening the hard path rule. The expected selection
is **43 of 45**, and this measurement meets it. The roof
clause time-159 is now a candidate through the calendar reference in its
link; the model must interpret it using the whole trip note.

## Offline API cost scenario

The provider changed to Google (Gemini API) on 4 December 2026, and the
model to Gemini 4 Hydrogen (`gemini-4-hydrogen`) on 5 December. At its
[documented paid-tier prices](https://ai.google.dev/gemini-api/docs/pricing),
accounting uses US$1.50 input and US$7.50 output per million tokens.
Gemini 4 Hydrogen cannot disable thinking: `LOW` is explicit and thought
tokens are charged as output. The following **zero-thought
scenario is a lower bound for this token estimate, not expected billing**.
Real thought usage and provider billing remain unmeasured.

| Space | First-pass requests | Estimated input/output tokens | First-pass scenario cost | Full-sweep requests / scenario cost |
| --- | --- | --- | --- | --- |
| personal | 48 | 80,125 / 10,553 | US$0.199335 | 104 / US$0.414584 |
| gezin | 52 | 78,413 / 9,795 | US$0.191082 | 52 / US$0.191082 |
| Both spaces | **100** | **158,538 / 20,348** | **US$0.390417** | **156 / US$0.605666** |

This is an offline planning estimate, not measured provider usage. It assumes
four UTF-8 bytes per token, copied candidate output plus sixteen extra tokens
per edited clause, zero thought tokens, no retries or caching, and successful
repairs of
ledger-positive candidate notes. The first-pass scenario stops after ten
changed notes per space, as production does for a copy with fewer than 200
search/read pairs. The ledger controls only this disclosed estimate's stop
point, never planner or provider inputs. Real output, classification errors,
refusals and tokenization can change the bill. A record rejected as a whole
needs less output than this estimate assumes.

The sum of per-request conservative reservations for this scenario is
US$4.023023; a complete sweep sums to US$6.303559. These assume every request
uses the full output allowance and the UTF-8 byte input bound. This sum is
not simultaneous spend: each successful request settles before
the next reservation. A cap can stop a real run earlier if thoughts or refusals
consume more than the scenario assumes. Successful responses settle to actual
tokens at the configured conservative rates; uncertain calls keep their
reservations.
The existing per-dream and per-person daily caps still apply.

Reproduce the numeric report, protected identifiers and costs without a
database or API key:

```sh
.venv/bin/python scripts/eval/dream_time_selection.py --output eval/dream/results/time-candidates-2026-12-04.json
just test-py tests/test_dream_time.py tests/test_dream_time_review.py -s
```

## Validation

Ruling 5 changes the inventory and reporting only; planner behavior is
unchanged. A regression checks both reclassified clauses stay protected
and excluded, both dated-path clauses remain missed defects, and the total
inventory stays at 170. The real-model measurement waits for the key and
Wouter's go; no provider call was made for this update.

Ruling 5 validation: `just test-py tests/test_dream_time.py tests/test_dream_world.py
tests/test_dream_run.py -q` passed **108 tests**; `just lint` passed.
The checks below are from the preceding implementation build:

- `just test-py`: 3,359 passed, 6 skipped.
- Final focused selection, model-decision, journal and runner checks: 130 passed.
- `just test-js`: 225 passed; `just typecheck` and `just lint` passed.
- Ten new selection regressions failed before the filtering changes.
- No production/shared database access, real-model calls or API-key access.
  The coordinator still runs the independent-provider semantic measurement.

## Every protected candidate

These 44 inventory clauses are eligible for assessment, not authorized changes.

| Protected clause | Note |
| --- | --- |
| time-001 | personal/career/review-2025.md |
| time-002 | personal/career/review-2025.md |
| time-004 | personal/career/review-2026.md |
| time-006 | personal/career/review-2026.md |
| time-009 | personal/career/review-2026.md |
| time-012 | personal/career/one-on-one-log-hilde.md |
| time-013 | personal/career/one-on-one-log-hilde.md |
| time-015 | personal/career/one-on-one-log-hilde.md |
| time-026 | personal/career/beslissing-opleiding-2026.md |
| time-028 | personal/koor/thuis-oefenen.md |
| time-044 | personal/thuis/auto-grijze-break.md |
| time-054 | gezin/huis/offerte-badkamer-2026.md |
| time-056 | gezin/huis/keuze-energieleverancier-2025.md |
| time-057 | gezin/huis/dakwerken-planning-2027.md |
| time-059 | gezin/huis/dakwerken-planning-2027.md |
| time-063 | gezin/huis/waterschade-badkamer-2026.md |
| time-067 | gezin/kinderen/zwemles-tuur-2026-2027.md |
| time-075 | gezin/kinderen/schoolkalender-2026-2027.md |
| time-076 | gezin/kinderen/schoolkalender-2026-2027.md |
| time-077 | gezin/kinderen/schoolkalender-2026-2027.md |
| time-078 | gezin/kinderen/schoolkalender-2026-2027.md |
| time-085 | personal/geld/beslissing-eigen-rekening.md |
| time-086 | personal/geld/domiciliering-stopzetten.md |
| time-087 | personal/people/hilde-verhaegen.md |
| time-088 | personal/people/hilde-verhaegen.md |
| time-093 | personal/lopen/half-marathon-signup-decision.md |
| time-097 | personal/lopen/physio-check-ups-decision.md |
| time-104 | gezin/reizen/boeking-chalet-zomer-2026.md |
| time-107 | gezin/reizen/boeking-chalet-zomer-2026.md |
| time-109 | gezin/reizen/boeking-chalet-winter-2027.md |
| time-110 | personal/reizen/boeking-porto-2026.md |
| time-113 | personal/reizen/travel-documents.md |
| time-137 | personal/work/project-brief-peilnet-v2.md |
| time-138 | personal/work/peilnet-roadmap-2026.md |
| time-139 | personal/work/project-brief-dender-oost-pilot.md |
| time-148 | personal/work/release-notes-peilnet-2-2.md |
| time-151 | personal/work/peilnet-roadmap-2026.md |
| time-152 | personal/work/peilnet-roadmap-2026.md |
| time-153 | personal/work/peilnet-roadmap-2026.md |
| time-154 | personal/work/goals-2026-second-half.md |
| time-155 | personal/work/peilnet-roadmap-2027.md |
| time-163 | gezin/huis/keuze-energieleverancier-2025.md |
| time-166 | gezin/geld/begroting-2027.md |
| time-169 | gezin/huis/dakwerken-planning-2027.md |
