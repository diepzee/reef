# RUG-146 stage 0 protocol

Fixed before reading the scenario file or any search/answer result:

- Control a tokenises each passage with Unicode `\w+` after case-folding.
  It drops a candidate when its token-set Jaccard similarity to any retained
  higher-ranked passage is at least 0.95. Empty token sets are not duplicates.
  Numbers remain tokens. It retains order and refills to five from the
  product ranking. This rule will not be tuned after results are seen.
- Before uses the product's first five recall results and defaults; no
  keyword-only fallback may be presented as product search.
- Oracle supplies only the labelled right engrams' passages.
- Control b adds only labelled duplicate/version replacement links. It is an
  upper bound for a perfect link-only pass, not an implemented dream job.
- All scenarios are loaded together on top of the frozen eval world.
- Three independent answers per condition, judged on every must-include and
  must-not-include fact. Two of three determines the question's condition result.
- Calibrate the judge on ten wrong, ten vague and ten correct answers before
  scoring conditions. Any calibration error stops measurement.
- A2 needs at least six questions failing before and passing with the oracle.
  Report all questions; do not edit, drop, reorder or tune scenarios.

Owner clarification received with the final file, before any answerer or judge
call: control b links duplicate pairs and old/new pairs only in stale-copy
scenarios. A separate `control_b_scattered` variant also links the scattered
status-change pairs; it does not enter the A2 threshold. The owner added a
missing right engram to s0-16 before measurement; the final file is copied
unchanged, and oracle supplies every labelled engram even when there are six.

## Additional controls: fixed before their measurement

These extend the completed run without changing its scenarios, answers or
verdicts. They use the same loaded memory, answerer, judge, dates and three
repeats. The existing successful judge calibration is retained.

- Control c (open): take the saved original first five recall results in order.
  Call product `open` for their engram references and replace each `passage`
  with that engram's complete `body`, without truncation. Preserve the recall
  metadata. Save the raw open responses too. A file result keeps its original
  passage; report any such results separately. An unavailable engram stops
  the measurement.
- Control d (ten): call the product's `recall` with `limit=10`, all other
  settings unchanged. Supply exactly those results; do not slice a wider
  ranking, rerank, deduplicate or use scenario labels.
- Control e (ten and open): apply precisely control c's opening rule to
  control d's ten results, preserving their order and metadata.
- Temporarily restore the baseline replacement links on the sources changed
  by the earlier link controls, using the original world export (scenario
  engrams were loaded without labelled links). Retrieve inside a transaction
  that rolls back all these temporary changes. Verify fresh default recall
  matches the saved original first five before accepting the new contexts.
  Engram bodies, dates and stored vectors must remain unchanged.
- Record characters for each question and condition as Unicode characters in
  the exact formatted answerer prompt: instruction, fixed data-handling suffix,
  and serialized question/date/passages JSON, including metadata. This excludes
  the CLI's fixed system/schema overhead and is not a token or price estimate.
  Compute the same measure from saved before/oracle inputs without new calls.
- Write new contexts, inputs, outputs and verdicts to a separate results
  folder. Keep the earlier results unchanged. Report majority passes per kind,
  mean/maximum characters, and which of the original eight qualifying questions
  pass each new control. No rules or scoring are tuned after seeing outcomes.

## RUG-149: fixed before variant measurements

The baseline and V1/V2/V3 use the same ranking, default five hits, existing
section vectors, dates, answerer and fact judge. One process-local evaluation
switch selects the variant; normal production calls remain baseline until
the blind comparison chooses a winner. No scenario-dependent rules are used.
No V4 is proposed: these three isolate extra text and opening without another
policy to interpret.

- **Before:** unchanged product recall and answer hook, measured again three
  times on the same memory as the variants.
- **V1:** retain each hit and its original passage. For an engram whose body
  exceeds 1,500 characters, add at most two other section passages, each at
  most 1,500 characters. Use the four closest existing anchors (three sections
  plus room for the aggregate anchor); omit the aggregate and text already
  contained in a supplied passage. Without usable section anchors, rank
  sections by distinct case-folded Unicode question-token overlap, stable in
  document order, and require a positive overlap. Both languages use the same
  rule. Allocate second passages in hit order, then third passages in hit order.
  Extra passage text has a shared **7,500-character** budget: at most twice the
  usual five-times-1,500 baseline text, while giving several hits a chance.
  The absolute passage-text ceiling is **75,000 characters**, the existing
  maximum fifty hits times 1,500; extras use only its remaining room. Files and
  original passages are unchanged. Metadata/JSON overhead is counted separately
  in the measurement. A 40,000-character engram never comes whole in recall.
