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
