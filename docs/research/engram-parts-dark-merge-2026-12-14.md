# RUG-158 final dark-merge pass — PR #303

## Off-state parity

`REEF_SEARCH_PARTS` remains **off by default**. With it off, the packaged
protocol is now exactly the `origin/main` blob, and `recall` / `open` register
the original main descriptions and argument schemas. `outline` is absent
from the off-state open schema and validator, rather than accepted and ignored.
The enhanced shells are selected only at server registration when the switch
is on. Restart the server after changing the switch.

The part instructions moved to `src/reef/protocol-parts.md`; `build_instructions`
inserts them only when enabled. Persona assembly is unchanged. The base
`src/reef/protocol.md` has no diff from main.

Regression fixtures under `tests/fixtures/parts-dark/` were captured from
`origin/main` at **5dbe28c767c10baf56df0fac9aba28fefaea54fa**. The protocol is the
exact source blob. Descriptions and schemas came from main's function nodes
through the existing FastMCP shaping, not from this branch's expected output.
Fresh processes with the switch off/on exercise actual MCP `tools/list`.
Off-state description/schema serialization and served protocol are compared
byte for byte; the on-state checks require the part wording and outline field.

The exact search assertion from main was restored:
`hit["passage"] == widened("Abo", body, body.index(TAGGED))`. It passed before
any product fix in this pass. No product difference was found there and no
prefix-only assertion remains.

With parts enabled, legacy engram paths without `.md` retain the plain
`read_more` ref and gain neither a part ref nor part heading metadata. No
unsupported ref is handed to the assistant.

## Short-tail ambiguity

**Yes, it was reproducible.** A synthetic body placed `Common tail.` under
an earlier heading and repeated it after the actual evidence more than
9,000 characters later. When the contextual passage's preceding text could
not be located, the old suffix loop selected the earlier tail and returned
the first 5,000-character part under the wrong heading.

Lexical widening now carries its actual original-source start into payload
shaping, including leading whitespace. Semantic pieces already carry theirs.
Payload shaping no longer tries every passage-line suffix or falls back to
a different snippet. Without coordinates it can locate only the **complete**
passage, literally first, then with the existing normalized locator; if that
fails, the original passage and plain open ref remain. A complete literal
match still permits a mid-word cut in a long paragraph. Repeated complete
text without coordinates can select its first identical occurrence, as the
existing snippet locator does; it cannot substitute a shorter unrelated tail.

The earlier oversized-paragraph unit test fabricated contextual text without
source coordinates. It now runs the real semantic selection and payload
pipeline, retaining assertions that the part starts beyond 10,000 characters,
contains the deep fact and fits the budget. The ambiguity regression separately
requires an unlocatable contextual passage to retain its plain ref.

## Recall cost with parts on

The extra hashing and Markdown context parsing still run for each eligible
long partial hit on every recall. They run in the existing worker-thread
payload shaping, with no cross-call cache. No parsing optimization or new
cache was introduced in this small pass.

The work is limited by input size and result count, **not by a separate CPU
deadline**. New writes default to a 200,000-character engram ceiling, which is
configurable; older rows can predate that limit. Recall defaults to five
results, with `search.max_results` defaulting to 50 and configurable up to 200.
Hashing and source-line indexing are linear in body size. Block parsing costs
depend on Markdown shape; disabling inline parsing does not establish a hard
worst-case latency bound. Running it in a thread does not cap CPU consumption.

The per-line suffix regex loop is gone. Known lexical/semantic coordinates
require no additional locating regex in `_part_payload`. The fallback tries
at most one normalized complete-passage regex after a literal search. Normal
rendered passages are capped at 1,500 characters; raw fallback snippets follow
the existing search headline behavior. The seeker uses possessive repetitions
for whitespace/mark runs, but this is not a general CPU-time guarantee.

A local synthetic microbenchmark ran each operation 30 times per 80,000-character
body, without a model, embedding call or database query in the measured region.
These are elapsed observations on this workstation, not thresholds. Dense here
means **1,229 H2 headings, 1,229 H3 headings, lists and bold text**, deliberately
much denser than typical notes. Many-lines is 40,000 `x` lines.

| Body shape | SHA-256 median ms | Document + heading median ms | Part shaping median / max ms | Unlocatable 1,500-char passage median / max ms |
|---|---:|---:|---:|---:|
| One paragraph | 0.025 | 3.328 | 3.453 / 3.714 | 1.001 / 1.125 |
| Dense headings/lists | 0.033 | 29.359 | 29.358 / 61.410 | 0.988 / 4.981 |
| 40,000 short lines | 0.026 | 152.769 | 152.697 / 162.362 | 0.922 / 0.979 |

Five such long hits would add roughly 17 / 147 / 763 ms of part shaping in
these three workloads, before the existing search and passage work. Fifty
short-line hits could therefore add seconds. Hashing is negligible here;
block parsing dominates. These samples do not certify arbitrary hostile
Markdown or an on-state production latency budget.

Command: `REEF_PART_COST=1 JUST_DOTENV_LOAD=false just test-py tests/test_parts_dark_merge.py -q -s --tb=short`.
The final sample passed **13 tests in 23.55s**. An earlier diagnostic sample
preceded the complete-literal fallback repair; the table uses the final sample.
No budget or reading policy was tuned from these times. This microbenchmark
does not rerun or replace the earlier frozen answer/size measurements.

## Conversations with the switch off

The runner's existing authenticated account probe now also reads part capability
from the **served target protocol**, before the persona separator. It does not
infer a remote server's switch from local environment variables. The report
records `meta.parts`.

`long-engram-deep-fact` and `long-engram-part-only` declare `needs = ["parts"]`.
With parts absent they are skipped before scenario seeding or a model call;
their part-first / part-only assertions remain strict when enabled. The spread
facts and no-open-needed cases remain runnable with either state. Tests cover
both target protocols and skipping before playback. No production run or
model conversation was started in this pass; prior model results remain in
the [second-review report](engram-parts-second-review-2026-12-14.md).

## Validation and handoff

- First new regression run: **7 failed, 3 passed** before product fixes. It
  reproduced off-state text/schema drift, legacy refs, repeated-tail redirection,
  missing lexical coordinates and unsupported conversation capability handling.
  The restored exact main assertion was one of the passing checks.
- After the final fixes, focused schema/deep-source tests: **82 passed,
  1 skipped in 16.59s**. Actual MCP surface and final synthetic cost run:
  **13 passed in 23.55s**.
- `JUST_DOTENV_LOAD=false just lint`: passed, **419 files** formatted.
- `JUST_DOTENV_LOAD=false just test-py -q --tb=short`: **4,152 passed,
  9 skipped in 419.10s**.
- `git diff --check`: passed. New-head CI will be pending after push.

All tests used `just test-py` and its shared database lock. No schema, indexing,
embedding, web-app, private-corpus, production, Linear, other-PR or `uv.lock`
changes. No merge. No new blind questions or private source were accessed.

There is no disagreement with the requested fixes. The allowed skip option
was chosen for the two part-required conversations; their questions and
evidence were not weakened for an off-state run. The switch must remain off
for a dark merge. Broad enablement still needs the owner-approved question
comparison and an on-state latency decision; the previous measurements did
not establish equal-coverage total text savings.
