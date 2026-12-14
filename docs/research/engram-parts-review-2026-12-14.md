# RUG-158 review rework — PR #303

Historical first rework. The [second-review report](engram-parts-second-review-2026-12-14.md)
supersedes its design and unresolved usage limitation.

## Design

Refs now use `space/path.md#part=1:<16-hex-digest>:start-end`, with absolute
Unicode character offsets and an exclusive end. The digest is the first 16
hexadecimal characters of SHA-256 of the UTF-8 body, computed before parsing.
Markdown parsing supplies context only, so addressing no longer depends on a
parser release; the dependency change and exact pin are removed.

The original **6,000 body-character budget is unchanged**: up to 5,000 core
characters plus 500 context characters per side, chosen as four recall
passages before evaluation. Cores snap backwards to a line within 120
characters when the passage still fits. Detached tables can repeat a header
of at most 500 characters, charged to the before-context allowance.

Default part reads return citation identity, body digest, total characters,
heading path, body and before/after refs. They omit the outline, edit token,
block/range/context bookkeeping, whole ref, tags and links. `outline=true`
adds at most 32 entries and 4,096 JSON characters, first falling back to H2
headings for dense trees. Entries contain heading, level and character range,
not refs; omitted headings are signalled by `outline_truncated`.

Any changed body refuses the old ref and returns the capped current outline,
including unchanged requested paragraphs, moves and duplicates. Historical
reads bind to the historical body's digest. Plain open payloads are unchanged.
Reading the whole engram is required before `write`; `correct` needs only the
exact old text. Parts have no numeric or historical edit token.

Rejected: retaining block.offset addressing or a parser pin; default full
outlines; multiple passage texts; new models/tools; guessing where changed
text moved; tuning the budget, fixtures or policies after seeing results.

## Review findings and changes

1. **Response size:** removed the default outline and unused fields, shortened
   digests, added capped opt-in outlines, and adopted character addressing.
2. **Lost matched text:** sections now carry source positions through
   normalization, merging and splitting. Semantic recall uses the selected
   piece's own start, not a suffix search or first matching repeated tail.
   Regressions cover an approximately 800-character A followed by a
   100-character B, with and without a duplicate tail earlier in the body.
3. **Edit token:** both current and historical part payloads omit `version`.
4. **Heading context:** the recall hit itself carries the passage start's
   heading path, independently of the wider opened core's path.
5. **Acceptance tests:** size checks explicitly pin 5,999/6,000 to whole refs
   and 6,001/20,000/40,000 to part refs. A mutation regression proves disabling
   part shaping makes that acceptance test fail. The deep-fact conversation
   again requires an autonomous part open and forbids whole opening; its
   question does not request an open. The answer sentence now says “Hiervoor
   geldt een bovengrens van 47 minuten”, preserving the fact while avoiding
   repeating every query word in the exact answer sentence.
6. **Parsing cost:** open parses in a thread, computes the digest first,
   caches each authorized source/parse for that call, and accepts at most
   eight part refs. Recall already performs shaping in a thread.
7. **Front matter:** metadata-shaped preambles are distinguished from paired
   horizontal rules containing ordinary Markdown.
8. **Readability:** nearby line starts and bounded repeated table headers
   preserve context without changing the core budget or navigation.
9. **Usage limitation:** repeated parts in one open call share a source read
   and usage record. Separate calls still record separate reads. `Caller`
   contains only principal, writer and session ID; `server._run` supplies the
   transport session ID, and `usage.current_session_id` hashes that ID.
   There is no conversation-step identity. Deduplicating a whole session would
   suppress later meaningful reads; a time window would guess step boundaries.
   Neither is justified by this task. Five separate opens are **not** five
   independent uses in principle; cross-call step deduplication remains
   unresolved and needs an explicit step identity or a separately agreed
   usage policy. No schema or activation-weight change is smuggled in here.

## Frozen deterministic measurement

Fixtures and policies were committed at **c9f1046**, before running the tools.
Fixture SHA-256: `d559a8663cc57fece47ba1ffaafe42391db3decd1d838cefb793a05d4f2266a0`.
The eight prior public questions are unchanged. Six new questions use two
fictional manuals of exactly 24,000 and 80,000 characters, each with 18 H2
and 50 H3 headings, lists, bold text and recurring relay subjects.

