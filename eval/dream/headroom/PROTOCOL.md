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
