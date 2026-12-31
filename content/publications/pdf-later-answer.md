## Start with a harmless document

**Unserved draft.** Local extraction and browser evidence is recorded separately from live assistant retrieval. This article is not ready to claim the complete provider flow until an authorized supported assistant returns and cites the source.

Use the invented two-page **Lantern practice manual** from the development fixture package. Page 1 says to return the violet lantern to shelf 7 by 16:30 on Friday; page 2 describes a separate spare-lantern request. The readable PDF and image-only scanned PDF contain the same invented content. Neither is a real policy or safety instruction.

You need Reef access and one connected assistant. Follow the [Claude](/guides/connect-claude) or [ChatGPT](/guides/connect-chatgpt) setup draft once those pages are verified; use the [canonical connection reference](/docs#connect-claude) meanwhile. Do not require a second assistant.

## Choose where the file belongs

Open [Add files](/app/add?entry=guide-pdf). Sign in if needed; the fixed `guide-pdf` hint identifies the workflow, not a document or permission.

Choose **Personal** for this first-answer exercise. Check the destination before selecting **Add 1 file**. A shared-space upload is visible to that space's members and their connected assistants; the app warns before upload. Its storage is charged to that space's owner. Choosing a shared space does not turn it into Personal, and the Personal first-answer step will not pretend that another file is your shared upload.

The web form is also the phone-browser path. An installed PWA and its operating-system file picker require their own device test; a narrow desktop browser capture does not prove installation or native mobile behavior.

## Upload, then wait for reading

Select the readable manual. Keep the synthetic filename and description out of entry links and analytics parameters. You can cancel before submitting. If upload fails, inspect the error and retry only after the size, storage or permission issue is resolved.

After a Personal upload, choose **Ask about your file**. Upload success means the original was stored; it does not mean every page was read. If Reef has no readable Personal file yet, choose **Check files again** after processing. Select the intended file and inspect its original before continuing. A refresh reconstructs the list and initially selects the newest readable source; recheck your selection.

## Ask later and check the page

In a fresh conversation with your connected assistant, request a new Reef retrieval:

> In the Lantern practice manual, where and by when must the violet lantern be returned? Quote the passage and page; open the original source.

Do not paste the expected answer into that conversation. Inspect the passage and page number, then open the original in Reef. The expected answer is shelf 7, by 16:30 on Friday, on page 1. Confirm a useful answer only after this comparison. If it guesses, cites another file or cannot find the passage, record that failure and investigate; uploading is not useful retrieval.

## Limits to check in your account

The source defaults reviewed at the integrated PR baseline are **100,000,000 bytes per file** and **5,000,000,000 bytes per account**. These are decimal bytes, not a public plan guarantee: deployments and individual account allowances can differ. The app reads the current per-file limit and remaining account storage from its API. Stored originals and other owned content share the account allowance; extracted text and thumbnails are not an extra original-file charge.

When text reading is enabled, source defaults cap a file at 200 read pages, keep at most 20,000 characters per page, allow 60 seconds per page and 2,000 pages per person per day. A job handles up to 10 pages at a time; hitting the daily budget waits for a retry, with a default six-hour delay. Reading is off by default in source configuration; do not infer production settings from these numbers.

Readable text layers use the PDF reader. Image-only pages can use Reef's local Tesseract OCR when the worker and required languages are available. OCR exists, but it does not guarantee every scan is legible or accurate. Inspect extracted passages against the original. Password-locked or damaged PDFs can fail; oversized/slow pages and configured caps can leave partial results. A missing OCR installation is an infrastructure retry problem, not evidence that the file itself is unreadable.

## Recovery

| State | What to do |
| --- | --- |
| Sign-in cancelled/expired | Reopen the same upload entry and sign in to the intended identity; reselect the local file if the browser lost it |
| Too large or no storage left | Read the displayed limit/allowance; use a smaller relevant document or free space you own; do not repeatedly retry unchanged bytes |
| Shared destination or permission changed | Recheck the intended space and its visibility; choose an authorized writable destination |
| Waiting/reading | Let processing run, then check files again; do not mark it as a useful answer |
| Partly read | Ask only about pages/passages actually returned and compare them with the original |
| Unreadable/locked/no text | Open the original; use an authorized readable copy or the private-fact fallback, without claiming OCR success |
| Original link expired | Open the source again through Reef to obtain a fresh authorized link; do not share a signed download URL as a guide action |
| Later answer missing/wrong | Inspect the chosen file, identity, source and read status; request a fresh retrieval in a new conversation |

## Assistant upload links and release evidence

An assistant can give the existing **Add files** link when it needs you to select a local file; it does not gain access to your device's filesystem. Verify that link's destination and sign-in return separately. Do not replace it with a private filename in the `entry` query.

The development package records actual local text/OCR results, page caps, status and byte-preserving original retrieval with a synthetic object store. Its screenshots and clip are Reef-side evidence only. Before publication, complete the same upload-to-later-answer sequence in an authorized supported provider, record current deployment/account limits, test a real phone/PWA where claimed and inspect the original source there.
