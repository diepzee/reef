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
