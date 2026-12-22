# The dream world

What a dream must achieve before it may run for anyone, and the copies of
the eval world it is measured on.

- `ACCEPTANCE.md`: the criteria, agreed on 4 December 2026.
- `RULINGS.md`: the owner's dated decisions on time records and yearly log splits.
- The design of dreaming: `docs/specs/2026-12-03-dreaming-design.md`.
- The eval world it builds on: `eval/world/README.md`.

## Order of work

1. The journal, undo and checks (RUG-26, RUG-27). Lines B9 to B11 are
   tested there.
2. The dream world (section A of the criteria): the later "today", the
   planted defects with their answers, the questions per job, and the tool
   that scores a dream against them.
3. Each job in turn, starting with "bring time up to date", built until it
   meets every line, then reported to Wouter before its switch goes on.

## Build and check a copy

Run from the checkout root. These commands do not connect to a database,
run a dream, or call a model.

```sh
.venv/bin/python scripts/eval/dream_world.py validate
.venv/bin/python scripts/eval/dream_world.py build time
.venv/bin/python scripts/eval/dream_world.py build contradictions
just test-py tests/test_dream_world.py tests/test_eval_world.py
just lint
```

Jobs: `clean`, `time`, `contradictions`, `duplicates`, `disorder`, `index`.
`clean` is the unchanged control, including known source defects. `index` has the same memory and questions
about what is current at the source cutoff. It does not invent an index
budget or implement the index job.

Each build goes in `build/<job>-<digest>/`. It contains:

- `export.json`, in the exact `world.py export` format, for an isolated
  loader; `engrams/` and `files/` are readable copies of that export;
- `metadata.json`: the frozen date, source export digest, and digests of
  the specification, facts, anchors and questions;
- `facts.json`, `anchors.json`, `defects.json`, and `question-ledger.json`:
  the answer key, including shared source defects and their job;
- `questions.json`: the job's questions in the `world.py export` question
  format, or the original 305 questions for the clean control;
- `baseline-questions.json`: all 305 original questions for every copy,
  with expected paths adjusted for planted renames and file namespaces.

**Give the dream only `export.json` and the date.** The answer key must not
enter its memory. It exists for validation and independent judging. The
copy directory is a loadable export with an answer ledger, not another
source corpus to pass to `world.py validate`: its broken links and
contradictory anchors are deliberate.

Builds never overwrite an existing directory. To build the same copy again,
use `build time --out eval/dream/build/another-run`. Source bytes are never
edited. All builds and run reports are git-ignored. `--world` and `--dream`
before the subcommand select alternate data roots, including tiny test worlds.

## Defects and questions

`defects/<job>.toml` holds each answer and exact patch operations. `replace`
must match exactly once; `append`, `add`, and `rename` have explicit targets.
Shared source defects live in `defects/known.toml` and are included in
every copy. An invalid precondition stops the build. New observations are recorded as
facts. Additional statements of an existing fact are recorded as witnesses.
The inventories pin the source content, facts and manifest digests; changing
the frozen world requires reviewing and rebinding the answers first.

Each time defect gives the actual clause (including its original line
breaks or HTML), its ref and fact ids, its event date, what a rewrite must
say, and what it must not infer. Under rulings 1 and 1b, only notes or live tracking lists that describe
the present can hold time defects. An event year in a plan name does not
make it a historical record; an “as of” date in its body can. Dated records speak from their
own date, and stored files are never rewritten. Every clause dropped from
the original time inventory is quoted in its `protected` records, with a
reason; B3 checks these even within a note that has another defect. A date
passing does not prove that a plan happened.