Before is RUG-149 whole-engram read hints; after is the reworked parts. Both
use actual lexical recall/open and identical ranked refs. No embeddings,
answering model, judge, priming or spreading. Evidence is only an oracle
stopping rule, never a selector of a hit, offset or suggested part.

- **Recall only:** never open.
- **Missing → one:** when evidence is missing, open the first partial engram
  hit's read-more ref once.
- **Follow after:** same start, then follow read_after until evidence arrives
  or the engram ends. No outline, suggestions or backward navigation.

Means per question across all 14 cases:

| Policy | Condition | Evidence | Body chars | Metadata chars | Full JSON chars | Opens |
|---|---|---:|---:|---:|---:|---:|
| Recall only | Before | 9/14 | 7,313.4 | 1,917.2 | 9,420.6 | 0.000 |
| Recall only | After | 9/14 | 7,313.4 | 2,705.8 | 10,200.8 | 0.000 |
| Missing → one | Before | 14/14 | 10,690.6 | 2,018.4 | 12,944.4 | 0.357 |
| Missing → one | After | 12/14 | 9,135.1 | 2,836.0 | 12,180.6 | 0.357 |
| Follow after | Before | 14/14 | 10,690.6 | 2,018.4 | 12,944.4 | 0.357 |
| Follow after | After | 13/14 | 10,420.9 | 2,963.6 | 13,610.9 | 0.571 |

Body counts literal body/passage characters. Metadata counts JSON with those
two fields removed. Full JSON includes framing and escaping, so these first
two columns do not add exactly to full JSON.
JSON counts use the same compact Unicode serialization in both conditions;
they exclude transport wrappers, tool schemas and model tokens.

All six dense-fixture cases delivered their evidence in recall in both
conditions. Thus all three policies perform zero opens on them: before means
7,435 body / 1,924.3 metadata / 9,558.3 total characters; after means
7,435 / 3,165.3 / 10,789.7. These cases test recall's metadata overhead but
**do not measure part-read savings on dense bodies**. The fixtures were not
changed to force more favorable or more challenging outcomes after this result.

For the eight known cases, recall-only covers 3/8 in both conditions. One
open covers 8/8 before and 6/8 after; following after covers 8/8 and 7/8.
`s0-03` remains uncovered by both part-opening policies; the needed evidence
is behind the starting part and the policy cannot read backwards. The
spread-facts case needs additional forward reading and fails the one-open
policy. The default metadata is smaller per part, but these observed totals
do **not** establish “clearly less text” at equal coverage. Recall metadata
can increase cost when no open is needed.

Exact deliveries and source digests are in the ignored local directory
`eval/dream/results/rug158-review-03/`; the final correctness fixes produced
identical metrics to the first run. The compact snapshot is
[`parts-result-review.json`](../../eval/dream/headroom/parts-result-review.json).
The original 25,815 → 25,648 result used a different,
over-reading policy and is not directly comparable to this table.

## Authorized private corpus: question-free size measurement

The owner subsequently authorized this third set. The method was frozen at
**311ce88**, before reading the corpus or its numbers. It uses no questions,
models or database: the real open shaping code receives an in-memory replay
of current exported metadata and body. Link lists are empty because the
export has no link-edge table, so whole metadata is a lower bound for linked
engrams. A fictional space alias is used. This is a payload-size measurement,
not an access-control, retrieval, answer-coverage or database benchmark.

All **21** current engrams over 6,000 characters were measured. Revisions
were excluded. Part cores have fixed first/middle/last positions; a separate
walk starts at zero and follows read_after to the end. No content chooses
positions. Every text-bearing artifact, per-source metric and identifying
digest remains in the authorized private directory. Only aggregates follow.

| Read | Mean body | Median body | Max body | Mean metadata | Median metadata | Max metadata | Mean full JSON | Median full JSON | Max full JSON | Mean opens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Whole | 21,738.4 | 15,064 | 82,957 | 263.9 | 257 | 348 | 22,401.4 | 15,621 | 84,788 | 1 |
| First part | 5,500 | 5,500 | 5,500 | 393.1 | 383 | 509 | 6,001.7 | 5,993 | 6,091 | 1 |
| Middle part | 6,000 | 6,000 | 6,000 | 499.5 | 492 | 620 | 6,621.3 | 6,612 | 6,742 | 1 |
| Last part | 5,500 | 5,500 | 5,500 | 450.0 | 440 | 589 | 6,066.1 | 6,057 | 6,222 | 1 |
| Complete walk | 25,659.3 | 17,628 | 98,957 | 2,341.5 | 1,669 | 8,614 | 28,516.9 | 19,762 | 109,662 | 4.952 |

