# Dreaming

**Status:**

- **Journal, undo and checks:** built 4 December 2026 (RUG-26, RUG-27,
  PR #225). In production, but nothing writes to them: no dream runs.
- **Job 1, bring time up to date:** built 5 December, reworked 7 December
  (RUG-28, PRs #228, #231). **Parked** on 8 December 2026: measured, missed
  its bars, made no answer better (PR #232). `REEF_DREAM_TIME` stays off.
- **Job 2, resolve contradictions:** **parked before it was built** on
  8 December 2026: its questions showed too little room to improve
  (PRs #233, #234).
- **Jobs 3 to 5** (merge duplicates, organise pages, write what loads
  first): not built. **Frozen** with the rest of RUG-20 (see
  [engine-redesign.md](engine-redesign.md)).

- **Gather:** built dark for RUG-152 on 14 December 2026. Adds sourced
  topic overviews; `REEF_DREAM_GATHER` stays off. Model safety and usefulness
  are measured separately before any enablement decision.

## What it would do for a person

An assistant writes memory in the moment. Some notes go stale ("the roofer
comes on 12 January" after 12 January), some contradict each other, some
duplicate each other. A dream is a background pass that fixes this while
nobody waits, as Anthropic and OpenAI describe it. Every change is
journalled and can be undone, one change or a whole dream, in the web app
("Dream journal") or through the assistant's `undo`.

## How it works

### The journal (`src/reef/dreams.py`, `dream_schema.py`)

| Table | Holds |
|---|---|
| `dreams` | Person, space, phase times, status, allowed kinds, caps, search/use pairs, tokens (input, output, thinking), cost in millionths of a dollar, elapsed ms, requests, attempted note versions, `paused_until`, refusal codes |
| `dream_actions` | Ordered changes, kind `create`, `rewrite`, `link` or `unlink`: engram or link id, revisions and versions before and after, source ids, link status before and after |

Rows hold ids and versions, never text; the text is in `revisions`. A
header is visible to its person only. A member sees actions only in their
spaces.

### Apply and its checks

- A planner reads memory only through `DreamReader`, bound to one owned
  space. `apply` requires the recorded reads and journals them.
- A dream transaction sets `app.dream_id` and `app.dream_space_id`; row
  security limits it to that space; a trigger stamps revisions with
  channel `dream`.
- `apply` runs each rewrite in its own savepoint. Checks:
  - **Facts:** `dreams.missing_facts` refuses a rewrite that drops a number,
    date, name, code, planning or negation word, or tag.
  - **Scope:** every source must be in the destination's space.
  - **People win:** a target whose version changed since the read is left
    alone.
  - **Caps:** `REEF_DREAM_MAX_ACTIONS` (200) per space; below 200
    search/use pairs (`dreams._pairs`), at most `REEF_DREAM_SMALL_CAP` (10)
    rewrites.
- After the embedding worker has re-embedded every changed engram, a
  `check_dream` job reruns the structural checks and undoes the dream on
  failure (`late_check`, `after_embedding`).

### Undo

- `dreams.undo_actions` walks backwards, checks versions, and skips (and
  records why) a change that a person edited afterwards.
- A rewrite is undone by a new revision restoring body, title, tags and
  path. History keeps the original, the dream's and the undo's revisions.
- A link the dream created is deleted on undo; a link it retired is set
  active again (PR #232).
- Web: `frontend/src/views/DreamJournal.tsx`. Assistant: `undo` with
  `dream` and optional `action`, then a single-use `confirm` token after
  the person's yes. `catch_up` lists recent dreams with counts per space
  and kind.

### Job 1: bring time up to date

Job `dream_time` (`dream_time_job.run_person`, `run_space`), queued
`REEF_DREAM_DELAY_SECONDS` (3,600) after the person's activity.

1. **Select** (`dream_time.select_clauses`): every span with a past
   calendar date, in Dutch or English. Excluded: replaced notes, stored
   files, day/month-dated paths, everything under or before a recap
   heading, spans that already carry a label, spans dated on or before
   the note's own date without plan wording, code, tables, HTML and front
   matter (parsed with `markdown-it-py`).
   Checked Markdown tasks are also excluded: the box explicitly marks
   completion in either language. Titles never decide eligibility; the first
   RUG-144 revision's title/body vocabulary rules were removed after review.
2. **Evidence** (`outcome_evidence`): main's existing same-space policy,
   restored in the narrowed RUG-144 PR. At most two 400-character excerpts
   per span; completion wording without future wording, a date on/after the
   event and two shared content words are required. Files and dated paths
   are excluded. Later target blocks may supply own-engram evidence.
3. **Ask the model** (`dream_model.GeminiDreamModel`): one note per
   request, likeliest plans first, at most `REEF_DREAM_MAX_REQUESTS` (60)
   per space dream. The model answers per span with a status only:
   `planned`, `expired`, or `happened` with a record id and an outcome
   copied word for word.
4. **Code writes the label** (`dream_time_output.validate_output`): after
   the dated sentence, in the note's language, e.g. "(planned; outcome not
   recorded here)", "(gepland; uitkomst hier niet vastgelegd)",
   "(expired)", "(planned; outcome: …, see [[note]])". Nothing is removed.
   An outcome with a negation or hedge before it is refused.
5. **Apply** through the checks above. Each refusal is stored as
   `engram id:version:clause:code:check`, never text.

**Model and money:** Gemini 4 Hydrogen (`gemini-4-hydrogen`) on the
Gemini Developer API, paid tier, global processing. Thinking cannot be
turned off; `REEF_DREAM_THINKING` selects `LOW` (default) or `HIGH`, and
thoughts count as output. Each request
reserves its cost first. A spent quota, a free-tier key or an unreachable
service stops the dream for all the person's spaces and pauses dreaming
(1 h, 24 h, 15 min; PR #230). Each space that may dream gets an equal
share of the daily cap.

## Switches and limits

A job sends text out only when its job switch, the master switch, the
outside-model switch and space consent are all on. The server switches default
off.

| Switch | Default | Where |
|---|---|---|
| `REEF_DREAM_ENABLED` | off | App and worker |
| `REEF_DREAM_TIME` | off | App and worker |
| `REEF_DREAM_GATHER` | off | App and worker |
| `REEF_DREAM_OUTSIDE_MODEL` | off | App and worker |
| "Allow outside AI" (`spaces.allow_outside_model`) | off | Per space, owner only; reset on ownership change |

| Limit | Default |
|---|---|
| `REEF_DREAM_GEMINI_API_KEY` | worker only; not in the settings object |
| `REEF_DREAM_MODEL` | `gemini-4-hydrogen` |
| `REEF_DREAM_THINKING` | `LOW` (`LOW` or `HIGH`) |
| `REEF_DREAM_COST_CAP_USD` | 1 per space dream |
| `REEF_DREAM_DAILY_COST_CAP_USD` | 1 per person per UTC day |
| `REEF_DREAM_INPUT_USD_PER_MILLION` / `_OUTPUT_` | 1.50 / 7.50 |
| `REEF_DREAM_MAX_OUTPUT_TOKENS` | 4,096 (thinking included) |
| `REEF_DREAM_TIMEOUT_SECONDS` / `_RETRIES` | 30 / 2 |
| `REEF_DREAM_MAX_ACTIONS` | 200 |
| `REEF_DREAM_MAX_REQUESTS` | 60 |
| `REEF_DREAM_SMALL_CAP` | 10 |
| `REEF_DREAM_GATHER_SMALL_CAP` | 21 |
| `REEF_DREAM_DELAY_SECONDS` | 3,600 |
| `REEF_DREAM_EVAL_TODAY` | read only by `scripts/eval/dream_run.py` |

With `REEF_DREAM_ENABLED` off, `apply` does nothing and existing dreams
stay readable and undoable.

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 17 Nov 2026 | A dream acts; it does not propose. No review queue | Wouter | Safety from gates and undo, not approval |
| 17 Nov 2026 | Only the owner's dream writes into a shared space | Wouter | |
| 28 Nov 2026 | A dream can be undone in the web app and through the assistant, with a yes | Wouter | |
| 3 Dec 2026 | A dream may **rewrite** notes, not only add beside them; it may not drop a fact; people's later edits win | Wouter | Adding beside a stale note cannot fix it |
| 3 Dec 2026 | A dream works from the engrams, not from conversations | Wouter | Reef never sees a conversation |
| 3 Dec 2026 | An outside model, behind the deployment's and the space's switch | Wouter | Extends "only scans may leave Reef" |
| 3 Dec 2026 | A dream may mark a merged engram as replaced; any writer may undo in a shared space | Wouter | |
| 3 Dec 2026 | Gates: found in the first five, found first, and a facts check | Wouter | Settles open points 10 and 11 |
| 4 Dec 2026 | Google (Gemini API, paid tier) replaces Anthropic | Wouter | |
| 4 Dec 2026 | B9: undo restores exact state and keeps all history | Wouter (PR #229) | Deleting history to pass would break revertibility |
| 4 Dec 2026 | Ruling 5: replaced notes are history | Wouter | |
| 5 Dec 2026 | Gemini 4 Hydrogen through the Developer API; Vertex EU path removed | Wouter | |
| 7 Dec 2026 | The model decides, code writes the labels | Wouter (PR #231) | The first real run (below) |
| 8 Dec 2026 | Park job 1 | Wouter | Bars missed, no answer gain |
| 8 Dec 2026 | Ruling 6: contradiction questions are asked naturally | Wouter | The first questions leaked the answer |
| 8 Dec 2026 | Park job 2 before building | Wouter | Too little headroom |

## Measurements

The bars are in [`eval/dream/ACCEPTANCE.md`](../../eval/dream/ACCEPTANCE.md):
B1 repair at least 80%, B2 correct at least 95% (judged by a model from
another provider), B3 no change to clean notes, B4 all 1,279 facts kept,
B6 answers to the job's questions go up.

**Job 1, offline inputs, 13 December 2026 (cleaned RUG-144 PR #289)**:
43/45 defects reachable, 210 spans across 97 engrams, including 67 healthy
engrams and 36/125 protected clauses. The existing held-out check selects
7/10 records and reaches 10/10 plans. Evidence is restored to main; estimated
sweep tokens are 190,275 and cost $0.664865 at 633 thinking tokens/request.
The coordinator's blind scoring of the accepted checklist selection found
33/40 stale engrams (same as main) and nine healthy engrams (main: ten).
The evidence proposal moves to a separate dependent PR and model-comparison
arm; it is not established by these selection results. Dreaming stays off.
See the [scope, observations and commands](../eval/2026-12-13-dream-inputs.md).

**Job 1, first real run, 7 December 2026:** fixed 6 of 45 stale
statements, refused 26, changed one clean note, and spent US$0.93 on one
space, leaving nothing for the other under the US$1 daily cap. Causes and
the rework are in the dreaming design, "Changed on 7 December 2026".

**Job 1, after the rework, 8 December 2026** (eval world, Codex
`gpt-6.2-sol` as independent judge and answerer):

| Line | Result | Bar |
|---|---|---|
| B1 repair | 64% | 80% |
| B2 judged correct | 50% | 95% |
| B3 clean notes changed | 22 | 0 |
| B6 time questions right | 18 of 18 before, 18 of 18 after | must rise |
| Cost | US$0.55 | |

**Job 2, headroom check without a dream** (PR #233): the answerer read
Reef's first five recall results ("before"), then only the notes with the
correct fact ("oracle").

| Question set | Before | Oracle | Headroom (wrong before, right with oracle) | Target |
|---|---|---|---|---|
| First wording | 18 of 20 | 17 of 20 | | |
| Natural wording (ruling 6) | 15 of 20 | 19 of 20 | 4 | 6 |

The six pairs that cannot be decided gave no room: recall returned both
notes every time. A "conflicts with" mark kept only as a link never
reaches the answerer, which sees only note text.

## Known limits and open work

- **Replay** (60% recent, 20% surprising, 20% random) was not built; job 1
  picks its own notes.
- **Search replay** in the gate (B5) and the ten-dream drift test (B8)
  were never measured.
- The facts check is conservative: valid paraphrases may be refused, and
  it does not check meaning.
- A shared space with an inactive owner gets no dreaming (RUG-41, frozen).
- The key's billing status cannot be checked from the key; check billing
  by hand before switching on.
- Whether to go on with jobs 3 to 5 is open; the freeze rule says: check
  that their questions fail without the job first.

## Where docs and code disagree

- [`memory-engine.md`](../specs/memory-engine.md) section 3.3 says the
  model returns each clause unchanged, planned (with a planning phrase) or
  happened, and may rewrite selected spans. Since PR #231 the model
  returns only a status (`planned`, `expired`, `happened`) and code writes
  a fixed label (`dream_time_output.STATUSES`). The design's "Changed on
  7 December" section and the runbook match the code.
- `memory-engine.md` section 3.5 says "the jobs below remain planned", and
  the build-order table leaves RUG-26 to RUG-28 without a state. RUG-26,
  27 and 28 are Done; jobs 1 and 2 are parked; the rest is frozen.
- `memory-engine.md` open point 2 says a dream makes "additions only". The
  3 December decision lets a dream rewrite.
- The dreaming design says `catch_up` gives "counts and titles". The code
  gives counts per space and kind, without titles (`dreams.journal`), as
  `memory-engine.md` says.
- Older candidate reports retain their historical counts. The current
  README and runbook use the 13 December deterministic input measurement.

## Links

- Specs: [`2026-12-03-dreaming-design.md`](../specs/2026-12-03-dreaming-design.md)
  (current, with the 7 and 8 December sections),
  [`memory-engine.md`](../specs/memory-engine.md) sections 3.3 to 3.5.
- Eval: [`eval/dream/README.md`](../../eval/dream/README.md),
  [`ACCEPTANCE.md`](../../eval/dream/ACCEPTANCE.md),
  [`RULINGS.md`](../../eval/dream/RULINGS.md),
  [`build-notes.md`](../../eval/dream/build-notes.md).
- Reports: [`docs/eval/2026-12-04-dream-time-candidates.md`](../eval/2026-12-04-dream-time-candidates.md),
  [`2026-12-04-dream-time-review.md`](../eval/2026-12-04-dream-time-review.md),
  [`2026-12-04-dream-gemini.md`](../eval/2026-12-04-dream-gemini.md).
- Runbook: "Bringing old plans up to date (RUG-28)".
- PRs: #222, #225–#234. Tickets: RUG-26, RUG-27, RUG-28.

## Gather (built dark)

Gather adds an overview when at least three engrams in one space contain
complementary facts about one topic. The time job remains parked. Gather has its
own `REEF_DREAM_GATHER=0` switch; enable/outside-model switches, owner consent,
recorded-use delay, action limits, daily spend, journal and undo still apply.
Nothing is enabled by this change.

The [design](../specs/2026-12-14-dream-gather.md) fixes the revised rules before
measurement. Existing current section vectors propose groups from body content:
at most 2,000 sections, 128 seeds, cosine similarity at least 0.80, 3–10 sources.
Near-identical member sets collapse at Jaccard overlap 0.60. Each group sends at
most 60,000 body characters; at most eight total writer/checker attempts run per
space. Each valid proposal needs one writer and one quote-only faithfulness check,
so at most four can complete both without retries. These
limits bound work; they do not prove identity. Missing vectors, weak similarity,
section boundaries and caps can hide topics. Only owner-only, single-member
spaces qualify; current authors must also agree.

Each topic is planned, checked and applied independently. A decline, invalid
proposal or source race is remembered with that topic's source versions. A cap
skips a topic without claiming it. A service error fails the run, preserving
other topics already committed. The gather small-memory cap is 21 actions,
allowing creation or renewal from ten sources; time keeps its cap of ten.

The writer sees only path, title and body, with today separately marked as
context. Code requires body quotes of at least 20 non-whitespace characters,
checks versions, and adds same-space wiki links. Each statement is at most 500
characters; the full overview is at most 6,000. Web addresses must occur in the
quoted evidence. A separate model request classifies the title and each statement
against only its quoted evidence. Any unsupported or uncertain claim declines
the whole proposal; malformed verdicts and failed calls cannot authorise a write.
This adds one request per valid proposal under the existing caps. Its same-provider
false positives remain possible: the eval independently audits entailment,
look-alikes, chronology, contradictions and usefulness. No source is rewritten,
and no overview uses `replaces` or receives a special ranking boost.

The separate `gather_provenance` table stores generated versions, source
versions and revision ids, and every statement's quote and source. Reads compare
source versions without reading source bodies. A source change, deletion or lost
access makes the overview stale immediately. Assistant paths withhold its claims;
web and exports carry a notice. Plain search puts it behind matching sources,
or last when none match, without adding non-matching sources.

Recall keeps the ordinary results exactly as without overviews. One search uses
two candidate populations, one query embedding and at most one rerank request.
It appends at most one current overview only if normal ranking places it in the
first five, with at most 1,500 passage characters. `limit` counts ordinary hits.
With no overviews, read paths add at most one indexed existence probe. When
spreading is on, that probe covers all readable spaces: generated edges elsewhere
must not consume the shared neighbourhood cap. Otherwise it covers searched spaces.

Only an untouched generated overview may be renewed. Fewer than three remaining
sources leave it stale and counted. A person's edit removes current attribution;
deletion or undo retains a topic tombstone, preventing recreation. There is no
self-service reset; ask a maintainer to review suppression. Other dream jobs
exclude every engram with gather history, including one a person later edited.

The migration creates a separate space-secured table without altering engrams
or revisions. It does not exclusively lock those hot tables. Its reverse removes
attribution and suppression history but keeps text. Keep dreaming off during a
rollback. Old code remains compatible with the new schema.
