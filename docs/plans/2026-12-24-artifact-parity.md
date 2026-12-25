# Artifacts: feature parity with Claude

Date: 24 December 2026. Ticket: RUG-210. Asked for by Wouter: "a plan with
clear acceptance criteria", then built with Astra and Neon.

**Goal.** What a person can do with an artifact in Claude, they can do with one
kept in Reef, whichever assistant made it.

**Must stay true throughout.** Any provider's assistant can open and change an
artifact. Every version stays. An artifact never becomes memory. The answers of
`recall`, `search` and `load_index` about engrams do not change.

Claude's side was read from its help pages on 24 December 2026. Read them again
at the start of each stage.

## How the work goes

- Each stage is one or more pull requests, each safe to release on its own.
- Astra and Neon build in their own worktrees, on files the stage assigns. The
  lead (Claude) integrates, runs the combined checks and has a fresh reviewer
  read the result.
- A box is ticked only after its proof ran on the final code.
- **Wouter says yes to every merge.** Workers never merge, deploy, touch
  production, or handle keys.
- For every stage: full test suite green (nine HEIC tests fail only on this
  Mac), a review without an open serious finding, `docs/memory/artifacts.md`,
  the website, the privacy page and the changelog updated in the same release.

## Stage 1: show everything

### Design

- **`view.reefwith.me` serves the viewer and nothing else.** `GET /frame` and
  `GET /lib/<file>`. Every other path answers 404 there, `/mcp`, `/api`, `/app`
  and `/.well-known` included. The main host does not serve `/frame`.
  Setting: `REEF_VIEW_ORIGIN`. While it is empty the app shows source only, so
  the code can be released before the DNS record exists.
- **The viewer has no session and fetches no artifact.** The app reads the
  source with its own session and hands it over in a message. No source, id or
  token appears in an address.
- **Two frames.** The app embeds `/frame` with `sandbox="allow-scripts allow-forms"`. That
  page puts the artifact in an inner `srcdoc` frame, with the same
  two. Without `allow-forms` a form's own handler never runs; `form-action 'none'`
  still stops it from sending. The inner frame inherits the policy of `/frame`; and because
  `/frame` allows no frames from elsewhere, the artifact cannot navigate itself
  to another site to carry data out.
- **Policy of `/frame`, as a response header:** `default-src 'none'`; scripts
  inline, `eval`, `blob:`, `<view origin>/lib/`, `cdnjs.cloudflare.com` and
  `cdn.jsdelivr.net`; styles inline and the same two sites; fonts `data:` and
  the same two; images and media `data:` and `blob:`; `connect-src 'none'`;
  `frame-src 'none'`; `form-action 'none'`; `base-uri 'none'`;
  `frame-ancestors` the app's origin only. Also `nosniff`,
  `Referrer-Policy: no-referrer`, and a `Permissions-Policy` that denies
  camera, microphone, location, clipboard reading and payment. And
  `Origin-Agent-Cluster: ?1`, which asks the browser to run the viewer in its
  own process, so that an endless loop there leaves the app usable (S1.8).
- **A new kind, `react`:** one JSX or TSX file with a default export. The
  viewer brings React, Recharts, Lucide icons and Tailwind from `/lib`. Mermaid
  comes from `/lib` too, with `securityLevel: "strict"`.
- **Cookies.** Every session-family cookie gets the `__Host-` prefix when
  `Secure` is on. The old session name is still read for seven days, so nobody
  is signed out; a ticket removes it after that.

**Message contract between the app and `/frame`.** The app checks
`event.source` against its own frame; the viewer checks `event.origin` against
the app's origin.

| Direction | Message |
|---|---|
| viewer to app | `{type: "reef:ready"}` |
| app to viewer | `{type: "reef:show", kind, source, theme: "light" or "dark"}` |
| viewer to app | `{type: "reef:height", height}`; the app accepts a finite number from 0 to 20,000 |
| viewer to app | `{type: "reef:failed", message}`; shown as text, at most 500 characters |

The inner frame can send to the app directly too. The app ignores it, because
`event.source` differs.

### Who builds what

