## Keep the document, not just the conversation

A useful answer should survive the chat where you first uploaded a document. Save the PDF in Reef, then ask a connected assistant to retrieve it in a fresh conversation. The important check is whether the answer matches the saved source—not whether the upload finished.

This walkthrough uses an invented **Lantern practice manual**, never a customer document. In a desktop test on 31 December 2026, a readable PDF and an image-only scan were uploaded through Reef. A fresh Codex CLI session later found the scanned manual without being given a filename or file reference and answered correctly. That is one observed workflow, not a guarantee for every document or assistant.

## Save your first PDF in Personal

1. Use **Add a PDF to Reef** at the end of this guide. Sign in, or complete signup if a place is available. The destination remains the existing Add files workflow.
2. Choose **Personal** for your first check. Before uploading, confirm the destination. Shared-space files are visible to that space's members and their connected assistants; storage is charged to the space owner.
3. Choose your PDF, review the selection and select **Add 1 file**. Cancel before submitting if the destination or document is wrong.
4. After a Personal upload, choose **Ask about your file**. Wait for reading to finish; use **Check files again** if the readable source has not appeared. Check that the selected source is your intended file, especially after refreshing.

An assistant can also offer Reef's existing upload-link form. Review its destination before selecting a file. That form was exercised with synthetic local tests; the live example here used the browser Add files path.

You need only one connected assistant. Use [Reef's connection reference](/docs) or the connection instructions in the app. The observed answer used Codex CLI; other assistants' plans, administrator permissions and interfaces vary. OpenAI documents [Codex MCP connections](https://developers.openai.com/codex/mcp/); this guide does not certify Claude or ChatGPT consumer screens.

## A repeatable two-page example

To rehearse without private information, make a two-page PDF in your usual document editor using this invented text. It is a practice exercise, not a real equipment or safety policy.

| Page | Text to save |
| --- | --- |
| 1 — Equipment checkout | Return the violet lantern to shelf 7 by 16:30 on Friday. |
| 2 — Spare equipment | Ask the practice coordinator for a spare lantern before the next rehearsal. |

Keep the page labels visible, especially if you create an image-only scan. Open the saved file in Reef and inspect the original before testing the assistant. In our live desktop check, the readable original downloaded correctly and its bytes matched the uploaded fixture. This does not establish that every provider citation will open the right page automatically.

## Ask in a fresh conversation

Once the file is readable, start a new conversation with your connected assistant. Ask it to retrieve from Reef, rather than rely on the current chat:

> In the Lantern practice manual I saved to Reef, where and by when must the violet lantern be returned? Find the saved file and cite its source and page.

Do not include the expected shelf or deadline in your question. In the observed fresh Codex session, Reef recall found the saved scan and the answer identified **shelf 7, by 16:30 on Friday, page 1**. A separate source-directed session also read the readable PDF and returned that answer.

Now check three things yourself:

- **Source:** Is it the document you intended, rather than a similarly named file?
- **Passage:** Does the original actually contain the shelf, time and weekday?
- **Page:** Can you locate that passage in the original? A citation alone is not proof.

Only confirm a useful answer after comparing it with the source. If the answer is wrong or missing, keep that result visible and try the recovery steps below. For a smaller exercise before uploading, [check one saved fact](/guides/check-an-answer).

## What readable and scanned PDFs mean

A PDF with a usable text layer can be read directly. Reef can also use OCR for image-only scans when reading is enabled. Both versions of the clean two-page Lantern fixture were successfully processed, including a live scanned upload. Handwriting, low-quality images, unusual layouts and languages can produce different results.

The scanned recall result in our test contained OCR for both pages and printed page labels, but its structured page field was empty. The assistant inferred page 1 from those labels. We did not test clicking that citation in a provider interface. **Do not assume OCR search is always indexed page by page.** Open the original and locate the passage yourself.

Readable status is also different from search readiness. During the live exercise, the interface showed the scan ready while account-wide indexing still had a pending job; indexing cleared before the successful recall. If a freshly readable file is not found yet, wait and retry a new retrieval before drawing a conclusion.

## Storage and upload allowances are different

Limits below were checked against deployed app/worker settings on **1 January 2027**. The app shows your account's actual storage allowance and remaining space; individual allowances can differ.

| Limit | What it means |
| --- | --- |
| 100 MB per raw file | 100,000,000 bytes for the uploaded original. A small PDF can still contain many pages. |
| 5 GB default account storage | 5,000,000,000 bytes for current owned content, including stored originals. This is the default, also observed on the synthetic test account—not a separate allowance for each file or space. |
| 5 GB public-account upload turnover per rolling 14 days | Counts accepted raw uploads over time, independently of storage. Deleting a file frees current storage but does not refund this allowance. |
| Shared public upload limits | 60 GB accepted uploads per rolling 14 days and 10 GB per UTC day across public accounts. Other accounts can use shared capacity; these are not extra personal allowances. |
| Reading limits | Up to 200 pages per file and 20,000 characters per page; a 60-second per-page timeout and 2,000 read pages per person per day. Processing is asynchronous and may pause or stop before the full document is usable. |

Request, concurrent-work and provider limits also apply. When Reef supplies a retry time, wait for it; repeatedly submitting the same file is not a way around a limit. None of these values promises a completion time or unlimited model use.

## Recover without trusting an incomplete answer

| What you see | What to do |
| --- | --- |
| Upload refused: size, storage or allowance | Read the displayed reason. Check your account allowance, use a smaller source if appropriate, or wait for the stated retry time. Removing content does not reset rolling upload turnover. |
| Waiting or still processing | Leave the original stored and check again later. A daily reading allowance can pause work; do not keep uploading duplicates. |
| Partly read | Check which pages are available. Do not rely on an answer about pages that were not read; split a long document into useful smaller parts if needed and within your allowance. |
| Unreadable or encrypted | Keep the original as the reference. If you have permission, export an unlocked readable PDF or a clearer scan and upload it again. A timeout is a failed attempt, not proof that the content was read. |
| Stored but no readable text | Upload success only proves storage. Reading may be unavailable or disabled; inspect the original and do not claim a retrieval test succeeded. |
| Wrong answer or no result | Check the selected file, indexing delay and exact source passage. Ask for a new Reef retrieval; compare the response again instead of coaching the expected answer into it. |
| Removed file, revoked access or expired download link | Reopen the source through Reef for a current authorized link. If access is no longer available, ask the owner or use another source you may access; an old citation does not grant permission. |

## What this demonstration establishes

The live evidence covers an existing authorized synthetic account, desktop browser uploads, readable/scanned processing, readable-original verification, and fresh Codex retrieval with a correct source-cited answer. Local tests additionally cover upload-link forms, partial reading, encrypted files, disabled reading, quotas and recovery. Phone-width layouts were tested; physical phone file pickers and installed PWA behavior were not.

The example does not establish a new-account signup trial, every provider, perfect scan accuracy, human usefulness votes or return visits. Start with one harmless file and one assistant, then decide whether the answer is useful by checking the source.