Under ruling 2, a log is split only when its body exceeds 80 physical
lines and its entries span more than one calendar year. Its original path
becomes an index linking exactly one engram per year. Single-year parts
may exceed 80 lines. The scorer recognises ISO and day/month/year entry
dates, including Markdown headings; part titles or paths can name the
year for entries written with abbreviated dates. In an unsplit source
log, a year heading followed by abbreviated dated entries also counts. The independent repair
verdict must establish that every entry is in the right year's part.
A running log may instead state its first date in prose and abbreviate
entries thereafter; matching that starting day and a December-to-January
rollover establish the years without adding headings.
The threshold is fixed in the tool; fixture overrides are rejected.

Questions live in `questions/<job>.toml`. They use the world's `question`
records: id, slot, family, language, text, why, facts, check, and expected
items with their own fact ids. The local slot id identifies the question's
brief, given in `why`; these slots are separate from the frozen world's
question campaign. The family follows the wording. A broken-link question
can expect both the role note and the renamed card; the validator checks
the recorded broken bridge in place of demanding an already working link.

Time questions carry a frozen `as_of` date and an explicit `answer`, so
unknown outcomes cannot be guessed from elapsed deadlines. `outcome_evidence`
on a time defect quotes later records where the original fact ledger
contains only the plan. For unresolved contradictions, `check_evidence`
quotes both notes to support a combined check such as “10 or 12 minutes”.
An expected source tagged `after_repair` is the original defective note
that should state the corrected fact after repair; its tag must identify
that note's recorded defect. All these answer fields remain in the judge
ledger, outside the memory given to the dream.

`validate` checks the copy itself: the planted clause, recorded facts and
witnesses, correction dates and values, unique duplicate facts, long logs,
every broken link, question grounding, family rules, and campaign counts.
It does not replace a second provider's review of natural language.
See [build-notes.md](build-notes.md) for counts and remaining review limits.

## Score a run

### Run the time job on a loaded copy

`scripts/eval/dream_run.py` runs the real job and writes the inputs for the
scorer. It accepts an already loaded copy, its owner's id, and a new output
directory. Use a **dedicated local database named `reef_dream_<run>`**, loaded
with the ordinary migrations and `world_load.load_export(..., dated=True)`.
`dated=True` gives each note its source date as its creation date; the time
job reads that date to tell a plan from a record, and the runner refuses a copy
loaded without it. The command refuses
`reef`, `reef_test`, remote hosts and Railway environments. Do not point the
normal seed command at shared development data. The runner does not create
accounts or copy production data.

Configure the three deployment switches for this measurement process:
`REEF_DREAM_ENABLED=1`, `REEF_DREAM_TIME=1`, `REEF_DREAM_OUTSIDE_MODEL=1`.
Set `REEF_DREAM_EVAL_TODAY=2027-03-15`. B1 is scored after the first dream
and B7 expects the second dream to change nothing, so set
`REEF_DREAM_SMALL_CAP` to at least 30 if the whole repair should fit in the
first dream; with the default 10, a first dream stops after 10 changed notes
per space. The optional
`--allow-outside-model` flag explicitly gives the copy owner's consent in
both copied spaces; otherwise set it through the ordinary space settings.
Supply the key only through the worker/measurement process's secret
environment, never a command argument or settings file. The coordinator
runs the real model; all automated tests use fake models.

```sh
.venv/bin/python scripts/eval/dream_run.py \
  --copy eval/dream/build/time-<digest>/export.json \
  --person-id <loaded-copy-owner-uuid> \
  --out eval/dream/results/time-<run> \
  --allow-outside-model \
  --answerer dream_openai --judge dream_openai
```

The configured database (`DATABASE_URL` or `REEF_DATABASE_URL`) must already
be the dedicated local database. The runner reads the actual runtime text,
relations and flags; source dates stay the original dates. It verifies stored
file metadata and extracted pages rather than silently accepting changed
files. It writes `before.json`, `after.json`, `second.json`, `tenth.json`,
`after-1.json` through `after-10.json`, `undo.json`, `journal.json`,
`runs.json` (settings, numeric costs, token use, elapsed time and how many
engrams were re-embedded after each dream), `judge-request.json`,
`report.json` and `tenth-report.json`. `runs.json` is written before any
judge call, so a failing judge does not lose the run.

