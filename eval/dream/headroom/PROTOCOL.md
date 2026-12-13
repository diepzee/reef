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