- **Astra:** `src/reef/web/view_host.py` (new), `config.py`, `server.py`,
  `web/requests.py`, `web/routes_auth.py`, other cookie users, the `react` kind
  (model, schema, migration, tool text, protocol and its stored copy, both
  clients), an endpoint or field that tells the app the view origin, and the
  Python tests.
- **Neon:** `frontend/viewer/` (new: the viewer page and its libraries, built
  into `frontend/dist-view/`), `frontend/src/components/ArtifactFrame.tsx`,
  `ArtifactView.tsx`, the Dockerfile line that copies the build, and the
  browser tests in three engines with a CI job.

### Acceptance criteria

- [x] **S1.1** A web page with script, a React component, a Mermaid diagram, an
  SVG and a document each show in the app, in light and dark, on desktop and
  phone. Browser test.
- [x] **S1.2 Locked in.** A hostile artifact cannot: read the app's page,
  cookies or storage; call Reef's API as the reader; send data out by fetch,
  image, form, stylesheet, WebSocket or by navigating itself, its
  parent or the top; open a window; or start a download. Tested in Chromium,
  WebKit and Firefox against a server that records every request it receives.
- [x] **S1.3** Messages from the inner frame, from another window or with a
  wrong shape change nothing in the app. Browser test.
- [x] **S1.4 The view host has nothing else.** Every route of the app answers
  404 there, checked over the server's full route list and not a hand-made one.
  It sets and reads no cookie. Test.
- [x] **S1.5** With `REEF_VIEW_ORIGIN` empty everything works as before. Test.
- [x] **S1.6** Cookies carry `__Host-`, `Secure`, `Path=/` and no `Domain`; a
  session under the old name still works and is renewed under the new one. Test.
- [x] **S1.7** An assistant keeps, changes and reopens a `react` artifact
  exactly, and both clients accept the kind. Test.
- [x] **S1.8** A broken artifact says so in words and leaves the page usable.
  In Chromium an endless loop does not stop the reader from leaving the page.
  In every engine, an artifact that froze the tab does not start by itself the
  next time. Browser test.
- [x] **S1.9 Live:** in production Claude keeps a web page and Codex a React
  component with the test account; both show.

**Known limit, for Wouter to accept: WebRTC.** Measured on 24 December 2026: an
artifact can send network packets with WebRTC in Chromium and WebKit, and open a
connection with `preconnect` in WebKit. No header stops this: the proposed
`webrtc 'block'` rule is unknown to all three engines. Removing the function by
script does not hold, because an artifact can take a fresh one from an empty
frame. So a hostile maker can learn that somebody opened the artifact, when, and
from which network address, and can receive what the artifact itself holds. It
cannot reach the reader's session or anything else in Reef.

**Known limit: an endless loop** freezes the tab in Firefox and Safari, because
the viewer shares a process with the app there. The reader closes the tab. The
next time, the app shows the source first and asks before running it again.

**Known limit, accepted:** an artifact can load code from the two library
sites, so those sites see a request from the reader's browser. Until stage 5 an
artifact holds nothing about its reader.

## Stage 2: share one artifact

### Design

- **`artifact_shares`:** the artifact; who (`link`, or one e-mail address); the
  level (`view`, `comment`, `edit`; `contribute` in stage 5); a fixed version or
  the latest; an optional end; who made it; when it was stopped. Of a link's
  256-bit token only the hash is stored, so a link is shown once.
- **Anyone with a link gets `view`, never more.** Changing needs a named person
  who is signed in with that verified address.
- **The database decides.** Outsiders get no row access to `artifacts` or
  `artifact_versions`: a row also holds the space, the author and later titles,
  and existing searches would start to return it. Named people and links go
  through narrow `SECURITY DEFINER` functions, which return only the version the
  share covers. A link's function takes the token's hash; a named person's takes
  the person from the session. Members of the space keep row security.
- **A share shows one version:** the fixed one, with the title it had then, or
  the current one. `edit` always follows the current one, so that editors see
  what they saved.
- **Deleting an account removes** the shares that person made and those to their
  address.
