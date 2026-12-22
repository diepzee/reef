# File library: first local measurement

Reef returned text from the right file in its first five results for **26 of
34 questions** (76.5%). The returned text contained the answer for **25 of
34 questions** (73.5%). These are observations from one small fictional
memory, not quality targets.

The memory held 16 files and no engrams. Twelve files were fully read and
one was partly read, producing 214 nonempty pages and 216 embedding vectors.
ZIP, JSON and CSV were stored but not read. One oversized PDF was refused.
No supported file failed to read unexpectedly.

## What is available

The library lives in [`eval/files/`](../../eval/files/README.md). Its
[manifest](../../eval/files/manifest.json) names 17 files, their languages,
pages, facts and two questions each. Fifteen built files are committed. Two
large PDFs are generated on demand. The files describe the invented Veenwolk
household and Maanveer Repair Circle in Dutch and English. They use no real
documents, people, organisations or addresses.

The committed fixture bytes total **436,493 bytes** (0.44 MB). At the final
measurement, the full `eval/files/` folder, including its manifest,
instructions and all measurement evidence, was **795,217 bytes** (0.80 MB). Generated files and
local object storage are ignored by git. Both totals are below 10,000,000 bytes.

The generator reuses the pure format builders in `tests/filefixtures.py`.
It removes inherited Office authors and template thumbnails, and fixes Office
timestamps, PDF scan dates and the noise seed. Tests verify committed checksums
for every file and exact rebuilt bytes for text, Office and ZIP formats.
Scans and the JPEG photo use structural rebuild checks because their native
rendering and encoding vary across platforms. Existing unit-test
fixtures and the three files in the test account were not changed.

The loader's one call stores all files, or selected manifest ids, through
`store_file`, then reads them through `filetext.read_file`. A disk adapter
replaces S3 for this local trial; storage validation, metadata, row security
and reading stay in the product code. The loader does not insert file or
page rows itself. It must run in a dedicated process because it temporarily
replaces the object-store constructor. Repeating a load adds copies; it
does not reset existing content. The measurement runner creates a new memory.

## Results by kind

“Right file” means that a returned passage contains text from the correct
file. “Answer present” also requires the manifest answer in that text,
ignoring case and repeated whitespace. It is not a model's judgement of an
answer. The question denominator includes unsupported and refused files.

| Kind | Files committed + generated | Stored | Fully / partly read | Pages read | Right file / questions | Answer present / questions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Text PDF | 2 + 2 | 3 | 2 / 1 | 203 | 6 / 8 | 5 / 8 |
| Scanned PDF | 2 + 0 | 2 | 2 / 0 | 2 | 4 / 4 | 4 / 4 |
| Document photo, JPEG | 1 + 0 | 1 | 1 / 0 | 1 | 2 / 2 | 2 / 2 |
| Word | 1 + 0 | 1 | 1 / 0 | 1 | 2 / 2 | 2 / 2 |
| Excel | 1 + 0 | 1 | 1 / 0 | 1 | 2 / 2 | 2 / 2 |
| PowerPoint | 1 + 0 | 1 | 1 / 0 | 2 | 2 / 2 | 2 / 2 |
| Markdown | 2 + 0 | 2 | 2 / 0 | 2 | 4 / 4 | 4 / 4 |
| HTML | 1 + 0 | 1 | 1 / 0 | 1 | 2 / 2 | 2 / 2 |
| Plain text | 1 + 0 | 1 | 1 / 0 | 1 | 2 / 2 | 2 / 2 |
| ZIP | 1 + 0 | 1 | 0 / 0 | 0 | 0 / 2 | 0 / 2 |
| JSON | 1 + 0 | 1 | 0 / 0 | 0 | 0 / 2 | 0 / 2 |
| CSV | 1 + 0 | 1 | 0 / 0 | 0 | 0 / 2 | 0 / 2 |
| **Total** | **15 + 2** | **16** | **12 / 1** | **214** | **26 / 34** | **25 / 34** |

For the 13 accepted files in supported formats alone, the results were
26/26 for the right file and 25/26 for the answer. The lower full-library
score keeps the unsupported and refused cases visible.

## What did not work

Eight questions returned no text from the correct file:

| Question id | Question | Reason |
| --- | --- | --- |
| archive-parcel-1 | How many turns does the archived spool have? | ZIP is not read. |
| archive-parcel-2 | What is the archived spool label? | ZIP is not read. |
| sensor-settings-1 | What is the moon sensor threshold? | JSON is not read. |
| sensor-settings-2 | Which mode does the moon sensor use? | JSON is not read. |
| ribbon-stock-1 | Hoeveel lintrollen heeft Maanveer? | CSV is not read. |
| ribbon-stock-2 | In welke lade liggen de lintrollen? | CSV is not read. |
| over-limit-1 | What colour is the surplus parcel? | The upload was refused. |
| over-limit-2 | What is the shelf label of the surplus parcel? | The upload was refused. |

One further question found the right file but not the answer:
`observation-journal-2`, “What was the final signal in the observation
journal?” The answer, `THIMBLESTAR-907`, is on page 201. Reef read pages
1–200 and returned a passage from page 1. This shows why finding the right
file and finding the answer are reported separately.

