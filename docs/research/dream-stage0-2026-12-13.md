# RUG-146 stage 0 — 13 December 2026

A1 finds long engrams but does not establish a duplication problem. A2 and A3
await the completed independent scenario file and judge calibration. No dream
job was built or run; the time job and draft evidence pull request remain parked.

## A1: frozen world

Measured locally in `reef_dream_a` as the non-superuser `reef` role, after
migrating and embedding through the product's local `embeddinggemma:300m`
service. Counts read the stored whole-engram vectors; they call no model.
The memory contains the frozen world's 250 engrams plus the standard persona.

| Count | Personal | Shared | Total |
|---|---:|---:|---:|
| Engrams | 176 | 75 | 251 |
| Spaces | 1 | 1 | 2 |
| Nearest neighbour ≥0.95 | 0 | 0 | 0 |
| ≥0.90, <0.95 | 2 | 6 | 8 |
| ≥0.85, <0.90 | 41 | 25 | 66 |
| ≥0.80, <0.85 | 31 | 13 | 44 |
| <0.80 | 102 | 31 | 133 |
| Missing vectors / no comparable neighbour | 0 / 0 | 0 / 0 | 0 / 0 |
| Equal normalized-title pairs | 1 | 0 | 1 |
| Engrams in those title pairs, nearest <0.80 | 2 | 0 | 2 |
| Whitespace-normalized exact-body pairs | 0 | 0 | 0 |
| >1,500 characters | 28 | 9 | 37 |
| >6,000 / >20,000 characters | 0 / 0 | 0 / 0 | 0 / 0 |
| >80 lines | 8 | 4 | 12 |
| ≥5 level-2 headings | 24 | 12 | 36 |

Bands count engrams, not pairs, and are observations rather than thresholds.
A high cosine similarity cannot distinguish a duplicate from the same topic
with different facts. All other normalized-title and exact-body cosine bands
are zero; 249 engrams have no same-title neighbour and all 251 have no exact-body
neighbour. Empty titles/bodies are excluded from matching. Normalization and
length rules are documented in the [runner README](../../eval/dream/headroom/README.md).

Production counts remain for the owner after merging. The app role is subject
to FORCE RLS and cannot report database-wide totals. The tool therefore exposes
only a person's readable memory, split into personal/shared counts, and refuses
superuser or BYPASSRLS roles. It never outputs identifying content. It does not
use the NOLOGIN authorization-helper role as an operator credential.

## Method and limits

The [fixed protocol](../../eval/dream/headroom/PROTOCOL.md) was written before
reading any scenario or retrieval result. Control a uses token-set Jaccard
≥0.95, preserves numbers, and refills from further product results. Control b
adds only perfect labelled replacement links and leaves complete engram rows
unchanged. Its result is an upper bound for a link-only pass. Oracle reads
complete labelled right engrams, so its possible gain includes both finding
them and choosing the right passage.

The answerer and judge use the existing isolated Codex hook, `gpt-6.2-sol`.
The answerer receives no required facts or labels. Each answer must state every
required fact and omit every forbidden value. Three separate calls per condition
show spread within one model, not agreement between independent models. At
least six questions must majority-fail before and majority-pass oracle to pass A2.

## Reproduction and artifacts

Commands and local prerequisites are in the [README](../../eval/dream/headroom/README.md).
No environment files or credentials were read, no production or Linear access
was used, and no Gemini request was made.

| Command/check | Last summary |
|---|---|
| `scripts/eval/dream_headroom.py --world-only --output eval/dream/results/rug146-world-01` (dedicated database and local embedding environment) | Completed; `world-counts.json`: 251 engrams, 2 spaces |
| `JUST_DOTENV_LOAD=false just test-py tests/test_duplicate_counts.py tests/test_dream_headroom.py tests/test_dream_openai.py tests/test_world_measure.py` | `31 passed in 13.55s` |
| `JUST_DOTENV_LOAD=false just lint` | `398 files already formatted` |

One earlier test invocation named the nonexistent `tests/test_world_load.py`;
it stopped with “no tests ran” and was corrected to `tests/test_world_measure.py`.
The earlier 19- and 21-test runs also passed.

Local artifacts: `eval/dream/results/rug146-world-01/`. The results directory is
ignored by Git. It contains numeric counts and fixture/protocol provenance.
