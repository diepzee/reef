# RUG-158 second review rework — PR #303

## Design and rollout

`REEF_SEARCH_PARTS` is a server-only switch, **off by default**. Off preserves
main-branch recall/open payloads and treats part fragments as ordinary unknown
paths. On enables `space/path.md#part=1:<16-hex-digest>:start-end`, using
absolute Unicode offsets and an exclusive end. The digest checks staleness;
it is not an edit token. Plain opens remain unchanged in both states.

The fixed budget remains 5,000 core characters plus at most 500 context
characters per side. Returned context snaps forward to a line start within
that allowance, or to the core start when no line fits. `body` is always
literal source. A detached table's repeated header is a separate
`table_header`, charged against the before-context allowance; it is never
attached to prose beyond the table or prepended to body text.

Recall retains its existing title, heading, gap marker and piece boundary.
Only a part-opening hint and compact heading path are added: no `other_parts`
or `body_version`. An H1 equal to the engram title is omitted, and each heading
is capped at 80 characters. A matching snippet beyond the first passage of a
merged piece selects a later window inside that piece, retaining contextual
formatting. Unlocatable text keeps its original passage and plain open ref.

Outlines remain opt-in, at most 32 entries and 4,096 JSON characters, falling
back to H2 headings before truncation. Every entry now includes a copyable ref
whose core fits the budget. Historical refs are opened with the same `as_of`.
Stale refs return a current outline from at most 16,384 source characters,
with truncation explicit. Markdown parsing is block-only, lazy and threaded;
no inline parser runs. Normal reads share a parse per engram per open call.
A cached prefix scan may expand if the same call subsequently reads a valid
current part. YAML mapping front matter supports lists and folded values;
unindented Markdown headings conservatively prevent masking a preamble.

Every valid current part records `core_chars / engram_chars` as its usage
weight, including parts served from the per-call source cache. The existing
`Real` column supports it: no schema change. A complete walk sums to one read.
Context/header overlap does not increase that weight. Stale/invalid refs add
no read, and historical reads retain main's no-usage behavior. Part reads
skip the links query that their payload does not use.

Rejected or removed: weak additional-match refs; rewriting recall into bare
source text; prepending synthetic context to body; dead block-numbering code;
session/step heuristics for usage; parser-version-dependent addressing; and
changing budgets, fixtures or policies after seeing measurement results.

## Assistant instructions and test repairs

Protocol and both tool descriptions explain that a part is a positional
window, may begin/end mid-sentence, and does not establish that an absent fact
is absent from the engram. Read-on refs identify both directions; null means
an end. The plain ref is recommended immediately for comparisons, lists,
all/every questions, before `write`, and when a second part would be needed.
`correct` needs exact source text. Outline refs are copied, not constructed.

The proposed blanket explanation that two parts usually cost as much as a
whole engram was not adopted: the prior private measurement averaged 22,401
whole JSON characters versus roughly 12,000–13,200 for two sampled parts.
The requested second-part fallback remains; the explanation is avoiding
accumulated overlap rather than making an unsupported cost claim.

The deep-fact fixture again says what the 47-minute limit applies to, using
different wording from the question. A test performs actual lexical recall
and verifies that no passage contains 47; the autonomous scenario therefore
really needs an open. The part-payload acceptance test now requires a body,
and a mutation test proves `not_found` cannot satisfy it. Existing source,
shared-space, historical, budget and navigation tests remain; obsolete
block-number and extra-match tests were removed with those features.

**Conversation assertion adjustment:** the new protocol requires a whole
open when a second part is needed, while the inherited autonomous deep-fact
case prohibited any whole open. Its actual trace first chose a part on its
own, then opened whole and answered correctly. The old assertion rejected
that prescribed fallback. The case now uses `part_first`: a successful part
open must precede any whole fallback. Whole-only, whole-first and a first
call mixing a part with the whole ref fail. A failing-first scorer regression
pins this distinction; the explicit user-requested `part_only` case remains
strict. The same saved traces were rescored, not rerun until a model passed.
No product code, prompt, question, source position or frozen measurement
policy changed after observing this conversation result.

## Frozen synthetic measurement, once, switch off/on

Fixtures and policies are unchanged from freeze **c9f1046**. SHA-256:
`d559a8663cc57fece47ba1ffaafe42391db3decd1d838cefb793a05d4f2266a0`.
The eight known cases and six dense fictional cases were run together once
with the actual parts setting off/on in the same build. Ranked refs agree.
No model, embedding, judge or policy tuning was used. Evidence is only an
oracle stopping rule; it never chooses a source or offset.

| Policy | Switch | Evidence | Mean body | Mean metadata | Mean full JSON | Mean opens |
|---|---|---:|---:|---:|---:|---:|
| Recall only | Off | 9/14 | 7,313.43 | 1,917.21 | 9,420.57 | 0 |
| Recall only | On | 9/14 | 7,313.43 | 2,122.64 | 9,626.00 | 0 |
| Missing → one | Off | 14/14 | 10,690.64 | 2,018.36 | 12,944.36 | 0.357 |
| Missing → one | On | 12/14 | 9,127.29 | 2,252.86 | 11,597.93 | 0.357 |
| Follow after | Off | 14/14 | 10,690.64 | 2,018.36 | 12,944.36 | 0.357 |
| Follow after | On | 13/14 | 10,391.64 | 2,380.50 | 13,006.64 | 0.571 |

