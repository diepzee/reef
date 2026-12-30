# Reef for iPhone

Native SwiftUI app for capturing, finding and using your Reef content on iPhone, developed in the existing diepzee/reef monorepo.

## Outcome

Make Reef a natural destination on the phone: open a document in Mail or Files, choose Share → Reef, choose a space and folder, and save it. The original becomes available to the user's connected assistants through the existing Reef backend. People can also search, read and edit their content directly in the app.

Status: project plan. Swift/SwiftUI and the existing Reef monorepo are agreed directions. App implementation, delivery dates and App Store submission are not scheduled. Eight standalone Linear backlog tickets now hold the implementation plan. Project grouping is deferred at the user's request.

## Direction and rationale

Build the iPhone app in Swift and SwiftUI, including a native Share extension. Keep the web app available. Reuse Reef's backend, data model, permissions, search, extraction and account storage rules; do not duplicate that business logic on the device.

A native client gives direct control over sharing into Reef, file transfers, secure credentials, navigation, editing, accessibility and platform integration. Capacitor was considered to reuse React screens. The selected direction prioritizes the iPhone experience, accepting a second interface to maintain. Agents reduce implementation effort; shared API contracts, review and real-device testing remain necessary.

## Monorepo organization

Use the existing `diepzee/reef` repository. Extend its current layout so the backend, web app, native app, command-line clients and contracts can be reviewed together. Existing deployed paths remain stable; a broad directory migration is not a prerequisite for the iPhone app.

The following is the target layout. Existing directories are marked; new paths are planned and will be created with working code rather than empty placeholders.

```text
src/reef/                         Existing Python backend, MCP, HTTP API and worker
frontend/                         Existing React web app
clients/python/                   Existing Python CLI
clients/ts/                       Existing Node CLI
apps/ios/                         New native iPhone application
  Reef.xcodeproj/                 App, Share extension, unit and UI test targets
  Reef/                          SwiftUI screens, navigation and composition
  ReefShare/                     Native Share extension and incoming-content flow
  Packages/ReefCore/             Local Swift package used by app and extension
    Sources/                     API transport/models, credentials and queue primitives
    Tests/                       Package tests and shared fixture checks
  ReefTests/                     App integration tests
  ReefUITests/                   Simulator UI tests
contracts/http/                  New versioned HTTP schemas and compatibility notes
  reef.openapi.yaml              Reviewed contract for supported client endpoints
  fixtures/                      Synthetic requests, responses and error scenarios
  README.md                      Ownership, validation and compatibility policy
tests/                            Existing backend tests; add HTTP contract coverage
.github/workflows/                Existing CI; add iOS and contract jobs
Justfile                          Existing entry point; add iOS/contract recipes
docs/specs/                       Product and architecture decisions
```

### Boundaries and shared code

- The backend owns authorization, space ownership, storage charging, search and extraction. Native client checks help the user but never replace server enforcement.
- SwiftUI screens belong to the app. The Share extension stays small and shares tested Swift code through the local `ReefCore` package. Use explicit app-group/Keychain entitlements for handoff; sharing source files does not share app runtime state.
- Python, TypeScript and Swift share API contracts and synthetic fixtures, not a forced common implementation language. Do not copy backend business rules into Swift or create a separate network service for iOS.
- Define the supported HTTP surface before generating clients. The current backend must be checked against the contract; a hand-written schema alone is not proof of compatibility. Decide which models benefit from generation during foundation work and make any generation reproducible.
- Store documentation and design decisions beside code. Keep signing credentials, provisioning secrets, real account tokens and private test documents outside the repository. Use synthetic fixtures in CI.

### Changes, compatibility and releases

A feature that changes the API and iPhone behavior should normally have one PR containing its contract, backend, native implementation and tests. UI-only changes can remain local to the app. Split agent tasks by file/module ownership and coordinate contract changes before parallel implementation.

One repository does not mean simultaneous deployment. Installed iPhone apps will lag behind the server. Prefer additive changes, test older supported client behavior, and document a minimum supported API/client policy before launch. Server deployment must not require every installed app to update immediately.

Keep the current server/web/CLI release process and add a separate iOS build, TestFlight and App Store release path. Native marketing versions and monotonically increasing build numbers are managed for iOS; do not make a server patch automatically publish an app. Record the source commit and compatible API contract in each native build. Choose the iOS tag/version convention before the first TestFlight release.

### CI and developer workflow