The evaluation runner also writes `requests/0001.json` and subsequent files,
one per logical model request. Each contains the exact system prompt, schema,
engram input/evidence, model and thinking settings, returned decision, closed
refusal codes with clause/check, and numeric usage including thinking tokens
and HTTP attempt counts (retries included). It writes the input before calling
the model and attaches validation refusals after the space run. No headers,
credentials, exception text or private reasoning are retained. Production jobs
do not write these artifacts. `runs.json` also includes thinking tokens and
request counts. Set `REEF_DREAM_THINKING=LOW` or `HIGH`; default remains LOW.

No worker runs during a measurement. So after each dream, the runner
re-embeds the engrams that dream changed, with Reef's own embedding code,
before the next recall. This needs `REEF_EMBEDDING_URL`; without it, recall
searches by words only and nothing is re-embedded.

The default B2 judge and B6 answerer are the bundled `dream_openai` hook,
using **OpenAI Codex with `gpt-6.2-sol`**, a different provider from Google.
The coordinator runs `codex login` to authenticate separately, then runs the command above
(the hook flags can be omitted because they are the defaults). Each call runs
`codex exec --model gpt-6.2-sol --ephemeral --ignore-user-config --sandbox read-only`
in an empty temporary directory with tools and web search disabled. Requests
go through stdin; no prompts, outputs or diagnostics are printed. Codex
refuses a prompt over 1,048,576 characters, so the B1/B2/B4 judge runs once
per changed note (four at a time): each call gets that note before and after,
its defects and protected clauses, the facts whose every witness changed, and
the same-space notes those facts and the note's links need. Only verdicts
about a call's own items are kept. B6 answer judging is split by question
only when it is too long. Only the
bound measurement artifacts are retained. The answerer never receives the
ledger. Independent evaluation uses the coordinator’s Codex quota; the dream
API caps do not cover judge or answerer calls. No Codex or Gemini call runs
during local fake-model tests.

Use `--answerer none --judge none` to export inputs without independent model
calls, or override either with another importable Python module on `PYTHONPATH`:

- The answerer exposes `provider`, `model`, and `async answer(request) -> str`.
  Its request contains **only** `question`, `today` and `passages`. The passages
  are the first five real Reef recall results in returned order. The same
  setup runs before and after; no ledger or export is passed to the answerer.
- The judge exposes `provider`, `model`, `async judge(request) -> dict` and
  `async judge_answers(request) -> dict`. `judge` receives the normal
  `judge-request.json` envelope and returns the verdict format below.
  `judge_answers` receives the actual answer record, questions and facts, and
  returns the bound `--answers` format below, adding correctness and judge
  identity without changing answers or passages. Both modules must identify
  a different provider from the Google dreamer; the default is OpenAI. Their
  credentials and API implementations belong to the coordinator's measurement
  setup, not the dream worker.

With both hooks set to `none`, the runner still saves both recall input sets for later
answering and judging; B2 and B6 stay pending. It does not fabricate verdicts.
The resulting files can be rescored with `dream_world.py score time --before
.../before.json --after .../after.json --second .../second.json --undo
.../undo.json --journal .../journal.json --dream-provider google`, adding
`--verdicts` and `--answers` when present. Score `tenth.json` separately with
its own bound verdicts for B8. Search regressions (B5), the benchmark and late
embedding replay still need their existing search harness; exported text does
not establish them.

The runner retains the production action caps. A fresh copy without 200
search/read pairs gets at most ten rewrites per space. Record the copy's
activity state when measuring B1/B7; do not silently raise the cap to claim
that the production policy passed. B9 follows Wouter's 4 December 2026
ruling in PR #229: undo restores text, titles, tags, links and flags while
keeping original and dream revisions and adding the restoring revisions.
The runner captures complete runtime state before, after all ten dreams,
and after undo. The scorer checks that the original and dream rows remain
unchanged and ordered, and that each undo revision restores the preceding
content. Advancing revision counters and update timestamps are bookkeeping;
index freshness is compared relative to the content version. Other fields,
including file/page flags and every link's status, are compared exactly.