- **V2:** retain one passage and add body character length, an explicit partial
  flag, and the exact existing `open` call for partial engrams. The protocol
  says to open relevant partial results before declaring a detail absent or
  giving a complete list/comparison that the passages do not establish.
  For each repeat the same answerer model first receives only the question,
  date, these results and that instruction; it returns whether they suffice
  and up to two partial-result references to open. No labels or required facts
  enter this decision. Open only those references, once, in the chosen order;
  replace their passages with complete bodies before the unchanged answer hook.
  There is no second decision round. A maximum of **80,000 opened body
  characters** is allowed; skip a named engram that would exceed the remaining
  budget, record the refusal, and keep its passage. This allows two explicitly
  chosen 40,000-character engrams, but never returns them whole by default.
- **V3:** V1's passages and budgets plus V2's metadata, decision and opening
  rule. Opening removes that result's extra passages to avoid repeating text.
- Short engrams retain one passage; file results and pages remain unchanged.
  Every extra read uses the original caller's row security, and opening is
  restricted to references in that question's actual results.
- Three independent repeats per condition; majority and fact criteria remain
  unchanged. Record final-answer prompt characters and total input characters
  including the opening decision, per repeat and question. Report mean and
  maximum, by kind as well as overall, plus requests and opened characters.
- Extend calibration with six independent fictional long-engram cases: three
  English and three Dutch. The wrong answer substitutes a neighbouring item's
  value for the requested item's value; the correct answer retains the requested
  value. All six wrong answers must fail and all six correct answers must pass.
  The original correct/wrong/vague gate also applies before condition calls.
- Resume only a matching scenario/world/protocol/model/code/settings snapshot.
  Keep completed decisions, answers and verdicts; reuse them without new calls.
  Persist raw inputs and outputs before scoring so a failed judgement can resume
  without repeating successful answers. An ambiguous interrupted call is
  reported and requires an explicit retry flag. No automatic retuning or
  silent retry of completed calls is allowed.

The blind scenarios are not inspected by the implementer. Their file may have
a different number of questions; load it unchanged with the frozen world into
one of the named dedicated local databases, then run one named variant at a
time against that same loaded memory. The owner chooses the default afterwards;
the other variants and evaluation switch must be removed before merge.


## RUG-149: product choice after the blind comparison

The coordinator selected V2 on 13 December 2026. The section above is the
unchanged historical measurement protocol, not an available product switch.
V1/V3 and the switch have been deleted. Current recall always includes the
V2 completeness fields; the runner can compare `before` (the same result
with those fields stripped on the eval side) and `V2`. The frozen opening
prompt and one-decision/two-open/80,000-character rule stay eval-only.
Product wording now defines body length and partial explicitly and calls
out comparisons; no post-choice model measurement was made. New runs must
use new results folders because the code/protocol snapshot has changed.

## RUG-152: scattered-topic gate, fixed before measurement (14 December 2026)

Load the frozen world and every engram in the supplied scenario file together.
Only questions with kind `scattered` are measured, in file order; `--only` may
select ids without dropping their distractors or the other scenarios' engrams.
`--also-load` adds a second file to that same memory without asking its questions.
Original files and labels stay unchanged. Non-owner author labels import as the
single fictional member in `gezin`; imports into private `personal` use the
owner, without granting another identity private access. Preserve original
labels and this mapping in artifacts. This gate does not measure authorship.

Three independent answers per question, using `gpt-6.2-sol` and the existing,
unchanged yes/no fact judge. No criterion or result is a tuning target.

- **a, one recall:** one default product recall with the exact question, five
  results, all accessible spaces. Give its actual MCP text, including current
  completeness/open fields, to the existing answer instruction. No index,
  additional retrieval or opened bodies are added.
- **b, assistant loop:** automatically call the real `load_index` once, as the
  protocol requires. Supply its actual text, including protocol/persona/index,
  and the live `recall` and `open` descriptions and input schemas. The same
  answerer selects a structured next action; the harness invokes the real
  in-process MCP tool, then supplies its exact text. Every round resends the
  full transcript through the isolated Codex hook; native Codex host tools
  remain disabled. This is a bounded assistant loop, not a forced question
  about whether to open, and not a native persistent Codex tool session.
  The instruction never identifies scattered facts or supplies answer labels.