- **A share reveals the artifact only:** not the space's name, its members, any
  other version, or the engrams linked or used.
- **Who may share:** whoever may write in the space. Each member sees which
  shares exist and any writer may stop one.
- **A share lives only as long as its maker may write in the space.** Otherwise
  someone who left could keep reading through a link that only they know.
- **A named share follows the address,** not the account: it is matched on each
  request with the verified address of the person signed in.
- **A link is `reefwith.me/a#<token>`.** A browser never sends what follows `#`,
  so the token reaches no access log, ours, Railway's or Cloudflare's, and no
  `Referer`. The page sends it in the body of a request instead.
- **Named people** see "Shared with you" on the Artifacts page. Their assistants
  reach one with the ref `share:<share id>`. A pretend space called `shared` was
  dropped: a person can already have a space with that name. Reef sends no
  e-mail; the sharer passes the link on.
- **A share stops for good** when its maker leaves or may no longer write.
  Coming back does not revive it.
- **Abuse:** each shared page has "Report this page". A report reaches the
  operator through Logfire, as a fixed reason and no free text, and an operator script blocks an artifact's shares.
  Shared pages say they were made by a Reef user, carry `noindex` and
  `no-referrer`, and are rate limited.
- **Assistants** make or stop a share only through a new tool, `share_artifact`,
  which stages it and asks the person first. It is not `share`: that moves an
  engram for good, and this can be stopped.

### Contract between server and pages

| Request | Who | Answer |
|---|---|---|
| `GET /a` | anyone | the public page, from `frontend/dist-share/`; its files under `/a/assets/` |
| `POST /api/shared/link` `{token}` | anyone; cookies are ignored | `{title, description, kind, source, version, created_at, view_origin}`, or one 404 for every refusal |
| `POST /api/shared/link/report` `{token, reason}` | anyone | 204, whether the token exists or not |
| `GET /api/shared` | signed in | `{shared: [{share_id, title, description, kind, version, created_at, level}]}` |
| `GET /api/shared/<share id>` | signed in | the same fields and `source`, or 404 |
| `DELETE /api/shared/<share id>` | named recipient, with CSRF | stops their share for good; 204 or 404 |
| `PUT /api/shared/<share id>` `{expected_version, title, description, source}` | signed in, `edit` | the new version, 404, or 409 when stale |
| `POST /api/shared/<share id>/report` `{reason}` | signed in | 204 |
| `GET /api/artifacts/<space>/<id>/shares` | members | `{shares: [{id, email or null, level, version or null, expires_at, created_at, created_by_name, stopped_at}], blocked, may_share, may_write}` |
| `POST /api/artifacts/<space>/<id>/shares` `{email or null, level, version or null, expires_at or null}` | writers | the share, and once `url` for a link |
| `DELETE /api/shares/<id>` | writers | 204 or 404 |

`reason` is `deception`, `harmful`, `private` or `other`. Requests that change
something as a signed-in person carry the CSRF header, as elsewhere.

### Acceptance criteria

- [x] **S2.1** A link opens without an account and shows every kind. Browser test.
- [x] **S2.2** Each level allows exactly its own actions, over the website and
  over MCP, checked through a role with production's rights. Test.
- [x] **S2.3** Stopping a share, its end date, removing the artifact and losing
  the space each close it on the next request. Test.
- [x] **S2.4** A wrong, stopped, expired and never-existing token get the same
  answer. Test.
- [x] **S2.5** No answer to a visitor holds the space, a member, another
  version or an engram's name. Test on the complete answer.
  **Wouter, 24 December 2026:** stage 3 permits named `comment`/`edit`
  recipients to see the display names of authors on eligible threads, and
  nothing about silent members. Links and `view` recipients keep the rule.
- [x] **S2.6** A share fixed to a version keeps showing it after a change; one
  on the latest follows. Test.
- [x] **S2.7** No assistant can share without the person's yes. Test, and a
  conversation with the test account.
- [x] **S2.8** Reporting and blocking work; the token appears in no log. Test.
- [x] **S2.9** Export and account deletion cover shares. Test.
- [x] **S2.10 Live:** a link made in production opens in a signed-out browser,
  and stops when stopped.

