# Reading files

**Status:**

- **Phase 1, local reading: live** for everyone since 25 November 2026,
  08:33 UTC (RUG-37, RUG-60; PRs #153, #168, #170).
- **Phase 2, Gemini for poor scans: dropped** on 8 December 2026, before
  any code was built (PR #235).

## What it does for a person

A person stores a letter, a policy, a plan or a photo of a document.
Reef reads the text inside it, on its own servers. `recall` then finds a
passage inside the file as it finds one inside an engram, and `open`
returns the text Reef read, page by page. Nothing leaves Reef: no other
company sees the file or its text.

## How it works

Files may be up to **100 MB** (100,000,000 bytes), configurable with
`REEF_FILE_MAX_BYTES`. The app fetches this limit before choosing files;
the server enforces it for app uploads, binary CLI uploads and `store_file`.
The Python and Node clients send files over 25 MB as binary multipart to
`POST /api/uploads/{space}`, using their existing OAuth token. That route
accepts only the serving provider's verified bearer identity, never a browser
cookie, and creates no browser session. Smaller files retain the MCP path.
The binary path avoids base64's extra third of request size at the public
proxy. MCP's own allowance still accounts for base64, but a proxy can reject
a large tool payload before Reef sees it; use an updated CLI or Add files.
Files are kept whole:
do not split a larger original into archive parts to bypass the limit.
Video and other unsupported reading formats are still stored and found by
their name and description. The reading page, time and memory limits remain
unchanged. Uploads are single requests; an interrupted upload must be retried.

### Account storage

Each account has **5 GB (5,000,000,000 bytes)** across all spaces it owns,
including shared spaces. A member's upload uses the owner's allowance once.
Settings shows the signed-in owner's total; upload panels show their remaining
capacity only for spaces they own. Other members never receive that total.

The charge is the original file's byte size, the UTF-8 bytes of the current
engram body, and the current artifact source plus its saved data (keys and
values) and comments (text and quotes). Retained versions, metadata, thumbnails,
extracted text, indexes and internal backups are service overhead and excluded.
Copies deliberately kept as separate files each count; automatic copies do not.

Database triggers keep item, space and account counters in the content
transaction. The account counter is locked and checked atomically, so all
writers and concurrent uploads share one allowance. Space ownership changes
and moves transfer the charge; an owner without enough room cannot receive it.
Pending uploads reserve bytes before the object-store write. Failure or
cancellation releases them; the worker expires abandoned reservations after
24 hours. A late completion must fit the allowance again.

At capacity, additions fail with `storage_limit`; existing content remains
readable and deletable, and shrinking edits are allowed. The migration counts
existing content even when it exceeds 5 GB, without deleting or hiding it.
The 100 MB request ceiling remains a transport constraint, separate from the
account allowance. Resumable or larger-than-100-MB uploads are not implemented.

### What is read, and how

| Kind (from the bytes, `reading/kinds.py`) | Read by | Notes |
|---|---|---|
| PDF page with a text layer | `pdf-text` (pypdfium2) | No OCR, no model |
| PDF page with almost no text layer, JPEG, PNG, WebP, TIFF | Tesseract 5, `nld+fra+eng`, 200 dpi | A scan page. Turned upright from EXIF |
| HEIC, an iPhone's photo | libheif with libde265, then Tesseract as above | A scan page: the primary image only. Turned upright from the file's rotation property |
| Markdown, plain text | Python | UTF-8, else Windows-1252 |
| HTML | `html.parser` | Visible text only |
| Word, Excel, PowerPoint | python-docx, openpyxl, python-pptx | Zip size and entry count capped; XML without entities |
| Anything else | not read (`not_read`) | Found by name and description, by words and by meaning |

A text format has no pages; it is cut between paragraphs into parts of at
most `REEF_FILE_TEXT_PAGE_CHARS` (20,000), and each part is a "page". A
scan page with no words, or only low-confidence noise, is stored empty.

### The flow

0. A file arrives in one of three ways, and all end in `capture.keep_file`.
   A person adds it from Home's **Add files** button, choosing a writable space and folder
   (Personal, not in a folder, by default), or from a space or folder's **New → Files** menu.
   Both use `POST /api/spaces/{space}/files`, a form with the bytes.
   An assistant sends it with `store_file`, as the `reef` command
   does. Or the assistant leaves the bytes out, because it would have to type
   them, and gets a link to `/app/add` for the person. The link's details
   stand after the `#`, so no server logs them, and it gives no access.
1. `keep_file` saves the bytes to R2. `filetext.queue_reading` queues a
   `read_file` job. Files stored before the switch are queued by
   `request_backfill` when the person loads their index (`backfill_files`).
2. The worker (`worker._read_file`, `filetext.read_file`) fetches the bytes
   with a **read-only** storage key and reads them in a **child process**
   (`reading/sandbox.py`, `reading/child.py`): empty environment, the
   unprivileged `reader` user (uid 48271), CPU, memory and time limits, a
   process cap. Text formats are read whole; PDFs and images
   `REEF_FILE_TEXT_PAGES_PER_JOB` (10) pages at a time, the job queuing
   itself for the rest.
3. Each page is stored in `file_pages` with its reader. `attachments`
   gets `text_status` (`waiting`, `read`, `partly_read`, `unreadable`,
   `not_read`), `pages` and `text_error` (an error class only).
4. `embedding.request_file` queues an `embed_file` job.
   `filechunks.split` makes one whole-file chunk (name, description, start
   of the text) and chunks per page; at most `embedding.FILE_PAGE_VECTORS`
   (500) page chunks get vectors. **Every file gets at least the whole-file
   vector**, so photos are found by the meaning of their description.
5. Search ranks files beside engrams (see [search.md](search.md)): at most
   three files in every five results, and a file's passage follows the
   question's words.

### Data

| Table | Holds | Visible to |
|---|---|---|
| `file_pages` | Per page: number, text, reader, model, read time, English and Dutch search vector | Whoever can see the file |
| `file_embeddings` | One vector per chunk and model, with a digest | As above |
| `reading_spend` | Pages per person, day and reader | The person |

`forget` deletes the file row with its pages and vectors, then the bytes.
Space and account deletion take them by cascade. The full export puts
each file's text beside it as `<filename>.txt`.

### Use

Opening or storing a file is logged for that person only, and lifts it a little
in their searches. The lift fades, and nothing is deleted. See
[usage-and-logs.md](usage-and-logs.md).

### What is logged

Counts, page numbers, durations, file kind, error class. Never text,
passages, filenames, descriptions, space names or people. `filename`,
`description` and `text` are scrubbed from Logfire.

## Switches and limits

| Variable | Default | What it does |
|---|---|---|
| `REEF_FILE_TEXT` | off (on in production) | Read and search file text. Same value on app and worker |
| `REEF_FILE_TEXT_DPI` | 200 | Scan rendering resolution |
| `REEF_FILE_TEXT_LANGUAGES` | `nld+fra+eng` | Tesseract languages |
| `REEF_FILE_TEXT_PARALLEL_PAGES` | 4 | Pages read at once |
| `REEF_FILE_TEXT_PAGES_PER_FILE` | 200 | Most pages read of one file (`partly_read` past it) |
| `REEF_FILE_TEXT_PAGES_PER_JOB` | 10 | Pages per job |
| `REEF_FILE_TEXT_PAGE_SECONDS` | 60 | Longest one page may take |
| `REEF_FILE_TEXT_PAGE_CHARS` | 20,000 | Most text kept per page |
| `REEF_FILE_TEXT_DAILY_PAGES` | 2,000 | Pages read per person per day |
| `REEF_FILE_TEXT_RETRY_SECONDS` | 21,600 | Wait when the day's pages are spent |
| `REEF_FILE_TEXT_MEMORY_MB` | 1,024 | Memory limit of the child process |
| `REEF_SEARCH_FILES_IN_FIVE` | 3 | Most files per five results |

A large backfill needs both the page limit and the embedding limit
(`REEF_EMBEDDING_DAILY_CAP`) raised for the run (RUG-60).

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 20 Nov 2026 | Only scans may ever leave Reef, and only where deployment and space both allow it | Wouter | Text PDFs, vectors and search stay local |
| 21 Nov 2026 | Every scan is read locally first, with Tesseract | Wouter | A space with its switch off still gets searchable scans |
| 21 Nov 2026 | Phase 1 also reads Markdown, HTML, Word, Excel, PowerPoint | Wouter | Most real file text is in these formats |
| 21 Nov 2026 | One row per page; chunk vectors in their own table; no derived engram per file | Wouter, approving the design | Page numbers in passages; files are not engrams |
| 21 Nov 2026 | Every file's description is embedded | Wouter | Photos and plans found by meaning, no new model |
| 21 Nov 2026 | The phase 1 scan test is waived | Wouter ("I trust it") | The first local measurement stands as evidence |
| 24 Nov 2026 | At most three files in five results | Wouter | Files crowded out engrams (RUG-77) |
| 25 Nov 2026 | Accept 37 of 40 engram questions (bar 38) | Wouter | After the RUG-77 fixes |
| 8 Dec 2026 | Drop phase 2 | Wouter | Its question set showed too little to fix (below) |
| 18 Dec 2026 | No feature to join documents stored in parts | Wouter | Reef never cut them: a 4 MiB transport limit did, until 20 Aug 2026 (PR #109). His 12 such documents were repaired once (PRs #326, #328), and that code was removed |

## Measurements

**Local reading quality** (21 Nov 2026, 35 scan pages of three insurance
documents, counts only): median word confidence 96; 25 of 30 facts found
exactly (printed policy 14 of 14, proposal 6 of 8, a partly handwritten
form 5 of 8). Weak spot: handwriting and the odd digit.

**Speed:** 6 s per page on a laptop at 200 dpi in three languages; 2.0 s
per scan page on the Railway worker (bar 10 s).

**Search, private set, production** (60 questions):

| | Reading off | Reading on, before RUG-77 | Reading on, after RUG-77 | Bar |
|---|---|---|---|---|
| Engram questions in the first five | 38 of 40 | 29 of 40 | 37 of 40 | 38 (accepted at 37) |
| File questions in the first five | 0 of 20 | 18 of 20 | 18 of 20 | 16 |
| Answer in the file's passage | 0 of 20 | 11 of 20 | 14 of 20 | 12 |

**Search time in production** (`recall` span, 7 days before and after the
switch): median 336 ms → 367 ms, 31 ms slower; bar 100 ms. Small samples
(53 and 33 calls).

**Eval world:** the `file` family finds the file and the answer in the
passage for 19 of 20 (30 Nov 2026).

## Phase 2: Gemini for poor scans, checked and dropped

**What it was:** where both the deployment and the space owner allow it,
send scan pages that Tesseract read badly to the Gemini API (paid tier)
and keep its text instead. Designed 21 November 2026; acceptance criteria
written on 8 December 2026 before any code
([PR #235](https://github.com/diepzee/reef/pull/235),
`docs/specs/2026-12-08-scan-reading-acceptance.md` on that branch).

**The cheap check came first.** Criteria A1 and A2 asked for at least ten
fair questions whose answers are printed on badly read pages, and for
Reef's stored text to lack the answer for at least 80% of them. Only then
would Gemini be wired in.

**Result, 8 December 2026:**

- 12 questions could be written. Reef's stored text already held the
  answer for 3. Only **9 of 12 (75%)** tested the gap; the bar was 80%.
- The PDFs with badly read pages came down to about 12 separate
  documents. About half held nothing worth reading (blank pages, photos,
  empty backs of invoices).
- The question set could not grow: almost no other printed answers sat on
  badly read pages.

**Decision:** Wouter dropped phase 2 the same day. No code was built. The
criteria stay as written. If the stored files change (for example many
more paper scans), rerun A1 and A2 before building anything. The private
questions and their rebuild script stay in `~/.reef-eval-private`.

## Known limits and open work

- **The child process is not cut off from the network.** It makes no
  calls itself, but closing the network needs namespaces or seccomp
  (runbook, "The sandbox"). The design asked for no network.
- **Run one replica of `reef-worker`:** the process cap counts per user id
  across containers on a machine.
- Handwriting reads poorly; nothing addresses it now that phase 2 is
  dropped.
- Image vectors (as CLIP makes them) are out of scope.

## Where docs and code disagree

- [`memory-engine.md`](../specs/memory-engine.md) section 3.8 and the
  build-order table describe phase 2 as planned. It was dropped on
  8 December 2026.
- [`2026-11-21-file-text-design.md`](../specs/2026-11-21-file-text-design.md)
  names `REEF_SCAN_READER`, `REEF_GEMINI_API_KEY`,
  `REEF_GEMINI_PAID_TIER`, a `space_scan_readers` table and
  `attachments.outside_read_at`. None exists in the code. The only outside
  AI consent that exists is `spaces.allow_outside_model`, used by
  dreaming.
- The design says the child runs "as a separate user without rights". It
  does only when the worker runs as root; the Dockerfile has no `USER`
  line for that reason (runbook).

## Links

- Specs: [`2026-11-21-file-text-design.md`](../specs/2026-11-21-file-text-design.md),
  [`2026-11-24-files-beside-engrams-design.md`](../specs/2026-11-24-files-beside-engrams-design.md),
  [`memory-engine.md`](../specs/memory-engine.md) sections 2.4 and 3.8.
- Research (history): [`2026-11-21-scan-readers.md`](../research/2026-11-21-scan-readers.md).
- Runbook: "Reading files (RUG-37)".
- PRs: #153, #163, #167, #168, #170, #171, #177, #235. Tickets: RUG-37,
  RUG-60, RUG-61, RUG-64, RUG-71, RUG-77.


### Filing across kinds

Engrams, files and artifacts share `items.folder_id`. Filing changes neither an
engram path nor its history, a file key, or an artifact address/version. The UI
lists and counts all three kinds in a folder (including descendants), and
`POST /api/items/move` moves a mixed list of stable `refs` atomically. Legacy
file and artifact move routes delegate to the same operation. The database
requires the folder and item to belong to the same space. Deleting a folder
keeps its contents, unfiled.

Home's creation forms offer existing folders in the selected writable space.
App uploads send a folder ID; a rename is followed and a deleted destination
is refused without recreating it. Assistant upload links still use folder
paths and may create them. A new engram can include `folder_id` in its first
PUT; filing and saving happen in one transaction. Normal edits omit it.
Engram filing is included in JSON exports and the full dump's `data/current.json`.

For deployment compatibility, `attachments.folder_id` and `artifacts.folder_id`
remain synchronized mirrors of `items.folder_id`. Both old and new writers
work during rollout or application rollback. Removing these mirrors is a
later migration, once the previous app release is no longer needed.