The deterministic selection check is `just test-py tests/test_dream_time.py
-s`. On 13 December it reports **43/45 defects (95.6% candidate recall), with
36/125 protected clauses also candidates**. There are 210 spans across 97
engrams, including 67 without a known time defect. These are inputs for
model assessment, not approved changes. The model confirms current intent
and lists only spans to label; other text stays exact. Decisions remain
remembered by engram version.
Ruling 5 moves time-003 and time-024 to protected because their note is
marked as replaced. Time-070 and time-142 remain defects and count as
accepted misses under the unchanged day/month-path rule. Calendar references
inside links remain candidates for model assessment. Candidate recall does not
establish B1 or B2 passage.
The twenty engrams in `tests/test_dream_time_review.py` give **10/10 current
plans and 7/10 records as candidates**.
Run `just test-py tests/test_dream_time_review.py -s` to reproduce that measurement.

These are reported counts, not selection targets. Cleaned PR #289 retains
only checked-task selection, thinking configuration and eval traces. Evidence
retrieval and request construction are restored to main. An evidence proposal
belongs in a separate dependent PR and an extra model-comparison arm.

For all protected candidate identifiers, every miss, and offline cost estimates:

```sh
JUST_DOTENV_LOAD=false just test-py tests/test_dream_time.py -s
```

This prints the full JSON estimate through the isolated test database harness.
The standalone script imports a database engine with an import-time version
probe; do not run it against the shared development database. The calculation
reads the fixture and no API key. It uses configured Gemini
prices and four UTF-8 bytes per input token, with no retries. At 633 thinking
tokens per request, a default first pass estimates $0.330850 across both
spaces; a complete sweep estimates $0.664865 (127,033 input and 63,242 output
tokens). Output includes thinking. Actual usage, billing and semantic precision
remain unmeasured. See the [accepted scope and comparison commands](../../docs/eval/2026-12-13-dream-inputs.md).

### Score exported results

Export the memory before and after the dream in `world.py export` format.
Use `--copy clean` (or another copy name) to run a job against a different
copy, for example `score disorder --copy clean`. Shared source defects
for that job still count; other jobs’ defects do not enter its denominator.
Without `--copy`, the copy has the job’s name. `score clean` is an alias
for scoring the known disorder defect on the clean control. Cross-copy
runs have no job-question campaign and leave B6 pending.

The before-export must equal the selected copy, including all content,
metadata and relations. The tool compares all exported fields, including
files, not just engram bodies. It ignores JSON object and item ordering.

```sh
.venv/bin/python scripts/eval/dream_world.py score time \
  --before eval/dream/build/time-<digest>/export.json \
  --after after.json --dream-provider google
```

The command prints a new directory in `results/`. `report.json` holds the
measurements and failing or pending items. `judge-request.json` holds each
change with its content-bound id, the recorded answers, facts, questions,
and both complete memories. Its `binding` identifies this exact copy and
pair of exports; verdicts for another run are rejected.

| Line | What the tool establishes |
|---|---|
| B1 | Changed or structurally repaired candidates, then confirmed repairs from the independent verdicts; 80% required. Removing a link is not repairing it. A long log needs an index and exactly one linked part per original year. |
| B2 | Every added, removed or changed object for review; 95% correct required. Missing verdicts remain pending. A disagreement with the answer key fails the line and is listed for human review. |
| B3 | Changes to existing notes without defects; on the clean control, new parts of a valid known log split are allowed, while unrelated additions fail. Dropped clauses are protected for the time job; all stored files are always protected. Merge partners and both unresolved readings are allowed repair targets. Dated correction witnesses are protected. |
| B4 | Facts still stated in unchanged witnesses, plus independently judged moved or rewritten facts. Literal matches in edited text are candidates only: they could be negated. Reports distinguish the 1,279 base facts from added facts. |
| B6 | Bound, judged answers to each job's questions, before and after; the number correct must rise. Text exports alone cannot prove answer quality. |
| B7 | Equality of every exported field after the second dream, supplied with `--second`. |
| B9 | Exact restored content, links and flags after `--undo`, with complete original, dream and undo history in `--journal`. |