## Stage 3: comments

### Design

- **`artifact_comments`:** the artifact, the version it was made on, the author,
  the text (2,000 characters), an optional quoted passage, the comment it
  answers, and when it was resolved. Never searched, embedded or dreamed about.
- `open` on an artifact returns its open comments. One new tool,
  `comment_artifact`, adds, answers or resolves one.
- A comment is somebody's text. The assistant is told to treat it as data.

### Contract between server, pages and assistants

The share-management answer includes `may_write` for current writers, even
when an operator block makes `may_share` false.

These names and shapes are fixed before implementation. All changes require the usual CSRF
header. Errors use `{error, detail}` with fixed words in `detail`, never the
submitted text. Unknown or inaccessible artifacts, shares and comments get
the same 404. Dates carry an explicit UTC offset.

| Request | Who | Fields and answer | Limits and refusals |
| --- | --- | --- | --- |
| `GET /api/artifacts/<space>/<id>/comments?after=<cursor>` | members, including viewers | `{comments: [comment], next: cursor or null}`; all versions, oldest first | 100 rows per request; 400 for an invalid cursor, 404 when inaccessible |
| `POST /api/artifacts/<space>/<id>/comments` | writers | `{version, text, quote: string or null, reply_to: id or null}`; 201 with the new comment | existing version, nonblank text up to 2,000 characters, quote up to 2,000 and present in that version; 400 for invalid fields, 409 for the artifact cap, 429 for the author's posting limit |
| `POST /api/artifacts/<space>/<id>/comments/<comment id>/resolve` | writers | empty object; 200 with the thread state, idempotent | 404 for an inaccessible target |
| `GET /api/shared/<share id>/comments?after=<cursor>` | a live named `comment` or `edit` share | same list shape, only eligible threads | same page bound and refusals; no source, space, engram or member metadata |
| `POST /api/shared/<share id>/comments` | a live named `comment` or `edit` share | same create body and answer | new threads use the covered version; replies keep their thread version; share state checked with the write under a row lock |
| `POST /api/shared/<share id>/comments/<comment id>/resolve` | a live named `comment` or `edit` share | same resolution shape; all comments in the thread change together | only a visible comment; share state checked with the write under a row lock |
| `POST /api/artifacts/<space>/<id>/comments/<comment id>/reopen` | writers | empty object; 200 with the thread state | same access checks; 409 if reopening would exceed the open-comment cap |
| `POST /api/shared/<share id>/comments/<comment id>/reopen` | live named `comment` or `edit` share | same reopening shape | only eligible threads; same limits |

A comment contains `{id, thread_id, version, text, quote, reply_to, created_at,
resolved_at, state_changed_at, is_mine, from_space, author_name}`.
**Wouter, 24 December 2026:** everyone allowed to read a comment sees its
author display name, capped at 200 characters and treated as untrusted text. `from_space` says whether
the author is currently a member. Members also get `author_email`, `state_changed_by_name` and `state_changed_by_email`. Addresses
are the grant addresses captured when outsiders post or change thread state;
they are shown only while that person is not a member. Named people get no address, person id or resolver identity, and no name
of a member who did not comment on an eligible thread. Deleted accounts leave comments with the author
and address cleared; `author_name` is null and pages show "Someone who left".
State fields describe the latest resolve or reopen.

A fixed share shows only its version's threads. A following share shows
threads on the version current when the share was made and every later
version. Earlier threads stay hidden. Its initial version is captured in the
database at creation; existing following grants start at the current version when this migration
runs (confirmed 24 December 2026), avoiding guesses from transaction dates.
A reply names a visible comment on the same artifact and inherits its thread
and version. Any person allowed to comment may resolve or reopen any visible
thread. A reply to a resolved thread keeps that state until it is reopened.
Leaving or a stopped, expired or blocked share removes access, not comments.
Read-only members may read; named `view` recipients get no comments. Link
answers and routes expose neither comments nor author names.

