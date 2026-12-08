# Reading poor scans with Gemini: acceptance criteria

RUG-37, phase 2. Written on 8 December 2026, before any code. The design is
`2026-11-21-file-text-design.md` (approved 21 November 2026). Where this
document and the design differ, this document says so and why.

Phase 2 is done when every criterion below is met. If one cannot be met, or
turns out to measure the wrong thing, work stops and Wouter decides whether
to change it. Thresholds are not changed to fit a result.

## Dropped on 8 December 2026

Wouter dropped phase 2 the same day, on the evidence of A1 and A2. No code
was merged.

- **A2 was not met.** Of the 12 questions, Reef's stored text already holds
  the answer for 3. Only 9 of 12 (75%) test the gap; the bar is 80%.
- **There is little to fix.** The 41 PDFs with badly read pages are about
  12 separate documents. One sheet-music appendix, stored as the whole file
  plus 31 split parts, accounts for about 20 of them. Six documents hold
  nothing worth reading: blank pages, a passport photo, brochure photos and
  empty invoice backs.
- **The question set could not grow.** The 12 questions come from 4
  documents, 7 of them from the appendix. Almost no other printed answers
  exist on badly read pages.

The criteria below stay as written. If the stored files change, for example
with many more paper scans, rerun A1 and A2 before building anything. The
private set and its rebuild script are in `~/.reef-eval-private`
(`scan-questions.json`, `build_scan_questions.py`).

## Why

On 8 December, 37 of Wouter's 97 scanned PDFs read badly somewhere: 26 have a
page that Tesseract read with confidence under 50, and 11 gave no words at
all. Answers in those pages cannot be found today.

## A. It finds what Reef misses today

The measurement set is private and stays in `~/.reef-eval-private`. Only
numbers go into tickets and pull requests.

- **A1. A fair question set, written before Gemini reads anything.**
  - 10 questions or more, fixed before anyone checks what Reef stores.
  - Each answer is printed on a page that C2 would send: a badly read page
    of one of Wouter's scanned PDFs. The answer is taken from the original
    page, not from any model's reading.
  - At most 2 questions per file.
  - The answer is not in the file's name or description, nor in any engram.
- **A2. The set tests the gap.** Reef's stored text today lacks the answer
  for at least 80% of the questions.
- **A3. Gemini reads it.** After Gemini reads those pages, the stored text
  holds the answer for at least 80% of the questions.
- **A4. Search finds it,** in production, with reading switched on for
  Wouter's spaces:
  - the file is in the first five results for at least 70% of the
    questions;
  - the answer is in the returned passage for at least 60%.
- **A5. Nothing else gets worse.** In production, the existing sets are
  measured on the day of the switch-on, once just before it and once after
  the backfill:
  - engram questions found in the first five: no more than 1 lost, and at
    least 37 of 40;
  - file questions found in the first five: no more than 1 lost, and at
    least 18 of 20;
  - answer in the passage: no more than 1 lost, and at least 14 of 20;
  - the median search time in that measurement rises by no more than 50 ms.

## B. It does not invent

- **B1. No invented text.** On 20 pages that Gemini read, a reviewer who did
  not build the feature compares each page image with Gemini's text. The
  pages are the question pages plus others drawn from the badly read set
  with a fixed random seed, so the draw can be repeated.
  - No invented or changed number, date, amount, name or code. One is enough
    to fail.
  - Every number and date printed on the page is in the text, unless the text
    marks it as unreadable.
- **B2. Gemini's text replaces the local text only when its answer finished
  normally and is not empty.** Otherwise the local text stays. This is
  tested.

## C. Only what is allowed goes out

- **C1. Two switches, both tested.** Nothing goes out unless the deployment
  has a Gemini key and the space's owner switched on outside AI for that
  space. A test proves that each switch alone sends nothing.
- **C2. Only scanned pages that Reef read badly go to Google.**
  Reef's own reader (Tesseract) gives each scanned page a confidence score
  from 0 to 100. A page counts as read badly when its score is under a
  limit of at least 50, or when no words were kept. The limit is set in the
  code, not in a setting, so sending more pages needs a code change and a
  review. A test covers every row of this table:

  | Page | Sent to Google? |
  |---|---|
  | PDF made on a computer (its text is stored in the file) | Never |
  | Word, Excel, PowerPoint, Markdown, web page | Never |
  | Scanned page that Reef read well | No |
  | Scanned PDF page read badly, or with no words at all | Yes |
  | Photo with writing that Reef read badly | Yes |
  | Photo without writing | Never |
- **C3. Only the page goes out.** A re-encoded image with no EXIF or GPS data,
  and a fixed instruction. No filename, description, space or person. Tested.
- **C4. No content in logs.** No page text, filename or description reaches
  Logfire, the logs or the job table. Only ids, counts, tokens and cost.
- **C5. Paid tier only.** A free-tier key, a spent quota or an unreachable
  service pauses outside reading, keeps the local text and tries again
  later. This reuses the stops already built for dreaming.
- **C6. Forgetting works.** Deleting a file deletes Gemini's text with it.
  `forget` says Google may keep a copy for up to 55 days.
- **C7. People can see it.** `open` names who read each page ("Reef" or
  "Google Gemini"), and `load_index` shows `scans_read_by` for a space where
  it is switched on, as the design's "Behaviour per tool" says.
- **C8. The privacy page** names Google and the Gemini API, says processing
  may happen outside the EU, gives the 55 days, and says this applies only
  where an owner switched it on.

## D. Cost and limits

- **D1.** Reading all of Wouter's poor scan pages once costs at most US$2.
- **D2.** A daily page limit per person and the shared daily spending cap
  apply. When they are reached, the rest waits for the next day.
- **D3.** Each page is read by Gemini at most once. A retry after an error
  does not count as a second reading.

## E. Done means

- All tests pass, lint passes, and a read-only review finds no open
  important issue.
- Merged with Wouter's OK.
- Switched on in production for Wouter's own spaces only, and the backfill
  has run.
- A4 and A5 measured in production, with the numbers on RUG-37.
- RUG-37 closed with its description.

## Differences from the design, and why

- **Which pages go out.** The design sends only "an image page in which the
  local reading found words", so a photo without writing never leaves. This
  keeps that rule for image files. A page of a scanned PDF is a document,
  so it may go out even when Tesseract found no words. Otherwise the 11
  scans that gave no words at all could never be fixed.
- **Speed.** The design's one-week comparison of search times is replaced
  by the same-day measurement in A5. Phase 2 changes which text is stored,
  not how search runs, so waiting a week would add nothing.
- **The space switch.** The design asked for a new owner-only switch per
  reader. Dreaming has since built the space's "Allow outside AI" setting
  (`spaces.allow_outside_model`), meant for scans as well. Phase 2 reuses it
  rather than adding a second switch, and its wording names both uses.
- **The model.** The design named `gemini-3.5-flash-lite`. The model is
  chosen in the scan test (B1), on faithfulness first and price second.
- **The scan test.** Pages from Wouter's files go to Gemini during the scan
  test (B1) and the question check (A3). Wouter allowed this on 8 December
  2026 with "build until the criteria are met".
