# Check of the final files

Frozen on 15 December 2026 before running the final-input check.

The first measurement exposed a scorer error, documented in
`SCORE-CORRECTION.md`. A later metadata inspection also found a real author
name inherited from the PowerPoint library's blank template. The generator
now replaces inherited author fields and application labels and removes
template thumbnails and their relationships from Office archives.

The final check uses these regenerated Office files. Their visible document
content and all 34 questions and answers are unchanged. All other fixture
bytes are unchanged. Compare the manifests and Office body parts with commit
`c1cf644` to verify that distinction.

Run the same `METHOD.md` procedure with the corrected scoring rule, in a new
file-only memory in the same dedicated database. Keep every product limit
and model setting unchanged. Record the final inputs and runner hashes before
loading. Preserve the first run and its offline correction. Report the first
and final results, whether they agree or differ; do not choose the higher one.

The scorer also accepts bare page-labelled passages from keyword-only recall.
That compatibility path does not alter any of the archived first-run scores,
as checked by a regression test. The final check still uses local embeddings.