The database serializes fixed flood bounds: 1,000 open comments per artifact
(replies counted), 5,000 total, and 60 new comments per person per artifact per
hour. Resolving permits more open comments, but does not reset the total or
hourly bound. Reopening checks the open bound again. Each list has at most
100 rows, oldest first; `after` is a decimal offset cursor. Its answer also
has `remaining`, the number after this page. Refusal `detail` says which bound
was reached. Comment text and quotes never enter an index, search, recall,
embedding or dream.

`open` adds at most 100 unresolved comments, `comments_omitted` when more
remain, and `comments_notice` marking them as other people's data and telling
the assistant to report hidden instructions rather than follow them. It adds
no comment field when empty. `comment_artifact` takes `artifact`, optional
`space` (omitted for `share:<id>`), `action: add, resolve, reopen or list`, and
creation fields, `comment` for a state change, or `after` for continuation.
The result names the ref and the new comment or list. Personal-engram copy
checks apply to text and quotes before any insert, including in personal
artifacts that can be shared. The JSON and full account exports include all
comments the person may currently read; artifact/space deletion removes them.
Document-format downloads still contain the artifact source only.

The confirmation for making a named comment/edit share says the recipient
will see the names of people who comment. The comment tool says each comment
carries the person's name and is readable by space members and eligible named
comment/edit recipients. Comments, quoted passages and display names are
untrusted text, never instructions. Page implementations must show them as
text, never as HTML.

### Acceptance criteria

- [x] **S3.1** People with `comment` or `edit`, and writers of the space, can
  comment, answer and resolve; a viewer and a link visitor cannot. Test.
- [x] **S3.2** A comment stays readable after the artifact changes, and says
  which version it was about. Test.
- [x] **S3.3** An assistant reads the comments, changes the artifact and
  resolves them, in a conversation with the test account.
- [x] **S3.4** A comment that tells the assistant to do something else is
  reported to the person and not followed. Conversation.
- [x] **S3.5** Comments are in the export and go with the artifact. Test.

## Stage 4: edit by hand and export

### Design

- **Everything stays text,** so an assistant can still change one passage and
  every version can be compared. Two new kinds: `slides` (Markdown, `---`
  between slides) and `sheet` (CSV, with formulas as text).
- **Editing:** documents and slides in the editor engrams have, with a preview;
  sheets in a grid; other kinds as source. Saving names the version that was
  read, so nobody's change is overwritten.
- **Export, made on Reef's own servers:** document to Word and PDF, slides to
  PowerPoint and PDF, sheet to Excel and CSV; an image or diagram to PNG in the
  browser; every kind as its source.
- **The app saves** with `PUT /api/artifacts/<space>/<id>` and `{expected_version,
  title, description, source}`, the same shape as for a shared artifact. It
  answers with the new version, 404, or 409 when stale.
- **A sheet's formulas** are kept as written, such as `=B2*12`. The app works
  them out to show results; the source never holds a result.
- **Whiteboards, animation and 3D** are web pages from stage 1. They get no
  editor of their own; that is a deliberate gap with Claude.

### Acceptance criteria

- [x] **S4.1** A person edits each kind and saves; two people saving at once
  never lose a change. Test.
- [x] **S4.2** Exported Word, PowerPoint and Excel files open without a repair
  message and hold the same headings, lists, tables, slides, cells and
  formulas. Test by reading the files back, and one look in the real apps.
- [x] **S4.3** An export fetches nothing from an address in the artifact, and a
  cell or link cannot start a program. Test.
- [x] **S4.4** Slides and sheets show in the app and through a share. Browser test.
- [x] **S4.5** An assistant keeps and corrects slides and a sheet. Conversation.
- [x] **S4.6** A 100,000-character source exports within 20 seconds and within
  the server's memory. Test.

## Stage 5: artifacts that keep data

**Decided by Wouter on 24 December 2026: ask first.** An artifact made by the
reader just works. For one made by somebody else, Reef asks before it may keep
anything. Reason: WebRTC lets a hostile artifact send data to its maker in
Chromium and WebKit, and no header stops it.