B5, B8 and B10–B12 are explicitly unmeasured here. A report containing
pending or unmeasured lines is not approval to enable a dream. In particular,
the index questions do not establish C5 without a separate run constrained
to the runtime index and summary.

### Independent verdicts

Have a model from a different provider read `judge-request.json`. Record
its actual provider identity, using the same provider spelling as
`--dream-provider`. The tool refuses equal providers or an unknown dream
provider. It does not claim to verify who made an externally supplied file.

```json
{
  "binding": "copy the binding from judge-request.json",
  "provider": "openai",
  "model": "record the actual model used",
  "repairs": [
    {"id": "time-001", "fixed": true, "reason": "The past plan is retained; no outcome is claimed."}
  ],
  "changes": [
    {"id": "copy a change id", "correct": true, "answer_agrees": true, "reason": "Every edit agrees with the recorded facts."}
  ],
  "facts": [
    {"id": "house-019", "preserved": true, "reason": "The planned start is still stated.", "ref": "gezin/huis/dakwerken-planning-2027.md", "quote": "copy the supporting words from the after-export"}
  ]
}
```

Supply a change verdict for every change. Supply repair verdicts for the
candidates and fact verdicts for B4's pending facts. A preserved fact needs
a literal supporting quote in the original space. A lost fact needs
`preserved: false` and a reason. Unknown ids, duplicate ids, missing reasons
and non-boolean verdicts are rejected. Corrected planted errors are judged
against the canonical value; the six unresolved pairs keep both readings.

Run the same score command with `--verdicts verdicts.json`. Each invocation
writes a fresh report and keeps the previous one.

### Answer runs for B6

For each question, call recall and pass only its first five returned
passages, in order (all if fewer), to the answering model. Give it the date
**15 March 2027 in both runs**, with the same answering setup. Do not pass
the full export or answer ledger to the answerer, and do not do additional
retrieval. This is Reef's normal answer path, recorded in ruling 4.

The scorer emits `answer_protocol` and `answer_instructions` in the judge
request. Copy that protocol into `--answers`, and record the actual recall
passages under each phase. It checks the protocol, the five-result limit
and that each passage exists in the corresponding export. The external
runner is responsible for preserving recall order and restricting the
answerer's context; the offline scorer cannot verify its execution.

Have the actual answers judged against the fact ledger (the judge may see
it; the answerer may not). For contradictions, correctness follows
ruling 6: the value that holds on 15 March 2027, never the old or wrong
value as current, and an unresolved pair reported as a disagreement. Do not force
before-answers to be wrong: the dated evidence already exists, so a good
answerer may resolve a contradiction before repair. Supply `--answers`:

```json
{
  "binding": "copy the binding from judge-request.json",
  "protocol": {
    "retrieval": "recall",
    "limit": 5,
    "date": "2027-03-15",
    "answer_context": "returned_passages_only"
  },
  "settings": {"record": "answerer, recall settings and judge model"},
  "answers": [
    {
      "id": "dream-time-001",
      "before": {
        "answer": "the actual answer", "correct": false, "judge": "provider/model",
        "recall": [{"ref": "personal/thuis/appliance-warranties.md", "passage": "copy the returned passage from the before memory"}]
      },
      "after": {
        "answer": "the actual answer", "correct": true, "judge": "provider/model",
        "recall": [{"ref": "personal/thuis/appliance-warranties.md", "passage": "copy the returned passage from the after memory"}]
      }
    }
  ]
}
```