- b allows **four recalls**, each **five results**, with wording and optional
  space chosen by the model; **four open calls**, each at most **five refs**;
  and **80,000 delivered tool-text characters**, including the initial index.
  This allows several ordinary searches and a 40,000-character engram plus
  other evidence, while bounding reading cost. Each attempted action uses
  one of eight action turns, even if refused for invalid arguments or a
  spent budget. Product calls that return errors consume their call allowance.
  The next round after eight action turns can only return a final answer.
  If a reply exceeds the remaining text budget, journal it but withhold the
  entire reply, return a budget notice and require the final answer next.
  Never truncate a product reply or count withheld refs as seen. The model
  may finish earlier; it need not spend its budget. Count tool text once,
  excluding the duplicate structured MCP result, schemas and transport framing.
- **c, right engrams:** supply complete bodies of all labelled right engrams
  through the existing oracle answer instruction. No five-engram limit.

The b instruction, verbatim:

> Answer the user's question from this person's Reef memory. The initial load_index has already been called. Follow its operating protocol and the supplied real tool descriptions. Choose your next recall or open call, or give your final answer. Return the call arguments as a JSON object encoded in the arguments string; for an answer use arguments='{}'. You may make at most four recall calls (five results each) and four open calls (at most five refs each). Total delivered tool text, including load_index, is limited to 80000 characters. An over-budget result is withheld whole and ends tool access. At exhaustion give the best supported answer from what you have received and say what memory does not establish. Do not guess. Do not use outside knowledge or host tools.

Each repeat has a separate, stable session id for the product's normal search
history, including on resume. Completed model and tool replies are reused,
never silently rerun. Interrupted requests require explicit `--retry-incomplete`;
retrying an ambiguous read may have recorded its search twice, so report such
retries. Bind resume to the files, model, world, settings, code and protocol.
Store every model input, action, tool argument/result, answer and fact verdict.
No stored content, links or vectors may change during measurement; normal
read/search logs may grow. No worker runs against this memory.

Before answers, run the original ten correct/wrong/vague judge checks plus six
new fictional complete-list challenges (three Dutch, three English). Each
challenge has a complete paraphrase that must pass, a missing list element that
must fail, an added distractor that must fail, and an outdated current value
that must fail. Stop if any calibration expectation fails.

Report majority passes overall and by 3–4, 5–7 and 8–10 unique right engrams;
show empty bands and out-of-range counts explicitly. For a report needed refs
among the first five. For b report per repeat calls, text characters, needed refs
seen in a delivered passage/body, and needed refs seen in full. An index title
alone does not count; a partial passage does not prove that the needed fact was
seen. Keep these finding/reading metrics separate from answer correctness.

Use a local embedding service with the product timeout/defaults. Refuse lexical
fallback. If memory reaches the product's reranker threshold, stop: this runner
has no verified local reranker. Never change that threshold to run a blind set.
No production, dream, Gemini, blind-file access or threshold tuning is involved.

## RUG-152 gather comparison — fixed before model calls (14 December 2026)

Load the frozen world and every engram in the primary and optional `--also-load`
scenario file together. Measure conditions a and b from the scattered gate,
three answers each, before and after one gather dream per consenting space.
The loop instruction, four-recall/four-open budget and 80,000-character ceiling
are unchanged. Do not supply scenario labels or right-engrams lists to the writer
or answerer. Labels are supplied only to the fact judge. Report all kinds and
the scattered subset, including expected-fact share, needed engrams seen, calls
and delivered tool characters. No candidate/prompt retuning after measurement.

Use the common primary scenario date for the gather pass; mixed dates require
an explicit `--today`. A hard-coded real-world date in the first driver draft
was corrected during calibration, before any scenario answers or gather calls.

The product design and prompt in `docs/specs/2026-12-14-dream-gather.md` and
`src/reef/dream_gather.py` are the fixed gather method. The eval does not add
sources or hints to its candidates. Existing action/spend caps remain in force.
`--writer codex` uses the identical system/schema/input through the Codex hook
as a labelled development stand-in; `--writer gemini` uses the product client.
Codex output is conservatively limited to the configured output-token ceiling
in UTF-8 bytes because the hook cannot enforce a token ceiling. This can refuse
a result Gemini could fit and is a stand-in limitation.
Codex does not expose billed or thinking tokens through this hook. For that
stand-in, report these as unavailable and report a conservative Gemini-price
estimate separately; do not describe the estimate as actual Codex spend.

Before measurement, run the existing judge challenges and six new bilingual
historical-value challenges, each with a correct historical contrast, an old
value presented as current, and an ambiguous answer. Test the original judge
instruction first. If it rejects a properly dated historical contrast against
an explicit `old value as current` prohibition, correct only that interpretation:
a prohibited current assertion is not a prohibition on clearly labelled history.
Bare prohibitions remain prohibitions. Require all new and original checks to
pass under the resulting instruction. Preserve the diagnostic and corrected
check outputs, and never overwrite earlier measurement results.