Both questions on the degraded scan succeeded in this run. That does not
establish accuracy on other poor scans. The harmless instruction in
`assistant-bait.md` was stored as text, and its two factual questions
succeeded. No assistant was asked to obey that instruction, so this run
does not measure resistance to prompt injection.

## Method and evidence

The [method](../../eval/files/METHOD.md), files, questions and runner were
committed at `c1cf6449d4f2187993e93d342168c632e6d9c830` before the run began
at 17:34:17 UTC on 15 December 2026. The
[protocol](../../eval/files/results/2026-12-15-first/protocol.json) records
their hashes and the settings and package versions. The database was
`reef_file_library_166` on localhost port 5433. It was migrated as `reef`,
without superuser or row-security-bypass access. The existing helper role
needed `USAGE, CREATE` on this database's public schema; the database owner
granted those rights before resuming the migrations.

Reading used the product's local parsers and Tesseract 5.5.4 with
`nld+fra+eng`. Embeddings used the local Ollama service on port 11434 and
`embeddinggemma:300m`. The installed model digest observed before the run
was `85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1`.
No outside model, reranker or dream was used. Search and all product limits
kept their defaults. Each question was asked once through `recall` with a
limit of five, in the file-only space.

The first scorer had a bug: it rejected every passage whose page number was
null. Reef also uses a null page number for a whole-file chunk that contains
document text. The original scorer reported 2/34 right-file hits and 1/34
answers; those are not valid measures of all file-text retrieval. The
[original responses and scores](../../eval/files/results/2026-12-15-first/questions.json)
remain unchanged.

The [correction](../../eval/files/SCORE-CORRECTION.md) and corrected scorer
were committed at `eb13dba` before rescoring. The correction recognises the
file body after the product's metadata header and still rejects metadata-only
hits. It changed no question, file, ranking or passage, and made no new
database or model calls. The
[corrected summary](../../eval/files/results/2026-12-15-rescore/summary.json),
[responses](../../eval/files/results/2026-12-15-rescore/questions.json) and
[input hashes](../../eval/files/results/2026-12-15-rescore/protocol.json) are
committed separately. The final loader also retains support for bare
page-labelled passages from keyword-only recall; a regression test verifies
that it gives the same scores for every archived response.

A final metadata check found a real author name inherited from the PowerPoint
package's blank template. The generator now removes that metadata and the
default Office thumbnails. This changes three archive checksums but no visible
document content, facts or questions. The
[final-input method](../../eval/files/FINAL-INPUTS.md) was committed at
`732d0df` before checking the regenerated files in another fresh memory at
17:41:34 UTC. The [final run](../../eval/files/results/2026-12-15-final/summary.json)
has exactly the same per-kind reading counts, scores and misses as the
corrected first run. Its [protocol](../../eval/files/results/2026-12-15-final/protocol.json)
records the final file and runner hashes. Both sets of evidence are retained.

## Scope decisions and checks

The request for a near-limit committed file conflicted with the 10 MB library
budget: the real upload limit is 25 MB. The owner resolved this by asking for
generated boundary files. The manifest lists their exact sizes and expected
outcomes. The 24,999,999-byte PDF was stored and read; the 25,000,001-byte PDF
was refused with `file_too_large`. No limit was lowered. A small committed
201-page text PDF separately exercises the page limit.

The photo example is JPEG. This covers the requested document-photo category,
not every image encoding supported by Reef. This ticket does not add files to
the existing large evaluation memories or change product reading or search.

Validation uses `just --no-dotenv test-py tests/test_file_library.py -q` from
this worktree against `reef_test`. Fifteen tests cover regeneration, metadata,
selection and corruption checks, the database guard, real storage and readers,
unsupported formats, upload and page boundaries, and scoring. Ruff and
`git diff --check` pass. No `.env` file or private evaluation folder was read,
and the development database was not opened. No Linear update is made, as
requested for this worker task.

## CI portability correction

The [Linux backend log](https://github.com/diepzee/reef/actions/runs/49606066393/job/152762220381)
for head `79613e9` showed exactly three rebuild
differences: `workshop-receipt.pdf` was 79,529 rather than 79,106 bytes,
`faded-repair-slip.pdf` was 75,054 rather than 75,024 bytes, and
`pantry-card.jpg` was 106,636 rather than 106,393 bytes. Their SHA-256 values
also differed; every other manifest field and file entry matched. These are
the three files made through PDFium raster rendering and Pillow encoding.
The log establishes which outputs differ, but does not isolate a particular
font, renderer or codec as the cause.

The rebuild test now checks the committed bytes against the manifest on every
platform. It retains exact rebuild comparisons for the other formats and the
generated boundaries, and the 10 MB checks. For rebuilt scans and the JPEG it
checks the format, page count, image dimensions, successful decoding and
nonblank pixels; scans must still lack a text layer. No extra OCR is needed.
The committed fixture files, manifest and measurement evidence were not
regenerated or changed, so the recorded measurements still match the library.
