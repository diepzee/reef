> Historical audit before the Home preview implementation. See [completion](completion.md) for the implemented scope and validation; the observed-user and cohort gaps still apply.

# RUG-245 — independent Home audit

**Result:** one reproducible Home-specific obstacle merits a narrow improvement proposal: file shortcuts bypass the existing preview and its reading status. This is the strongest local candidate in the scripted attempts, not evidence that it is the largest cause of user churn. A second, smaller recovery issue is the raw `not_found` screen for stale note links. No product UI or PR was changed.

## Baseline and method

Audited shipped commit **80bd62bc622c566d2706a00c938c4527bf285a33**, archived into `/private/tmp/reef-home-80bd62bc`; built its actual frontend with `bun run build`. The retained branch remains clean at `ae3d3f252c3e249c3b053f40c84fa316ad2f087b`.

Ran that commit's real ASGI routes and PostgreSQL permission checks on a loopback server, exclusively using **reef_plg_entry_test**. Chromium rendered 1280×900 and 390×844 CSS-pixel viewports. Three synthetic accounts supplied an empty account, an active account, and a separate owner/private-content control. Seeded fixtures included a saved decision, shared handoff, removable note, three file reading states and two historical uses per item. These dates, client labels and uses are invented fixtures, not observed assistant sessions or retention.

Authentication used test-sealed cookies; no signup/provider login was exercised. Object storage used the repository's in-memory fixture, with the original-file response fulfilled locally in the browser; no external storage request or provider connection was made. File text and extraction states were seeded, not fresh OCR validation. The temporary server harness completed successfully; two initial fixture setup errors (reader label and CSRF header) were corrected before relying on the resulting evidence. They were not product defects.

## Existing functionality and observed attempts

| Attempt | Desktop / phone-width result |
| --- | --- |
| Empty account returns to Home | No fabricated activity; search, Add files, New engram and empty-state Connect/add links are present. Desktop Add files reaches Personal with its privacy explanation; phone Connect reaches first-fact guidance without connecting or saving. |
| Active account resumes saved decision | Desktop expands recent activity, transfers focus to the first newly shown link, opens the correct note and preserves expansion on Back. Phone searches `windy`, finds the saved decision, opens its actual body and returns through search to Home. |
| Find the file Reef can use | Home's readable, waiting and unreadable file tiles contain no reading status. File selection opens a separate original-file target. Via See everything, the existing list shows Waiting/Unreadable, and its preview shows actual text or the precise reading state. The same preview works as a phone overlay with a working Close control. |
| Removed note / revoked shared note | Actual local deletion and membership-removal APIs returned 200. Subsequent source reads returned 404; stale links show no body at either width. Refreshed Home omits both items. Another account's private control is absent and reads as 404. |
| Layout and recovery | No horizontal overflow in the inspected 1280/390 layouts. Phone quick actions measure 44px high. Search and preview remain usable; Close is required before clicking background Home while the phone preview is open. No physical-phone or broad accessibility certification is implied. |

Home already combines quick actions, cross-space search, recent shared changes, up to five frequently used items, assistant-use conversations, counts and full-list links. `src/reef/home.py:60–82` counts the current person's recorded accesses and groups assistant activity; it does not prove a successful useful answer. Do not replace these existing features with assumed missing ones.

## Evidence-backed proposal

**P2 — Home file shortcuts omit the context needed to judge readiness for assistant reuse.**

Trigger: return to a previously accessed file whose bytes are stored but text is waiting or unreadable. At both widths the shortcut looks like a readable file. Selecting it leaves Reef's context for the original, instead of showing the already-built reading status/text. Recovering requires returning to Home, opening See everything and selecting the same file again. This is a task-level obstacle to checking readiness, not a broken download or proof the original is unusable.

Exact source: `frontend/src/components/HomeStart.tsx:24–36` sends files directly to `/api/files/...` with `_blank`; `src/reef/home.py:46–55,208–213` and `frontend/src/home.ts:7–11` omit reading status from the Home thing shape. Contrast `ItemRow.tsx:92–109` (preview action and attention state), `FilePreview.tsx:36–89,187–189` (text/status), and `libraryFile.ts:172–199` (existing wording).

**Minimal proposed improvement:** make selecting a Home file open the existing FilePreview, keeping Open file inside that preview. Resolve the exact authorized `(space, key)` and current status; do not identify a file by title or expose another person's metadata. Reuse the current phone overlay, close/focus behavior and state labels. Keep notes, ordering, counts and other Home sections unchanged. Do not add a pretend retry/OCR control or imply that opening a file proves an assistant used it. This proposal is not implemented; root should approve the narrow choice and obtain observed-user evidence before asserting it is the strongest obstacle.

**Secondary P2 — stale note recovery is unexplained.** `EngramView.tsx:85–95` renders the API string `not_found` with no contextual recovery action. Reproduced for deletion and membership removal at both widths; permissions correctly fail closed. A bounded follow-up could say “This note is unavailable or you no longer have access” and offer Back to Home/search, without distinguishing existence or revealing content. Do not broaden the proposed Home file change to include a redesign.

## Evidence files and limits

Screenshots under `output/playwright/`: `active-desktop.png`, `active-phone.png`, `empty-desktop.png`, `empty-phone.png`, `readable-preview-phone.png`, `unreadable-preview-desktop.png`, `unreadable-preview-phone.png`, `revoked-phone.png`, `removed-home-phone.png`. They show local synthetic content only. `removed.json` records actual 200 deletion/revocation and 404 denied/removed/private reads. Snapshots preserve task steps; the original-file popup showed locally intercepted fixture bytes, not a live storage/provider result.

The local harness is `tests/test_home_audit_serve.py` in the archived checkout; `remove-fixtures.py` here executes the corrected local lifecycle requests. No broad suites were rerun. No external publication, production query, collection setting, rollout, PR, commit or Linear write was made. Browser and loopback server were stopped. This audit does not validate real user success, physical touch behavior, provider retrieval, OCR or the retention hypothesis.

See the [cohort plan](cohort-plan.md) for available/absent measurement and the post-rollout procedure, and the [completion description](completion.md) for the implementation and draft ticket update.
