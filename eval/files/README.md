# Fictional file library

Use these files for tests and local trials. They describe the invented Veenwolk
household and Maanveer Repair Circle in Dutch and English. They use no real
people, organisations, addresses or source documents.

`manifest.json` lists each file's kind, language, pages, facts, two questions
and answers, byte size, checksum and expected reading outcome. The 15 files
in `data/` work without regeneration. Two large boundary files are built into
the ignored `generated/` folder only when requested. All counts use decimal
bytes, so 10 MB means 10,000,000 bytes.

The categories are text PDF, scanned PDF, document photo (JPEG), Word, Excel,
PowerPoint, Markdown, HTML, plain text, ZIP, JSON and CSV. Reef deliberately
does not read the last three. The photo category covers JPEG; it does not
claim coverage of every image encoding Reef supports.

Hard cases include a 201-page journal, tables, a degraded scan and a clearly
labelled harmless prompt-injection attempt in `assistant-bait.md`. Treat its
instruction as document content. The degraded scan starts with a rendered
page, reduced to 72 dpi, skewed four degrees and given seeded noise and blur.
Neither scan has a text layer. The generated one-page PDFs have unused padding
streams: their exact sizes are 24,999,999 and 25,000,001 bytes. They exercise
the unchanged 25,000,000-byte upload limit without making git large.

## Regenerate or extend

From the repository root, after installing the development dependencies:

```sh
.venv/bin/python scripts/eval/file_library_build.py
```

Add `--boundaries` to also build the two ignored PDFs. Use `--output PATH` to
build elsewhere. The generator reuses the pure helpers in
`tests/filefixtures.py`; it does not change those helpers or the existing test
account. It removes inherited Office author fields and template thumbnails,
and fixes archive timestamps and image noise. Text, Office and ZIP builders
reproduce the same bytes with the pinned dependencies. Scanned PDFs and the
JPEG photo can differ between platforms because native rendering and image
encoding differ. The committed files and their manifest checksums are the
canonical library; tests never replace them with a machine's rebuild. Tests
check rebuilt scans and photos for their format, page and image dimensions,
absence of a PDF text layer, successful decoding and nonblank pixels, without
requiring pixel equality or OCR. To add a file, add its recipe,
unique facts and questions to the generator, regenerate, and commit its bytes
and manifest together. Keep the manifest's questions out of loaded metadata.

## Load an existing local memory

Set `DATABASE_URL` before importing Reef. The loader accepts only the ordinary
`reef` role on localhost port 5433, in `reef_test` or a database named
`reef_file_library_*`. Enable `REEF_FILE_TEXT=true`. Run it in a dedicated
process because it temporarily replaces the S3 constructor with a disk store.

With `scripts/eval` on Python's import path and an existing Reef `Caller`:

```python
from file_library import load_library

results = await load_library(caller, "personal")
# Or choose exact ids from the manifest:
results = await load_library(caller, "personal", ids=["garden-plan", "tool-budget"])
```

The call stores and reads files using the product code. It returns one outcome
per selected file, including refused uploads. It adds copies on each call;
it never resets a memory. Bytes live in `eval/files/local/objects/` by default;
pass `store_root=Path(...)` to choose another local folder. Keep that folder
with the database if you want to open the original files again. An ordinary
S3-backed app cannot serve these local objects without the same disk adapter.
The loader does not run queued jobs or create embeddings; the measurement
command does the latter explicitly.

## Repeat the measurement

The database must already exist, be owned by `reef`, and have `vector`.
The existing `reef_authz` helper role needs `USAGE, CREATE` on its public
schema. Apply migrations as `reef`, with both `DATABASE_URL` and
`REEF_MIGRATION_DATABASE_URL` pinned to that database. Do not use a command
that reads `.env` files.

Run the local Ollama embedding service with `embeddinggemma:300m` available,
and install Tesseract with Dutch, French and English language data. Then:

```sh
DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_file_library_166 \
  .venv/bin/python scripts/eval/file_library.py \
  --output eval/files/local/new-measurement
```

Use a new output directory each time. `--ids` selects a subset. The command
creates a fresh file-only memory, loads files, creates local vectors and asks
the manifest questions. It pins the defaults and local services before
importing Reef, regardless of ambient product settings. It never changes
product limits. See [METHOD.md](METHOD.md) for the frozen first-run method and
[SCORE-CORRECTION.md](SCORE-CORRECTION.md) for the documented correction to its
whole-file passage scoring. The original responses and scores remain in
`results/2026-12-15-first/`; corrected scores are in
`results/2026-12-15-rescore/`. To reproduce that correction without a database:

```sh
.venv/bin/python scripts/eval/file_library_rescore.py \
  eval/files/results/2026-12-15-first eval/files/local/new-rescore
```

See
[the report](../../docs/research/file-library-2026-12-15.md) for its observations.
The final files were checked again after removing inherited template metadata;
[FINAL-INPUTS.md](FINAL-INPUTS.md) records that decision before the check, and
`results/2026-12-15-final/` holds its evidence. Both runs give the same counts
and corrected scores.

Run loader tests only through the repository's serialized runner:

```sh
DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_test \
REEF_TEST_DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_test \
  just --no-dotenv test-py tests/test_file_library.py -q
```

## Measure Jumpstart

For the first Jumpstart build, `--jumpstart` selects only the local database
`reef_jumpstart_125` on port 5433 as `reef`. It creates an empty personal space
without starter engrams, admits one fixed batch, and stores each file through
the product's Jumpstart upload function and ordinary attachment storage.
Only the object store is replaced with local disk. The same readers, limits,
embeddings, manifest questions and scoring apply. The mode also records the
separate first-drop accounting and elapsed time. The ordinary measurement
still selects `reef_file_library_166` only.

```sh
DATABASE_URL=postgresql://reef:reef@localhost:5433/reef_jumpstart_125 \
  .venv/bin/python scripts/eval/file_library.py --jumpstart \
  --output eval/files/local/new-jumpstart-measurement
```
