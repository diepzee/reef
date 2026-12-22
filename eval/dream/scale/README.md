# Scale pilot

Everything here is fictional. Two small pilots share a dated household ledger;
neither is a representative 3,000-engram benchmark.

The first pilot below is preserved. The **second pilot uses an actual
assistant**, described under “Paired assistant pilot”. Neither is a scale result.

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

## Paired assistant pilot

`ASSISTANT-PROTOCOL.md` fixes the rules before calls. `assistant-sessions.json`
contains forty paired person inputs from the same ledger, without the first
pilot's filing choices. The assistant sees only its profile's message and
uploaded file refs, not ledger ids, questions or future material.

Prerequisites: the existing test-conversation Codex sign-in (checked with
`CODEX_HOME=~/.reef-conversations/codex codex login status`), local Ollama,
and the dedicated databases as above. No sign-in file is read by this runner.
Use the repository virtualenv and a worktree scratch directory:

```sh
mkdir -p eval/dream/build/scale-assistant/scratch
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  TMPDIR="$PWD/eval/dream/build/scale-assistant/scratch" \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 REEF_FILE_TEXT=true \
  .venv/bin/python scripts/eval/dream_scale_assistant.py run \
  --database reef_dream_c --profile many \
  --output eval/dream/build/scale-assistant/many
```

For the other profile use `--database reef_dream_b --profile living` and
`--output eval/dream/build/scale-assistant/living`. These are fresh fictional
owners; other accounts are never reset. The same command resumes only completed,
unchanged sessions. A failed/pending session requires inspection: do not delete
its marker and resend an uncertain write. Local object storage replaces remote
storage; the person uploads through the product attachment path, and the real
file reader and embedding code process the files before the assistant sees them.
All ordinary MCP tools remain available; there is no scripted engram writer.

Read each output's `README.md`, `engrams/`, `files/`, `history.json` and
`sessions/`. Private reasoning events are not saved. Review ledger assertions
against those sources **before** running retrieval. Write `evidence.json` as a
mapping from every ledger fact id to zero or more `{ref, version, quote}` entries;
quotes must be literal spans that support the fact in context. Record omissions,
uncertainties, removed facts and the review in `source-review.json`, with
`reviewed: true` and `sources_hash` from `dream_scale.digest` of the merged
`snapshot.json` and `file-pages.json` dictionaries. Then use the same CLI with
action `measure` (profile is unnecessary). It preserves completed measurements.
Unrecorded required facts are flagged separately from retrieval misses.

## Frozen reranker probe

`rerank-probe.json` is eight bilingual queries with fifteen fixed fictional
passages each. Build `deploy/rerank/Dockerfile` unchanged and run it on a local
port. The comparator uses `scripts/eval/rerank_server.py`'s handler with a
full-precision CrossEncoder pinned to the same official revision listed in the
design (`rerank_server.py --port 18788 --device cpu --revision
953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`). Its dependencies can be installed
with `uv run --no-project --with sentence-transformers`, keeping `UV_CACHE_DIR`,
`HF_HOME` and `TMPDIR` under the worktree's ignored build folder. Run
`scripts/eval/dream_scale_rerank.py --production <local-url>
--reference <local-url> --output <new-json-path>`. It saves scores, rankings,
latency and five-second fallbacks; longer diagnostic requests are labelled.
This comparison does not imply identical results on every future query.

## Representative document pilot

`REPRESENTATIVE-PROTOCOL.md` declares a different authorship assumption: the
fictional person imports existing working documents and edits them, then a real
assistant handles seven changed decisions and one practical question. It does
not test whether an assistant spontaneously writes long engrams. The frozen
material and chronological events are in `representative/`; no production text
or blind questions are included. It stops after this small pilot.

Use the same local embedding service and Codex sign-in as above:

```sh
mkdir -p eval/dream/build/scale-representative/scratch
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  TMPDIR="$PWD/eval/dream/build/scale-representative/scratch" \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 REEF_FILE_TEXT=true \
  .venv/bin/python scripts/eval/dream_scale_representative.py run \
  --database reef_dream_b --output eval/dream/build/scale-representative
```