- Backend changes run the existing Python, migration and permission checks. Web changes run the existing frontend and browser checks.
- iOS changes build and test on a pinned macOS/Xcode environment, including the Share-extension target. Linux contributors can still run backend and web checks without Xcode.
- Contract or relevant server API changes run provider validation plus affected web/native consumer tests using shared fixtures. Cover authentication/revocation, permissions, folder placement, upload errors, storage limits and conflict responses.
- Add clearly named root commands for iOS build/tests and contract validation, keeping the existing development setup usable.
- Route CI by affected paths only when dependencies are explicit. A stable required gate must fail if a required selected job fails, is cancelled or never runs; path filtering must not turn a failed check into a green skip. Update deployment watch paths as part of this work so native-only changes do not needlessly redeploy server services.
- Signing and distribution happen in a separate protected release workflow. Ordinary pull-request tests do not need production signing credentials. Simulator checks supplement, rather than replace, the real-iPhone capture and editing scenarios.

## First release

- Capture supported files, links and text from the app and from other apps' share sheets. Accept only the content the source app actually supplies; receiving an assistant attachment is not guaranteed by installing Reef.
- Choose an allowed space and folder, add an optional description, and show who can access content before uploading into a shared space.
- Preserve original files. Use the existing extraction pipeline so assistants can find supported content. Clearly distinguish queued, uploading, processing, ready and failed states.
- Keep a durable local upload queue with progress, explicit retry/cancel and cleanup. Avoid duplicates after an uncertain network response. Reconcile results after suspension or relaunch; implement background transfers within iOS constraints. Do not promise uninterrupted work after force-quit or indefinite background execution.
- Provide native mobile sign-in with credentials in Keychain, persistent sessions and revocation through Settings. Revocation must stop future authenticated work, including queued uploads. Optional Face ID protects local access; it does not replace server authentication or authorization.
- Browse spaces and folders, search, read notes and supported file previews, create and edit notes. Preserve unedited Markdown and text typed during a save. Handle edits from another client without silent data loss.
- Show storage usage and useful refusal messages. Respect the current 5 GB account allowance across owned spaces and the 100 MB per-file transport limit. Resumable or larger individual transfers require explicit backend work; a native client does not remove that ceiling.

## Delivery milestones

### 1. Native foundation and mobile access

Add `apps/ios/`, the app and Share-extension targets, local `ReefCore` package, HTTP contracts, shared fixtures and affected-path CI in the existing repository. Review current API coverage and implement the mobile authentication contract. Establish navigation, credential storage, deep-link handling and device revocation. Document local commands and supported API compatibility before generating client models.

Exit: a fresh checkout can build and test the native targets using documented commands; the existing backend/web workflow still works. Contract checks cover server and native behavior. A signed-in iPhone can load only authorized spaces, survives ordinary relaunches, and loses server access after revocation. Test missing connectivity and expired sessions.

### 2. Capture and reliable uploads

Build the Share extension, app/extension handoff, space/folder chooser, local queue and native file transfer flow. Add backend idempotency or resumability only where required by the agreed transfer design. Cover privacy and cleanup of queued local files.

Exit: a synthetic document shared from Mail or Files reaches the selected folder intact and is found through Reef after processing. Switching apps, interrupted connectivity, retry, cancellation, quota refusal and revocation produce clear results without silent loss or duplicate items. Verify shared-space visibility and checksum equality.

### 3. Find, read and edit

Build native browsing, search, reading, supported previews and note editing. Show storage and device settings. Define useful behavior while offline without implying full offline synchronization.

Exit: the principal daily flows work on a real iPhone with keyboard, paste, selection, undo, Dynamic Type and VoiceOver. Web and iPhone clients agree on permissions, folder placement, content and storage totals.

### 4. TestFlight and App Store

Use the separate iOS release workflow to distribute a traceable TestFlight build, test real-device capture and editing, resolve release-blocking findings, and prepare App Store metadata, privacy declarations and reviewer access. Validate a new server version against the oldest supported native client contract. Audit applicable account-deletion and distribution requirements before submission.

Exit: documented device test evidence, no unresolved loss or access defects, and a reviewed submission package. App Store submission and publication require a separate release decision; approval by Apple is an external outcome.

## Linear work items

The user chose standalone tickets first, with project grouping deferred. Each ticket contains scope, acceptance criteria and completion requirements; blocking dependencies are linked in Linear.

1. **Establish native targets and monorepo CI** — app, Share extension, local Swift package, developer commands and reliable required checks. Milestone 1; foundation for all native work.
2. **Define HTTP contracts and native device access** — schema/fixtures, provider and consumer checks, mobile authentication, Keychain storage, revocation and compatibility policy. Milestone 1; depends on the foundation.
3. **Capture into a chosen space and folder** — Share extension and in-app entry, supported incoming types, destination selection and shared-space visibility. Milestone 2; depends on device access.
4. **Persist and reconcile native uploads** — local queue, transfer handoff, retry/cancel, idempotency, interruption recovery, quota feedback and processing status. Milestone 2; develops against the agreed capture and API contracts.
5. **Browse, search and preview Reef content** — native spaces/folders, search results and supported read/preview flows. Milestone 3; depends on API contracts and device access.
6. **Create and edit notes without data loss** — native editing, save progress, draft preservation and conflicts with web edits. Milestone 3; depends on reading and versioned save contracts.
7. **Expose account storage and device controls** — storage totals, session/device list, revocation and optional local Face ID. Milestone 3; reuse server policy.
8. **Validate on devices and prepare distribution** — accessibility, real capture/editing scenarios, compatibility matrix, signing, TestFlight feedback and App Store package. Milestone 4; release remains a separate decision.

