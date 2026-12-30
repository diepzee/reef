# Website to first answer

RUG-237 extends the existing RUG-187 Connect guide and Add files page. The website keeps its existing typography, palette, motion and layout (Persuade); the app keeps its existing controls and stepper (Operate). First success takes one assistant. A second assistant remains optional after the person checks the answer.

## Public link contract

Use a relative app URL with one `entry` parameter. `frontend/src/activationEntry.ts` owns the frontend vocabulary; the backend acquisition parser must use the same list. Entry is attribution and a suggested workflow, never access, identity, a space invitation or an instruction to an assistant.

| Entry | Destination from `/app?entry=…` | Starting point |
| --- | --- | --- |
| `home` | `/app/connect` | Save a private fact |
| `guide-claude`, `directory-claude` | `/app/connect` | Claude |
| `guide-chatgpt`, `directory-chatgpt` | `/app/connect` | ChatGPT |
| `directory-mcp` | `/app/connect` | Other MCP client |
| `guide-pdf` | `/app/add` | Add a file, then check its answer |
| `guide-shared-context`, `invitation` | `/app/connect` | Start privately; sharing stays explicit |
| `example-trip` | `/app/connect` | Bring a trip detail of your own; no public template is promised |
| `compare-native-memory`, `compare-alternative` | `/app/connect` | Save a private fact |

Direct URLs to `/app/connect?entry=…` and `/app/add?entry=guide-pdf` also work. A real invitation must retain its existing `/app/invited/:spaceId` route: the `invitation` token alone grants and accepts nothing.

An assistant entry still presents the named assistant's connection instructions when an existing account has already completed setup. A past call by another assistant is not proof that this one is connected. The person continues explicitly after checking the instructions.

No entry parameter means direct traffic and normal Home. Invalid, empty, repeated and retired tokens use ordinary setup with a recovery message. Login and ended-session URLs reduce activation query strings to a recognized token or the literal `entry=unknown` marker, so the backend can distinguish unknown from direct without storing arbitrary input. `unknown` is a classification marker, not an accepted workflow token. Fragments and unrelated activation query parameters are dropped from auth return paths.

There is no pending entry in browser storage, no expiration timestamp and no user content in entry URLs. Stable public workflow tokens remain usable later. Old or expired stored intents cannot override a new visit. Expired authentication state is a separate backend concern: retry the same safe app path through login/join. Existing account-scoped assistant preferences are retained; choices made within an entry are scoped by account and that fixed entry. No draft text or filenames are added to storage by this handoff.

## File handoff

The PDF entry uses the current Add files permission and destination chooser. Personal remains the private default, and shared uploads retain the existing visibility warning. After a Personal upload, “Ask about your file” opens Connect with the same token. Cancellation, upload retry, reading delay and a fact fallback keep this link available.

Connect reads the authenticated Personal file listing, offers readable/partly-readable files and selects the newest initially. The person can inspect the original and choose another source; older results can be loaded. This avoids putting a private file reference in a tracking URL or persisting one across accounts. Refresh reconstructs the source choices from the server. It does not preserve a particular older selection across a full reload: the newest readable source is shown again for explicit inspection.

Waiting, unreadable or unavailable files never become an answer source. “Check files again,” Add a file, and the existing private fact form provide recovery. The existing fresh-chat question, source comparison, negative-answer retry and second-assistant offer are reused. The PDF first-answer guide uses Personal; an upload deliberately sent to a shared space keeps the existing “Open space” path rather than claiming that a different Personal file is that upload.

## Integration and validation

Backend C must retain the validated complete app path through login, admission/join, cancellation and retry. Backend B supplies strict entry parsing and `onboarding.start(cookie, entry=…)`; root owns passing the parsed return-path token to that call. No backend code is included here. Check that C's conditional website admission copy remains accurate for cohort-limited access; the static hero only says availability may require an invitation. No production admission setting was read or changed.

Frontend checks use synthetic data and mocked APIs, including auth return redirects. They cover signed-in entry, signed-out cancellation/retry, saved fact → question → source comparison → answer check, optional second assistant, upload cancel/retry, delayed reading, refresh, unknown/repeated hints and obsolete stored intent. Screenshots were inspected at 1280 and 390 CSS pixels; no horizontal overflow was found. These checks do **not** prove provider login, new-account admission, actual OCR/recall, backend attribution or a real assistant's useful answer. Root must run those with the combined B/C changes and an isolated synthetic backend account. The ten uncoached real-user trials still belong to the existing RUG-187 pilot.