Only `reef_dream_b` and `reef_dream_c` are accepted. A fresh principal isolates
this pilot from the earlier ones. Repeating the command verifies hashes and
the last snapshot, then skips completed steps. An unfinished step stops for
inspection; it never resends an ambiguous write. `steps/` holds person receipts,
`calls/` the assistant's public tool calls and answers, and `tool-snapshots/`
captures version order even when several writes share a timestamp. History is
checked against product revisions and their author channel. `engrams/` contains
the actual bodies without an added title line, suitable for reading and measuring.

Before retrieval, manually review every labelled fact against `snapshot.json`
and `history.json`. As above, write `evidence.json` with literal supporting spans
and versions, and `source-review.json` with `reviewed: true` and `sources_hash`
from `dream_scale.digest(snapshot)`. Empty bindings distinguish missing current
text from a search miss; preserve historical bindings separately. Action
`measure` runs the same first-5/first-20 product recall and index diagnostics.
It refuses changed sources and an existing completed measurement. The ledger
contains selected development claims, not every fact in the prose.

## Real memory with fictional surroundings (RUG-156)

The owner subsequently approved a scale run with his private current memory
surrounded by up to 1,000 assistant-written fictional engrams.
[BULK-PROTOCOL.md](BULK-PROTOCOL.md) freezes the generation, probes and stop rules.
No owner-approved questions run here. Fictional generation uses the same
Codex assistant and product tools as the conversation pilots, with two
conversations for one fictional person and serialized product calls.

An operator must provision `reef_scale_bulk_156`, `reef_scale_base_156` and
`reef_scale_mix_156` on localhost:5433 with the local application role as owner
and the same extensions as the earlier eval databases. The runner refuses a
superuser or a role that bypasses row security. It applies the normal migration
chain, including the existing authorization helper's schema grant. It cannot
create a database if the local application role lacks that privilege.

Start local Ollama with `embeddinggemma:300m`, and the previously built pinned
production reranker (`docker start reef-scale-rerank-156`, local port 18787).
The production recipe and frozen comparison are described above. Keep the
conversation runner's existing Codex sign-in; do not copy credentials.

```sh
mkdir -p eval/dream/build/scale-bulk-author/scratch
env -u DATABASE_URL -u REEF_MIGRATION_DATABASE_URL \
  TMPDIR="$PWD/eval/dream/build/scale-bulk-author/scratch" \
  REEF_EMBEDDING_URL=http://127.0.0.1:11434 \
  REEF_RERANK_URL=http://127.0.0.1:18787 \
  .venv/bin/python scripts/eval/dream_scale_bulk.py generate
```

The writer can connect only to `reef_scale_bulk_156`. The other two accounts
are imported and measured in a separate process. The private export and its
`spaces.json` mapping remain under the approved private root; real aliases and
paths are unchanged. The reserved persona body uses Reef's instruction write
primitive; its exported title and tags are restored as import metadata.
Versions start locally and original versions are retained in a private map.
This is an explicitly authorized local copy of the shared-space snapshot;
no original identities or memberships are reproduced.

Read fictional exports under `eval/dream/build/scale-bulk/checkpoints/<count>/`.
Every public actor call, batch receipt and observed revision remains in that
fiction-only folder. All private queries, refs, result passages, import maps
and diagnostics stay under `~/.reef-eval-private/own-engrams/scale-156/`.
Only fixed-key numeric summaries are copied to the worktree's `measures/`.

The command resumes completed batches; it refuses an ambiguous pending batch
rather than resending writes. At the first completed batch reaching 300, it
exports and measures, then pauses for the builder's reading of twenty engrams.
After reading the engrams, save `review-300.json` with the review and resume the same
command. No approval is needed to continue. A completed measurement is kept;
failed individual probes resume from their saved responses, without timing
retries. Do not change the frozen inputs or probe rule during the run.

Before the first combined measurement, the importer was corrected to keep
fictional personal and shared engrams in the corresponding kinds of space.
The original real aliases remain unchanged. Fiction uses a `bulk/` namespace
within each space, and cross-space links remain cross-space links; an edge
refused by the product must not become allowed because an import flattened the
spaces. This correction does not change the baseline, frozen probes or writer.