Every generated overview is checked twice in isolated calls. Checker 1 audits
each statement and its named source, identities, chronology and contradictions.
Checker 2 starts with the complete sources and independently audits omissions,
identity boundaries, values, unresolved conflicts and usefulness. They see no
other verdict. H2 passes only with zero unsupported statements in both; record
all H3–H5 failures, disagreement and W2's correct/complete/useful conjunction.
Codex checks of a Codex stand-in are provisional, not W2's different-provider
certification. Gemini writing with Codex checks meets that provider separation.
Export the overview Markdown, provenance, source snapshots and both verdicts.

Resume completed calls from their saved inputs and outputs. A pending call needs
explicit `--retry-incomplete`; never silently repeat a paid call. Baseline answers
must be complete before gathering. Re-judging reads saved answers into a new
named results subtree, calls only the judge, and leaves original answers and
verdicts untouched. Record elapsed time, numeric job usage, counts per 100 source
engrams and every service or structural refusal. A refused dream is reported,
not hidden by a successful answer comparison. No source text is changed by eval.


## RUG-152 rework trial — declared before new model calls

This is a second experiment, not a continuation or replacement of the first.
Freeze product commit `5d19dc7` and this runner's code manifest. The revised
method uses existing current section neighbours, coalesces member sets, checks
owner-only single-member spaces and applies each topic independently. The spec
fixes seed, similarity, overlap, input, output and action/request limits. No
known-scenario outcome has been used to choose or adjust these rules.

Use the unchanged known 20 scenarios, frozen world, scenario clock and three
answers for each a/b condition before and after. Keep the existing stand-in
byte limit, loop, scoring and two isolated overview audits. Report proposed,
declined, dropped-by-reason and written topics, cap and shared-space skips,
overviews per 100 human engrams, calls, cost estimate, audits and exports. Zero
outputs or a failed check is reported without weakening or retuning anything.
The original trial files remain unchanged. The new local results folder is
`eval/dream/results/rug152-gather-rework-known-2026-12-14`.

An explicit interrupted-run recovery preserves claims with durable completed
markers and releases only unfinished claims. H1 snapshots omit generated
versions through the separate provenance table and never include transient
in-memory metadata. The comparison still stops on any human-source change.

The overview audits also receive the full examined candidate set, marking which
engrams were cited. This lets W2 identify a relevant omission rather than judge
completeness only against sources the writer chose to cite. It still cannot
certify coverage of a topic outside the bounded candidate set.


## RUG-152 faithfulness round — declared 14 December 2026

This is a new development experiment, not a correction of the second trial.
Product design is committed before the model calls. Discovery, source/quote/URL/
size checks, scenarios, answerer loop, and numeric caps are unchanged. Main's
activation lift is integrated; the eval records the current product defaults.

The writer now forbids strengthening, weakening or inferring claims. One separate
quote-only request checks the title and every statement. Any non-supported verdict
declines the entire topic, without repair or partial writing; malformed checks
fail closed and service failures fail the run. Both requests share the existing
caps, allowing at most four complete pairs within eight attempts without retries.
The stand-in retains the existing conservative 4,096-byte output ceiling.

1. Re-judge only the five saved overviews in
   `rug152-gather-rework-known-2026-12-14`, under label `criteria_20261214`, using
   `--rejudge-target overviews`. Ten isolated checker calls; no writer or answer
   calls. Preserve all old verdicts. W2 uses Wouter's 14 December faithful-short-
   summary definition; H4/H5 use the coordinator's dated rulings recorded in
   ACCEPTANCE.md. This is explicitly a changed-criteria re-judgement.
2. One new trial on all 20 unchanged known scenarios plus the frozen world,
   together in a fresh fictional memory in `reef_dream_a`, date 2027-03-15.
   Output: `eval/dream/results/rug152-gather-faithfulness-known-2026-12-14`.
   Codex `gpt-6.2-sol` is the labelled writer/checker stand-in and the existing
   answerer/judge. Run a and b three times before, gather once per eligible space,
   then a and b three times after, then two isolated audits for each overview.
   No Gemini request. Report all topic outcomes, statement drops, requests, cost,
   per-question/per-kind pass counts, fact share, tool use and every H2–H5/W2 audit.
   Same-provider W2 remains uncertified. No prompt, selector, cap or check is tuned
   after the result; report any harm failure and stop.

The comparison's judgment comes later, once, on the coordinator's blind set.
Neither the old verdicts nor the changed-criteria verdicts decide that outcome.