Recall metadata with parts on fell from the first rework's 2,705.8 to 2,122.6
characters per question. Recall body text now has exactly the same aggregate
size off/on in this lexical set. The known-case misses remain: one part is
insufficient for spread facts, and forward-only reading cannot recover facts
behind its starting part. The frozen policy deliberately does not adopt the
new assistant instruction to open whole before a second part.

All six dense cases already have their evidence in recall, so all policies
make zero opens: mean full JSON is 9,558.33 off and 9,792.33 on. These cases
do not prove dense-body navigation coverage. Across the eight known cases,
one-open coverage is 8/8 off versus 6/8 on; forward coverage is 8/8 versus 7/8.
The results still do not establish equal-coverage total text savings.

Counts use literal body/passage characters and Unicode JSON with Python's
default separators;
metadata excludes body/passage fields. Escaping and framing mean body plus
metadata need not equal full JSON. Transport wrappers and schemas are excluded.
Exact fictional deliveries are in `eval/dream/results/rug158-second-review-01/`;
the committed numeric snapshot is
[`parts-result-second-review.json`](../../eval/dream/headroom/parts-result-second-review.json).

## Authorized private size measurement, once

The question-free method remains the one frozen at **311ce88**: every current
engram over 6,000 characters, fixed first/middle/last cores, plus a complete
forward walk. No questions or positions were selected from source content.
The runner verifies that whole payloads are identical with the switch off/on,
then measures parts with it on. All 21 eligible engrams were included.

This replays actual open shaping with an in-memory authorized reader; there
is no database load. Links are empty because the export lacks link edges,
making whole metadata a lower bound. Only aggregates leave the authorized
private directory; source text, identifiers, per-source rows and digests stay
there. The repeated-header field is metadata under the unchanged accounting.

| Read | Mean body | Mean metadata | Mean full JSON | Median JSON | Max JSON | Mean opens |
|---|---:|---:|---:|---:|---:|---:|
| Whole, off/on identical | 21,738.38 | 263.90 | 22,401.38 | 15,621 | 84,788 | 1 |
| First part | 5,500.00 | 393.10 | 6,001.67 | 5,993 | 6,091 | 1 |
| Middle part | 5,942.67 | 499.48 | 6,562.86 | 6,569 | 6,711 | 1 |
| Last part | 5,428.95 | 452.90 | 5,996.76 | 5,984 | 6,177 | 1 |
| Complete walk | 25,298.76 | 2,357.62 | 28,166.14 | 19,612 | 109,255 | 4.952 |

Totals (body / metadata / JSON / opens): whole **456,506 / 5,542 / 470,429 /
21**; first **115,500 / 8,255 / 126,035 / 21**; middle **124,796 / 10,489 /
137,820 / 21**; last **114,008 / 9,511 / 125,932 / 21**; complete walk
**531,274 / 49,510 / 591,489 / 104**. Walk opens have median 4 and maximum 17.

Individual parts are substantially smaller. Reading everything through parts
costs more text than one whole open. This measures delivery size, not whether
an assistant selects sufficient evidence to answer the owner's questions.

## Validation and handoff

- First regression run: **15 failed, 1 passed**, before fixes, covering the
  second review's product failures. The separate deep-fact subject test also
  failed before its fixture repair.
- After fixes: **256 passed in 30.71s** across part, recall, search, usage,
  protocol and measurement tests. The final focused second-review suite,
  including persisted fractional weights and historical outline refs:
  **20 passed in 11.12s**.
- `JUST_DOTENV_LOAD=false just lint`: passed, 415 formatted files.
- Initial whole suite: **4,139 passed, 7 skipped in 418.42s**, using
  `JUST_DOTENV_LOAD=false just test-py -q --tb=short`.
- Four long-engram conversations ran with `REEF_SEARCH_PARTS=true`:
  **3 pass, 1 fail under the old assertion**, all answers correct. The failure
  was the deep-fact part-then-whole fallback described above. Report:
  `~/.reef-conversations/reports/2026-12-14T17-08-26Z-local.md`.
  Seed cleanup passed. The full 39-case model set was not repeated this pass;
  its prior run is recorded in the first-rework report.
- After the assertion correction, **the same four traces all pass** through
  the opt-in recorded-report test. The scorer/part regression command passed
  **158 tests, 1 skipped in 16.85s**. It uses `just test-py`, not a direct
  scorer invocation. The final whole suite after this test-only change passed:
  **4,140 passed, 8 skipped in 416.64s**, using the same `just test-py` command.
  Final lint and `git diff --check` also passed.
- New-head CI: pending after push. PR #303 stays draft and unmerged.

Every test ran through `just test-py` and its shared-database lock. The synthetic
measurement used only local `reef_dream_c`; private material was not loaded
into any database. No schema, production, web-app, Linear, other-PR or uv.lock
changes. No private questions were read or written. Only the separately
authorized current export was used, under the existing private-output rules.

Do not enable parts broadly on the strength of the fixed-policy coverage
numbers. The default-off switch permits dark deployment and the coordinator's
owner-approved off/on question comparison. No review finding is left unfixed;
the unresolved item is rollout evidence, not step-level usage deduplication.
