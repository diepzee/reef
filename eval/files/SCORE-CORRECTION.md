# Correction to the first score

Recorded on 15 December 2026 after the first retrieval run and before
rescoring its saved responses. The original method and results remain
unchanged in git and in `results/2026-12-15-first/`.

The first scorer wrongly treated a missing page number as proof that a
passage held only metadata. Reef uses `page: null` for a whole-file embedding
chunk too. That chunk contains the filename, description **and file text**.
The saved responses show this directly. The product documents this in
`src/reef/search.py` (`_result_rows`, `_file_passage`) and
`src/reef/filechunks.py` (`whole`). The initial 2/34 result therefore measures
page-labelled hits, not all passages from files.

Correct step 8 as follows, without changing any input or rerunning retrieval:

- Require a matching file reference and `kind="file"` among the first five.
- Reef separates the filename, description and optional page context from
  the file body with a blank line. Require nonempty text after that separator.
  The loader's descriptions contain no blank lines. A metadata-only hit has
  no body and still fails. A whole-file passage may count without a page number.
- For answer coverage, match the answer against that body only, ignoring
  case and repeated whitespace. Never count an answer in metadata.

Use the saved `questions.json` and `files.json`, record their hashes and the
corrected scorer's hash, and write corrected scores to a new directory.
Keep the original ranks, passages and question order. No model or database
call is needed. The corrected rule also applies to future uses of the runner.

This corrects a measurement bug. It does not relax the requirement for text
from the right file, remove difficult questions or set a score target.