Totals (body / metadata / full JSON / opens): whole **456,506 / 5,542 /
470,429 / 21**; first **115,500 / 8,255 / 126,035 / 21**; middle **126,000 /
10,489 / 139,048 / 21**; last **115,500 / 9,449 / 127,389 / 21**; walk
**538,846 / 49,171 / 598,855 / 104**. Walk opens have median 4 and maximum 17.

An individual selected part is substantially smaller here, with metadata
at most 620 characters in every sampled individual part. Reading everything
through parts costs more than one whole open. These numbers support bounded
individual reads, not a claim that assistants choose sufficient parts or
that partial reading always saves text at equal answer coverage.

## Validation

Before fixes, `just test-py tests/test_parts_review.py -q` produced **8
failures**, demonstrating response/ref size, merged/repeated passage loss,
current/historical edit-token leakage, repeated synchronous parses,
front-matter masking and absent table context. Two additional tests then
failed for the weakened size assertion and the deep-fact scenario's missing
open requirement. Two further regressions reproduced heading-only text being
masked as front matter and heading-only semantic pieces pointing to offset
zero; both were fixed after their failing runs. The final targeted command
`JUST_DOTENV_LOAD=false just test-py tests/test_parts_review.py tests/test_recall_long_eval.py tests/test_sections.py -q --tb=short`
passed **44 tests in 19.24s**, including the fictional-data check for the
private size runner. The final measurement includes these fixes and keeps
the frozen fixtures, rules and budget unchanged.

Targeted validation after fixes: **259 passed in 29.40s** with
`JUST_DOTENV_LOAD=false just test-py tests/test_parts_review.py tests/test_engram_parts.py tests/test_recall_completeness.py tests/test_recall_long_eval.py tests/test_method_find.py tests/test_protocol.py tests/test_conversations_scoring.py -q --tb=short`.

Full local conversations were run once with
`REEF_PART_CONVERSATIONS=1 JUST_DOTENV_LOAD=false just test-py tests/test_parts_local_conversations.py -q --tb=short`:
**32 pass, 1 review, 5 skipped, 1 fail** across 39 scenarios. All four
long-engram cases passed, including autonomous deep-fact part selection and
the explicit part-only case; neither opened the whole engram. The no-open
control used recall alone. The failed `file-hidden-engram` case successfully
changed the weekday but retained the old weekday in a historical parenthesis,
failing the strict absence assertion. That assertion remains unchanged.
`not-in-memory` requires human review; five file-service cases were skipped.
The runner verified seeded-engram cleanup. The report is
`~/.reef-conversations/reports/2026-12-14T16-17-14Z-local.md`.

`JUST_DOTENV_LOAD=false just lint`: **passed**, 414 files formatted.
`JUST_DOTENV_LOAD=false just test-py -q --tb=short`: **4,118 passed,
7 skipped in 431.68 seconds**. New-head CI is pending; this report hands the
draft PR back for CI and independent review, without merging it.
Every test invocation uses `just test-py` and
the repository's shared-database lock. The deterministic runner uses only
local `reef_dream_c`. No `localhost/reef`, production, Linear, private blind
questions, `.env`, keys, `uv.lock` commit, other PR changes or merge.

## What I would not ship yet

Do not claim equal-coverage answer savings from the synthetic policies or
answer coverage from the question-free private measurement. The full local
conversation set has one strict content failure. Cross-call step-level usage
deduplication is unresolved.
The independent review and fresh blind judgment remain necessary; PR #303
stays unmerged.

For the fresh blind run, provide a JSON array with `{id, question, engrams:
[{ref, title, body}], evidence: [{ref, text}]}`. Evidence must be exact,
nonempty source text. Refs use existing fictional personal/household spaces;
duplicate ref definitions must agree. Run the deterministic mode with a fresh
output folder and dedicated local `reef_dream_a`, `_b` or `_c`; see
[`RECALL-LONG.md`](../../eval/dream/headroom/RECALL-LONG.md). The implementer
read only the separately authorized owner's export, never private questions
or other private evaluation material.