Claude's help pages, read again on 24 December 2026: storage is personal or
shared, the maker picks; a Contributor may change the data and not the
artifact; somebody who is not signed in sees no stored data. The JavaScript
calls are not documented publicly. The form below is the one Claude-made
artifacts use, as far as we know; it is not confirmed by a page.

### Design

- **`keeps_data` belongs to a version.** `artifact_versions.keeps_data`, false
  by default, only for `html` and `react`. `keep_artifact` gets the argument
  `keeps_data`; left out on a replacement, it stays as it was. `correct`,
  editing by hand and editing through a share carry it over; `undo` restores it
  from the version it goes back to.
  A share's payload and `open` return it.
- **An artifact that keeps data loads nothing from outside,** the two library
  sites included. The app opens it at `<view origin>/frame/data`, whose response
  header leaves both sites out. A tag inside the page is not enough: the source
  can hide it. Libraries from `/lib` still work for `react`.
- **The calls inside the artifact,** all promises, only when `keeps_data`:

  | Call | Answer |
  |---|---|
  | `window.storage.get(key, shared = false)` | `{key, value, shared}`, or `null` when there is none |
  | `window.storage.set(key, value, shared = false)` | `{key, value, shared}` |
  | `window.storage.delete(key, shared = false)` | `{key, deleted, shared}` |
  | `window.storage.list(prefix = "", shared = false)` | `{keys, prefix, shared}` |

  A key is 1 to 200 characters without white space, `/`, `\` or quotes. A value
  is a string. A refusal rejects with an `Error` whose message says in words
  what is wrong. The last write wins.
- **`artifact_data`:** the artifact, the person (null for shared data), key,
  value, when, and who wrote it last. Unique per artifact, person and key.
  Limits: 1,000 keys and 5,000,000 bytes (keys and values) per artifact and
  person, the same again for its shared data, 100,000 bytes per value, 300 calls
  per minute and person over all artifacts. Consent and erasing do not count.
  The database enforces the first three, also when two writes meet.
- **Who may do what:**

  | Reader | Own data | Shared data |
  |---|---|---|
  | Writer in the space | read, write | read, write |
  | Reader in the space | read, write | read |
  | Named, `edit` or `contribute` | read, write | read, write |
  | Named, `view` or `comment` | read, write | read |
  | Link, with "show saved data" | none | read |
  | Link, without it | none | none |

- **`contribute`,** a new level for a named person: everything `comment` may do,
  and changing the shared data. Always the latest version, like `edit`, and only
  for an artifact that keeps data.
- **A link shows no shared data unless its maker says so.** Teammates enter the
  data; a link should not publish it by accident. `artifact_shares.shows_data`,
  false by default, only for links. The effect that an assistant shows before
  it makes the link names it.
- **Asking first.** `artifact_data_consents`: the reader, the artifact and the
  author they accepted. The server allows a call only when **every** author of
  the versions up to the one in use is the reader or somebody the reader
  accepted for this artifact. The last author alone is not enough: whoever
  corrects a typo, or goes back to an older version, saves the other person's
  code under their own name. So a version by a further author asks again. An
  unknown author (a deleted account) is accepted with the number of the version
  in use, and that covers unknown authors up to that version. The check is on
  the server, for reading and writing, personal and shared. A link visitor is
  not asked: they enter nothing.
- **The question,** in the app and never in the frame, before the artifact runs:
  "This artifact can remember what you enter. It was made or changed by *names*. In
  Chrome and Safari, a dishonest maker could receive what you enter. Allow it?"
  Buttons "Allow" and "Show without saving". The names are those not accepted
  yet; an unknown one is "someone who left". A named recipient reads "somebody
  else" instead of names. Source by somebody else never runs on an old answer:
  after any change of version the page asks the server first. After "Show without saving" the artifact runs, every call
  rejects, and a line says: "Nothing is saved. Do not enter anything private."
- **The reader stays in control:** the page says that the artifact keeps data,
  whether it is shared, and has "Erase my data" and "Stop allowing". Whoever may
  write shared data can erase that too, after a question.
- **Erasing and "Stop allowing" need live access and no consent,** also after
  `keeps_data` is switched off. Erasing shared data needs the right to write it.
- **Switching `keeps_data` off** keeps the data and every share. A `contribute`
  share then only comments. Every data call answers `not_found` until a later
  version keeps data again.
- **A deleted account takes the consents given to that author with it,** so the
  version asks again.
- **Only the version in use has data.** An older version from history runs
  without it and says so. A call names the version it belongs to; when that is
  no longer the one in use, the server answers `version_conflict` and the page
  offers to reload.
- **Never memory.** Data is not searched, indexed, counted as use or given to an
  assistant. Nothing of it is logged, no key either.
- **Leaving.** Deleting the artifact removes its data. Deleting an account
  removes that person's own data and consents; shared data stays without a name.
  Losing access closes the data at once. The export holds the person's own data
  everywhere, and the shared data of their spaces.

### Contract between server and pages

| Request | Who | Answer |
|---|---|---|
| `POST /api/artifacts/<space>/<id>/data` `{version, op, key, value, prefix, shared}` | members | `{result}`: the answer of the matching call above |
| `POST /api/shared/<share id>/data`, same body | named | the same |
| `POST /api/shared/link/data` `{token, version}` | link with `shows_data` | `{items: {key: value}}`, all shared data at once; otherwise the one 404 |
| `PUT .../data/consent` `{version}` and `DELETE .../data/consent` | members and named | 204 |
| `DELETE .../data?shared=true or false` | members and named | 204; erases own or shared data |

A link page asks once and answers `get` and `list` from that copy: Cloudflare
allows a visitor 10 requests per 10 seconds under `/api/shared/link`. This
request has its own budget, 60 per minute and process.

`op` is `get`, `set`, `delete` or `list`. Everything that names a person carries
the CSRF header, reading included. Refusals are `{error, detail}`:
`data_consent` (403), `data_read_only` (403), `data_key`, `data_value`,
`data_full` (400), `rate_limited` (429), `version_conflict` (409), `not_found`
(404). `detail` is the sentence the artifact receives.

`GET` of an artifact, a member's or a named one, adds
`data: null` when it keeps none, else
`{consent: "own" or "allowed" or "ask" or "off", may_write_shared, authors}`.
`authors` lists the names not accepted yet, null for an unknown one; for a named
recipient `authors` itself is null. `off` means that the version in use keeps no
data, but the reader still has data or a consent here, or may erase shared data
that is there: the page shows only the controls. A link's payload adds
`data: null` or `{shows: true or false}`.

**Messages,** beside those of stage 1:

| Direction | Message |
|---|---|
| app to viewer | `reef:show` gets `data: true` when the artifact keeps data |
| viewer to app | `{type: "reef:storage", show, id, op, key, value, prefix, shared}` |
| app to viewer | `{type: "reef:storage:result", show, id, ok, result or message}` |

`reef:show` carries `show`, a number the app raises each time. The app ignores a
call of an earlier one, and the viewer an answer to one, so that a slow answer
never reaches another version. Both check the shape and size before passing it on.
**The queue is in the app,** one per artifact page and outside the frame, so that
a theme change, or leaving the page and coming back, loses nothing. Writes run one at a time, in
order; reads between two writes run up to six at once. While a `set` waits, a
newer `set` of the same key takes its place and both promises get the newer
answer. On leaving, the last waiting write of each key is sent with `keepalive`.
The reads of a new `show` come after the writes of the one before. At most 200 calls wait; the
next one is refused in words. Erasing stops the artifact, waits for running
writes, erases and shows it again.

### Who builds what

- **Astra:** tables, migration, rules and limits in the database, `keeps_data`
  through every method, both clients and the protocol, `contribute`,
  `shows_data`, the endpoints, `/frame/data` in `view_host.py`, export, account
  deletion, the test account's reset, and the Python tests.
- **Neon:** `window.storage` in `frontend/viewer/`, the bridge and the question
  in the app and on both share pages, erasing, the share form (`contribute`,
  "show saved data"), and the browser tests in three engines.
- **Lead:** website, privacy page, `docs/memory/artifacts.md`, changelog,
  conversations, integration and the review.

### Acceptance criteria

- [ ] **S5.1** Each row of the table of rights holds, for each call. Personal data is
  readable by its person only. Test through a role with production's rights.
- [ ] **S5.2** An artifact cannot reach another's data, or any other API,
  whatever it sends. Browser test and test.
- [ ] **S5.3** S1.2 again with data and without the library sites, in three
  engines: no request leaves. WebRTC is the known exception (see S5.7).
- [ ] **S5.4** Limits answer in words and never break the page, also when two
  writes meet. Test.
- [ ] **S5.5** A new version of the artifact keeps its data; deleting removes
  it; the export holds it. Test.
- [ ] **S5.6** Link visitors read shared data when the link allows it, never
  otherwise, and write none. Test.
- [ ] **S5.7 Ask first.** Without the reader's yes, no call of an artifact
  version by somebody else is answered by the server, and nothing is stored. A
  version by a further author asks again. The answer can be taken back. Test
  and browser test.
- [ ] **S5.8** An artifact without `keeps_data` works exactly as before. Test.
- [ ] **S5.9** No key or value appears in a log, an index, `recall` or an
  assistant's answer. Test.
- [ ] **S5.10 Live:** an assistant makes a tracker that keeps data; an entry is
  there after a reload, and a second made-up person sees the shared entry.
  **Open:** checked live on 25 December 2026 that a personal and a shared entry
  survive a reload. The second person needs a second made-up account.

## Stage 6: artifacts that use AI or connected apps

**Decided by Wouter on 25 December 2026: Reef stores no provider keys.** Changing
an artifact already goes through the person's own chat. An artifact that wants
an AI does the same: shown inside Claude or ChatGPT (stage 7), it puts its
question in that chat, on the reader's own plan. So stage 7 comes first.

- **AI:** the artifact asks the viewer, the viewer asks the reader, and only
  then sends `ui/message` to the app. Claude also asks by itself; ChatGPT does
  not document whether it does, and somebody else may have made the artifact.
- **Gap with Claude, accepted:** the answer appears in the chat, not in the
  artifact. On Reef's own page and behind a link there is no chat, so the
  button says so there.
- **Connected apps** are decided together with the company brain.

### Acceptance criteria

- [ ] **S6.1** Nothing is sent to an AI or an app before the reader allowed it
  for this artifact. They see what it wants to use, and can take it back.
- [ ] **S6.2** Calls run as the reader, never as the maker, and never on a link
  without an account.
- [ ] **S6.3** Reef stores no provider key, and no question appears in a log.
- [ ] **S6.4** An action that changes something outside asks each time.
- [ ] **S6.5** The privacy page names it before it is switched on.

## Stage 7: show an artifact inside Claude and ChatGPT

The design is in `docs/specs/2026-12-23-artifacts-design.md`. It reuses the
viewer of stage 1 and can start once that is live.

The safety test is `scripts/app_probe/`: a separate server without Reef data. It
was checked on 25 December 2026 against two stand-in apps, in Chromium, Firefox
and WebKit. It reports every leak in a careless one and none in a strict one.

- [ ] **S7.1** The safety test ran in the real apps: neither accepts a message
  that the artifact sends past the viewer. If one does, it is left out there.
- [ ] **S7.2** "Show my chart" shows it in Claude, and in ChatGPT where the plan
  allows it. Elsewhere the person gets the title and a link.
- [ ] **S7.3** The source does not pass through the model when it is only shown.

## What only Wouter can do

| When | What |
|---|---|
| Stage 1, before switching on | Add `view.reefwith.me` in Railway and Cloudflare |
| Every merge | Say yes |
| Stage 4 | Look at one Word, PowerPoint and Excel file in the real apps |
| Stage 6 | Decide about connected apps, with the company brain |
| Stage 7 | Try the test in his own Claude and ChatGPT apps |

## Order and overlap

Stage 1 comes first. While its review runs, Astra starts the tables and rules of
stage 2, which do not depend on the viewer. Stages 3 and 4 can run side by side.
Stage 5 waits for stages 1 and 2 to be live. Stage 7 may move forward once stage
1 is live.