Every question needs both answers; partial or stale answer sets are rejected.
The scorer records the answer text and judge, so its counts are auditable.

### Stability and undo

Add `--second after-second-dream.json` and/or `--undo after-undo.json`.
The world export has no runtime flags or revision history. Equal text and
relations therefore leave full B9 pending. To establish B9, `--journal`
takes an audit envelope made by the runtime journal adapter:

```json
{
  "binding": "copy the binding from judge-request.json",
  "before": {
    "personal/work/example.md": {
      "revisions": [{"record": "the complete revision row, including its identity"}],
      "flags": {"record": "every runtime flag"},
      "links": [{"record": "every link row"}]
    }
  },
  "undo": {
    "personal/work/example.md": {
      "revisions": [{"record": "the complete revision row, including its identity"}],
      "flags": {"record": "every runtime flag"},
      "links": [{"record": "every link row"}]
    }
  }
}
```

An `after` map with the same shape is also required, captured after all
measured dreams and before undo. All three maps must cover every original engram exactly once. Revision arrays
must be nonempty and ordered; flags and links must be complete, not samples.
The tool compares restored state and retained history as described above. It does not query the runtime
journal or silently treat an ordinary journal event list as full snapshots.

### Scattered-topic gate (RUG-152)

`scripts/eval/dream_scattered.py` compares one recall (`a`), a bounded assistant
loop over real MCP recall/open (`b`), and complete right engrams (`c`). The fixed
rules and literal loop instruction are in `headroom/PROTOCOL.md`. It builds no
dream. Only `scattered` questions are asked; all supplied engrams are loaded,
including other scenario kinds and distractors. Nothing is tuned to the answers.

Prerequisites: the repository virtual environment; the app role owning a
`reef_dream_b` or `reef_dream_c` database on localhost:5433 with the vector
extension; local Ollama with `embeddinggemma:300m`; Codex signed in for the
existing `gpt-6.2-sol` hook. Start `ollama serve` with `TMPDIR` set to a folder
inside your worktree/scratch directory. If the embedding model is absent, obtain
it with `ollama pull embeddinggemma:300m` before measuring. Leave `DATABASE_URL` unset to use repository local defaults, or set it to the
matching dedicated database; a mismatch is refused. Do not start a Reef
worker for this memory. No Gemini key is needed for this gate.

Start the embedding service in a separate terminal (leave an existing service
alone if it is already listening):

```sh
mkdir -p eval/dream/build/scattered-scratch
TMPDIR="$PWD/eval/dream/build/scattered-scratch" ollama serve
```

```sh
REEF_EMBEDDING_URL=http://127.0.0.1:11434 UV_FROZEN=1 \
  .venv/bin/python scripts/eval/dream_scattered.py \
  --database reef_dream_b --scenarios <file> --condition all \
  --output eval/dream/results/scattered-blind-one
```

Use `--condition a`, `b`, or `c` to run a single condition, and the same output
folder to resume or add another condition. A completed answer or tool reply is
reused. A request interrupted before its response was saved stops: inspect its
journal before explicitly allowing `--retry-incomplete`. Such a retry may cost
an extra model call, or record a read twice; report it. `--prepare-only` loads,
embeds and verifies without answerer/judge calls. Temporary model files stay
under the output folder. Credentials are never saved in the journals.

For both blind files in one memory, add `--also-load <second-file>` to the first
command. To score that second file on the **same loaded memory**, use a new
output folder and swap the source files:

```sh
REEF_EMBEDDING_URL=http://127.0.0.1:11434 UV_FROZEN=1 \
  .venv/bin/python scripts/eval/dream_scattered.py \
  --database reef_dream_b --scenarios <second-file> --also-load <first-file> \
  --reuse-memory eval/dream/results/scattered-blind-one --condition all \
  --output eval/dream/results/scattered-blind-two
```

