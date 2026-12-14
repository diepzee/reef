# Scale pilot

Everything here is fictional. This is a scripted assistant replay, not an
autonomous assistant or a representative 3,000-engram benchmark.

- `pilot.json`: roster, dated truth assertions and 114 session messages/tool
  choices, authored before retrieval. The first three months of a new
  household; Dutch with English work material. The assertions retain their
  surrounding context; changes have half-open validity intervals.
- `questions-dev.json`: 12 development questions derived from that ledger.
  The same author made the pilot and these questions. No blind set is here.
- [Design](../../../docs/specs/2026-12-14-dream-scale-world.md): full proposed
  simulator, separation, metrics, reranker and stop conditions.

Run from the worktree, with local Ollama already serving
`embeddinggemma:300m` (`ollama serve`; download the model beforehand if absent):

```sh
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  REEF_EMBEDDING_MODEL=embeddinggemma:300m REEF_RERANK_URL= \
  .venv/bin/python scripts/eval/dream_scale.py \
  --database reef_dream_c --output eval/dream/build/scale-pilot
```

The named database must exist on localhost:5433 with vector installed and
the repository's non-superuser local role owning it. The script runs the
repository migrations under that role, creates a fresh fictional principal,
and never resets existing accounts. No key, Codex sign-in or model judge is
needed. It refuses nonlocal embedding and query-embedding fallback.

The same command resumes. Session writes and receipts commit together in an
eval-only, owner-secured `scale_pilot_receipts` table in the dedicated
database. Changed inputs/code/settings or live text stop resume. A completed
run verifies the last content snapshot and keeps its measurements. This
does not certify equivalence of changed embedding-service weights; keep the
same local model when resuming.

Read `eval/dream/build/scale-pilot/README.md` locally for the exported
Markdown, ledger, source map and result table. Raw payloads are in
`recall/<question>/<5|20>.json`; the protocol/settings hashes and every
session's inputs/results are retained. Results and generated exports are
ignored by git. No large-world generator is enabled: this runner limits
sessions to 180 and stops at the reranker threshold.