## Acceptance scenarios

1. Share a PDF from Files into a chosen personal folder; confirm the original bytes and searchability through a connected assistant after extraction.
2. Share a photo, video and URL within supported limits; show precisely what was supplied and retained.
3. Upload to a shared space and verify both the visibility explanation and charging the space owner's allowance once.
4. Interrupt a transfer, switch apps and relaunch; reconcile the queue without silently losing or duplicating the file.
5. Revoke the device while a transfer is queued; prevent subsequent authenticated requests and explain the required sign-in.
6. Edit the same note from web and phone; preserve local text and surface a conflicting remote edit.
7. Reject unsupported content, files above the transport ceiling and exhausted owner capacity with an actionable explanation.

## Boundaries

The first release targets iPhone. Android, a dedicated macOS app, a tailored iPad interface, widgets, Shortcuts/Siri, full offline editing/synchronization and feature-for-feature coverage of every web screen are deferred. Account-wide storage policy stays on the server. No video transcription or automatic access to another app's private attachments is implied.

For unsupported content views, decide whether to provide a safe preview or open the existing web view. Do not execute arbitrary stored content in a privileged native context.

## Decisions to settle before implementation

- Minimum iOS version, distribution identity, bundle identifiers and signing setup.
- Native login and session lifecycle, Keychain/access-group setup, Share-extension handoff and app-link configuration.
- Required API additions, error contracts, retry/idempotency and background-transfer reconciliation.
- Local retention and cleanup policy, behavior when device access is revoked, and optional Face ID.
- Initial note-editing scope, supported previews and treatment of offline or conflicting edits.
- Real-device coverage, supported client/API window and the iOS version/tag convention for independent releases from the monorepo.

## Planning decisions recorded

- Native SwiftUI replaces the earlier Capacitor recommendation because direct control of the iPhone experience is the priority; agents help with the additional interface maintenance.
- The user chose a monorepo. The native app, contracts and supporting backend changes therefore live in the existing Reef repository, with independent deployment and distribution.
- Existing source directories stay in place to avoid making unrelated build and deployment migrations part of the native-app foundation.

## Execution and completion records

Use agents for bounded implementation and review tasks, with clear ownership and shared API contract tests. Real-device interaction evidence is required alongside automated tests. Each completed Linear issue must describe what shipped, how it was implemented, validation evidence, and every deviation from the original proposal with its reason.

Related groundwork: RUG-224 (app uploads and assistant upload links), RUG-227 (5 GB accounting, larger-file transport and original-file restoration), and PR #419 (remembered devices and revocation). Confirm current deployment and package-release states when implementation starts.

## Created tickets

- [RUG-228: iPhone: establish native targets and monorepo CI](https://linear.app/rugvin/issue/RUG-228/iphone-establish-native-targets-and-monorepo-ci)
- [RUG-229: iPhone: define API contracts and native device sign-in](https://linear.app/rugvin/issue/RUG-229/iphone-define-api-contracts-and-native-device-sign-in)
- [RUG-230: iPhone: share files and links into a chosen space and folder](https://linear.app/rugvin/issue/RUG-230/iphone-share-files-and-links-into-a-chosen-space-and-folder)
- [RUG-231: iPhone: persist and reconcile uploads without losing originals](https://linear.app/rugvin/issue/RUG-231/iphone-persist-and-reconcile-uploads-without-losing-originals)
- [RUG-232: iPhone: browse, search and preview Reef content](https://linear.app/rugvin/issue/RUG-232/iphone-browse-search-and-preview-reef-content)
- [RUG-233: iPhone: create and edit notes without data loss](https://linear.app/rugvin/issue/RUG-233/iphone-create-and-edit-notes-without-data-loss)
- [RUG-234: iPhone: show account storage and manage device access](https://linear.app/rugvin/issue/RUG-234/iphone-show-account-storage-and-manage-device-access)
- [RUG-235: iPhone: validate on real devices and prepare TestFlight and App Store release](https://linear.app/rugvin/issue/RUG-235/iphone-validate-on-real-devices-and-prepare-testflight-and-app-store)
