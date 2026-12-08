# Reading poor scans with Gemini: acceptance criteria

RUG-37, phase 2. Written on 8 December 2026, before any code. The design is
`2026-11-21-file-text-design.md` (approved 21 November 2026). Where this
document and the design differ, this document says so and why.

Phase 2 is done when every criterion below is met. If one cannot be met, or
turns out to measure the wrong thing, work stops and Wouter decides whether
to change it. Thresholds are not changed to fit a result.

## Why

On 8 December, 37 of Wouter's 97 scanned PDFs read badly somewhere: 26 have a
page that Tesseract read with confidence under 50, and 11 gave no words at
all. Answers in those pages cannot be found today.

## A. It finds what Reef misses today

The measurement set is private and stays in `~/.reef-eval-private`. Only
numbers go into tickets and pull requests.

- **A1. A fair question set, written before Gemini reads anything.**
  - 10 questions or more.
  - Each one has an answer that is printed on a badly read page of one of
    Wouter's scanned PDFs. The answer is taken from the original page, not
    from any model's reading.
  - The answer is not in the file's name or description, nor in any engram.
- **A2. The set tests the gap.** Reef's stored text today lacks the answer
  for at least 8 of the 10.
- **A3. Gemini reads it.** After Gemini reads those pages, the stored text
  holds the answer for at least 8 of the 10.
- **A4. Search finds it,** in production, with reading switched on for
  Wouter's spaces:
  - the file is in the first five results for at least 7 of the 10;
  - the answer is in the returned passage for at least 6 of the 10.
- **A5. Nothing else gets worse,** in production after the switch-on, against
  the last measurement:
  - engram questions found in the first five stay at 37 of 40 or more;
  - file questions found in the first five stay at 18 of 20 or more;
  - answer in the passage stays at 14 of 20 or more;
  - the median `recall` time rises by no more than 50 ms over a week.

## B. It does not invent

- **B1. No invented text.** On 20 pages that Gemini read, a reviewer compares
  each page image with Gemini's text. The pages are the question pages plus
  others drawn at random from the badly read set.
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
- **C2. Only poor scan pages go out.** A page goes out only when Tesseract
  read it badly: confidence under the threshold, or noise with no kept
  words. Text-layer pages, text formats and well-read scans never go out.
  The threshold is fixed in code and tested.
- **C3. Only the page goes out.** A re-encoded image with no EXIF or GPS data,
  and a fixed instruction. No filename, description, space or person. Tested.
- **C4. No content in logs.** No page text, filename or description reaches
  Logfire, the logs or the job table. Only ids, counts, tokens and cost.
- **C5. Paid tier only.** A free-tier key, a spent quota or an unreachable
  service pauses outside reading, keeps the local text and tries again
  later. This reuses the stops already built for dreaming.
- **C6. Forgetting works.** Deleting a file deletes Gemini's text with it.
  `forget` says Google may keep a copy for up to 55 days.
- **C7. The privacy page** names Google and the Gemini API, says processing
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
  keeps that rule, but counts words before the noise filter. Otherwise the
  11 scans that gave no words at all could never be fixed.
- **The space switch.** The design asked for a new owner-only switch per
  reader. Dreaming has since built the space's "Allow outside AI" setting
  (`spaces.allow_outside_model`), meant for scans as well. Phase 2 reuses it
  rather than adding a second switch, and its wording names both uses.
- **The model.** The design named `gemini-3.5-flash-lite`. The model is
  chosen in the scan test (B1), on faithfulness first and price second.
- **The scan test.** Pages from Wouter's files go to Gemini during the scan
  test (B1) and the question check (A3). Wouter allowed this on 8 December
  2026 with "build until the criteria are met".