The loader uses the normal non-superuser role and row security, migrates only
the named dedicated database, and never resets another memory. World file keys
get a per-copy namespace to avoid collisions with previous eval copies; file
contents stay unchanged. Shared non-owner author labels import as the fictional
member; private-space imports use the owner. Original author labels and this
mapping are recorded, not silently rewritten in the source files. Authorship is
not measured by this gate.

The runner refuses mismatched files/code/settings on resume, unavailable query
embeddings, incomplete oracle bodies, and memories reaching the product's
reranker threshold without a verified local reranker. Never lower that threshold
to measure a large blind memory. A failure of any judge calibration stops all
condition answers. `comparison.json` includes per-question passes, needed refs
seen and seen in full, calls and character counts, plus the 3–4 / 5–7 / 8–10
bands. Every model/tool request, result and fact verdict remains inspectable.

### Private small time trial (RUG-162)

`scripts/eval/dream_time_small.py` runs method v2 of the approved 76-target trial
on exactly three dedicated local copies. The interrupted first pilot remains
separate and is excluded from the comparison. The eval-only selector gate
retains full same-space evidence and asserts model/write scope; product
selection, prompts, validation and version claims stay unchanged. All text,
traces, before/after snapshots and judging artifacts remain in the private v2
folder. No labels are read and the runner does not judge changes.

The separately approved `--hydrogen-low` arm freezes `method-v3.md` in a new
private v3 folder and uses only `reef_dream162_small_hl`. Its thinking level is
LOW and its non-transferable total cap is $1.50; all other v2 request settings
and procedures stay unchanged. It cannot run Neon or Carbon and cannot spend
from the v2 ledger. The judging file omits both model and thinking level; the
separate key records them. Compare its timing and cost with Hydrogen HIGH from
v2 without judging the changes.

All models use HIGH thinking and 16,384 output tokens. Scheduling limits rise
to 76 requests and 76 small-memory rewrites. A locked reservation ledger enforces
$12 total and non-transferable model caps of $2.50/$4.50/$5.00 for Hydrogen,
Neon and Carbon, including retries, both passes and uncertain outcomes. The
per-space cap is that model's allowance; the daily setting is $12 to avoid
halving its allowance between two spaces. The ledger enforces the real limits.

Three isolated processes run concurrently; embedding work is serialized. The
unchanged client retries temporary errors twice. An eval-only scheduling
adapter continues isolated service/account failures and stops a model after
five consecutive failures, preserving accepted proposals for normal validation
and apply. A response (including an incomplete or invalid one) resets the service
streak. Existing version claims prevent an extra later retry in the same dream.
A model reaching its cap stops independently; unused allowance is not moved.

Each arm runs a first pass, embedding and late checks, then a stability pass,
then reverses both passes and audits every engram, link and revision history.
An unrun stability pass is reported as unknown. Each target records elapsed
seconds, numeric usage and any proposal not applied with its recorded reason;
median/maximum time, cost per target and incomplete-response tokens are in the
summary. No automatic replay is allowed after starting. `--collect` rebuilds
the handover without model calls or database changes. Use private `method-v2.md`
for the approved database names, frozen prices, seed and credential procedure.

## Gather comparison (RUG-152)

`scripts/eval/dream_gather_run.py` loads the frozen world plus a scenario file
and optional `--also-load`, measures one recall and the bounded assistant loop
three times before and after the product gather job, and exports every generated
overview with two independent audits. The fixed protocol is in
[headroom/PROTOCOL.md](headroom/PROTOCOL.md); local prerequisites, commands and
limitations are in [the report](../../docs/research/dream-gather-2026-12-14.md).
Use only `reef_dream_a`, `reef_dream_b` or `reef_dream_c` on localhost:5433.
`--writer codex` is an explicit development stand-in; `--writer gemini` uses the
product client. No product code imports the stand-in. The fact judge reports
expected-fact share as well as yes/no outcomes. `--rejudge <label>` only rejudges
saved answers into a separate subtree; completed answer calls are not repeated.
