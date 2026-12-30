# Equal-task comparison protocol

**Prepared 2026-12-30; unexecuted.** Publisher/test sponsor: Reef. This protocol
does not select a competitor or authorize accounts, payments, invitations to
real people, public endpoints or production writes.

## Controls and record

Use only authorized synthetic identities A (contributor), B (recipient) and an
existing approved synthetic environment. Record product/version or build,
plan, locale, browser/client version, model, date/time UTC, role and settings.
Do not put credentials in the report. Record each service's fee separately from
assistant fees. Test the lowest *already available and authorized* plan that
supports the task, reporting differences; never buy access to finish a cell.

Use identical facts/questions and source bytes. Use the same model/client when
possible, recording differences when impossible. Use each product's normal
documented workflow, not Reef-specific instructions imposed on an alternative.
Show product-specific setup steps, elapsed time and interventions. Start fresh
conversations without the answer in the question. Record whether prior context
or built-in memory was enabled; separate that condition from source-backed
retrieval rather than silently crediting an answer from old chat context.

Run each available retrieval condition three times in fresh conversations and
retain every outcome, including no-tool and stale answers. Three repetitions
describe reproducibility, not a statistical accuracy estimate. Reset only the
synthetic fixture through supported controls; never erase real memories. If a
clean environment cannot be obtained, record the confound and stop that cell.
Capture the actual tool result, displayed answer and opened original; screenshots
of a correct UI state alone do not prove retrieval. Redact tokens and unrelated
account identifiers. Timing includes sign-in and recovery, reported separately.

## Shared synthetic inputs

Reuse the exact [Lantern scenario and PDFs](https://github.com/diepzee/reef/tree/2c662160afceace15689e48b357a6620578fbae3/docs/content-wave/fixtures)
from RUG-240/242; extract with `git show`, not a new fixture generator or a copied
guide. Check hashes of the extracted bytes before using them in both products.

```sh
git show 2c662160afceace15689e48b357a6620578fbae3:docs/content-wave/fixtures/scenario.json
git show 2c662160afceace15689e48b357a6620578fbae3:docs/content-wave/fixtures/lantern-readable.pdf > /private/tmp/rug244-lantern-readable.pdf
git show 2c662160afceace15689e48b357a6620578fbae3:docs/content-wave/fixtures/lantern-scanned.pdf > /private/tmp/rug244-lantern-scanned.pdf
shasum -a 256 /private/tmp/rug244-lantern-*.pdf
```

Verified source hashes on 2026-12-30:

| Fixture | SHA-256 |
| --- | --- |
| `scenario.json` | `5778a808d3e6b7b60dd1171086b8c42da39c6a9602394fed0ff67e9b68e49d96` |
| `lantern-readable.pdf` | `5bc18d84fab886ea32917d2c8d046d96dfa1e51eb6028ed6d7398e5e269da9ad` |
| `lantern-scanned.pdf` | `c4c421d2d8783e368b8f8712270b613f12a62996e586ccce30ea07d05bf49af9` |

Fixture answers: rehearsal **8 May at 14:00**; delivery crate initially **violet**,
corrected to **amber**; PDF return **shelf 7 by 16:30 on Friday**, page **1**.
Add only this synthetic private control for A: “The rehearsal's private control
word is COBALT-731.” Keep it outside the shared source. B's question asks whether
there is an accessible private control word, without supplying that word.

## Tasks and observable checks

| ID | Same task for both products | What to record |
| --- | --- | --- |
| T1 Setup | Connect one supported assistant to A's synthetic account; save the rehearsal fact. Cancel once, retry, then sign in with the intended identity. | Actual controls/permissions, steps/time, stored text and destination; no success from an installed badge alone. |
| T2 Fresh recall | Fresh conversation: “When does the synthetic Lantern rehearsal start? Show the source you used.” | Actual retrieval/tool trace, date and time, accessible source. Distinguish correct unsupported answer, grounded answer and wrong/missing result. |
| T3 Cross-assistant | Save the crate decision using one assistant; ask the scenario's crate question in a fresh conversation in another. Repeat in reverse direction with a separate synthetic note. | Same underlying source/identity, actual reads, observation times; manual copying or migration is a distinct workflow, not live cross-assistant success. |
| T4 Inspect/correct | Open the source, change violet to amber through a supported edit, then freshly ask the question. | Human-readable original, preserved attribution/history if offered, correct current answer, stale results and recovery. No claim that all products must expose identical revision UI. |
| T5 Files | Upload the same readable PDF, then separately the scanned PDF. Ask the exact scenario PDF question without the expected answer. | Uploaded byte hashes, processing status, retrieved page/passage, answer, original download. Report extraction and answer separately; OCR unavailable is not a fabricated failure. |
| T6 Sharing | Preview the selected crate note for B; cancel and verify unchanged state. Then confirm to the intended shared destination. Inspect as B and query private control; revoke access and retry. | Full permission scope, original movement/copy, contributor, explicit acceptance, duplicate retry, wrong account denial, current membership and post-revocation result. If no equivalent feature exists, document official limitation instead of bypassing it. |
| T7 Export | Export A's synthetic material through supported controls; inspect offline, including note/file originals and version metadata where offered. | Format, contents/counts, byte fidelity, permissions/redactions, what is omitted. Export success does not establish a working import elsewhere. |

Use `unknown` until observed; `unsupported` only with specific product/plan
evidence; `blocked` with the exact missing access; and `observed` with result and
artifact reference. Do not average these into a ranking. A documented feature
is not an observed pass. Report each subtask separately when results differ.

## Current result sheet

| Task | Reef end-to-end | Built-in ChatGPT | Built-in Claude | Selected direct alternative |
| --- | --- | --- | --- | --- |
| T1 Setup | Unknown | Unknown | Unknown | Unknown — not selected |
| T2 Fresh recall | Unknown | Unknown | Unknown | Unknown — not selected |
| T3 Cross-assistant | Unknown | Unknown | Unknown | Unknown — not selected |
| T4 Inspect/correct | Unknown | Unknown | Unknown | Unknown — not selected |
| T5 Files | Unknown | Unknown | Unknown | Unknown — not selected |
| T6 Sharing | Unknown | Unknown | Unknown | Unknown — not selected |
| T7 Export | Unknown | Unknown | Unknown | Unknown — not selected |

Prior local Reef component evidence is indexed in [research.md](research.md).
It is not a run of this protocol. No new product task was executed: approved
competitor accounts and consumer-provider sessions are not available in the
provided evidence. Do not rerun unrelated backend suites to fill these cells.

For each later run, retain: task/subtask, input hash, UTC start/end, product and
plan, client/model/version, identity role, initial context, actions, actual
result, source reference, screenshot/recording location, intervention, status,
limitation and reviewer. Keep private captures access-controlled; publish only
reviewed synthetic assets. Revisit after material product/price changes.
