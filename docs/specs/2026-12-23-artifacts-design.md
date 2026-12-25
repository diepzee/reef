# Artifacts, step 1: keep, find, edit, go back

Date: 23 December 2026. Status: approved by Wouter on 23 December 2026. Ticket: RUG-204.

## Why

What an assistant makes for someone (a page, a chart, a diagram) lives inside
that assistant's app. Another assistant cannot open it, and it is gone when
the account is. Reef should be where it lives.

Wouter decided on 22 December 2026 that artifacts are separate from engrams.
The rest of this document is a proposal.

## Goals

- An assistant keeps an artifact, and another provider's assistant finds it
  later, gets the exact source back, changes it, and can go back.
- Engram search, recall and dreaming behave exactly as before.

## Not in this step

- Showing an artifact. The viewer on its own domain is step 2, a public link
  step 3, and showing it inside the assistant step 4.
- React, artifacts that store data, and sharing an artifact to another space.
- A list or editor in the web app. The frontend will be redone. **Changed on
  24 December 2026:** Wouter asked for the app to show artifacts. The list,
  previews, history and deletion are described in `docs/memory/artifacts.md`.
- Folders.

## What would make it a failure

- An artifact's source shows up as memory: quoted by recall, embedded, or read
  by a dream.
- Someone outside the space learns that an artifact exists.
- An edit silently overwrites another assistant's edit.
- An artifact is missing from the export, or outlives its space.

## The design

### Storage

Three tables, all in Postgres.

- `artifacts`: `id`, `space_id`, `title`, `kind`, `description`, `version`,
  `created_at`, `updated_at`.
- `artifact_versions`: `artifact_id`, `number`, `title`, `description`,
  `source`, `message`, `author_id`, `channel`, `created_at`. The pair
  `artifact_id`, `number` is unique.
- `artifact_sources`: the engrams a version is based on, if any. See "Sources".

`kind` is `html`, `svg`, `mermaid` or `markdown`, and does not change.

The source goes in Postgres and not in object storage. It is text, it is
small, and one transaction then covers the artifact and its version. The
nightly database backup covers it too.

**Limits.** A source holds at most 100,000 characters. Claude stops handing a
tool result to a screen at about 150,000 characters, and Claude Code cuts a
result at 25,000 tokens by default. A larger artifact could be kept but not
shown or read back. Raising the limit later is easy; lowering it is not. A
title holds at most 200 characters
and a description 2,000. Every version is kept, as for engrams.

### Access

- All three tables get forced row-level security, with the rules engrams have:
  members of the space read, members who may write write, viewers only read.
  A version follows its artifact. Nobody may change a stored version.
- A source and its artifact must be in the same space. The write policy
  enforces this, so the busy `engrams` table needs no new constraint. Deleting
  the engram empties the source row and keeps the artifact.
- Deleting the space or the account removes its artifacts and all versions.
- Grants name the `reef` roles only. That needs RUG-209 first: production still
  logs in as `rif_app`.
- The guard that refuses private text in a shared space also checks an
  artifact's title, description and source. It compares with personal
  engrams, as today. It does not compare with personal artifacts: sharing an
  artifact is not in this step, so keeping it again in the shared space is the
  only way to move it, and the guard would close that way. The tool's
  description tells the assistant to ask first.

### Sources

An artifact **may** be based on engrams. It does not have to be: a diagram
sketched in a chat has no source and is complete without one. Wouter decided
this on 23 December 2026. Astra, Neon and Claude each worked out the rest
independently and agreed on its core.

- The assistant names the engrams it used when it saves the artifact, each
  with the version it read. It leaves them out when there are none. It does not
  ask the person for them or look for some.
- They belong to a version of the artifact. `correct` keeps them. A full
  replacement keeps them unless it sends a new list; an empty list clears them.
  `undo` brings back the list of the version it restores.
- The version read matters: another assistant may change the engram between
  reading and saving, and what was read cannot be worked out afterwards.
- `open` on an artifact lists its sources and says of each whether it is
  `unchanged`, `changed`, `replaced` or `deleted`. `replaced` is checked
  separately, because an engram that another one replaces keeps its version. A
  deleted source keeps no name. Without sources there is no list and no notice.
- `open` on an engram lists the artifacts whose latest version names it.
- Sources are what the assistant said it used, not proof. The answer calls
  them that.
- A source must be in the artifact's own space. Links between spaces come when
  someone needs them; both ends must then be readable, counts included.
- Saving an engram does no extra work. Nothing is read from the source text,
  where `[[1,2],[3,4]]` is ordinary JavaScript.

Not chosen: a link in an engram's text, such as `[[artifact/<id>]]`. It puts
unreadable ids in notes, and the source list covers the main need. A decision
that cites one version of a chart would need it; that can be added later.

**Changed on 24 December 2026.** Wouter asked for links that work like Markdown
links. `[title](artifact/<id>)` shows a title and hides the id, which takes
away the objection. See `docs/memory/artifacts.md`.

### Tools

One new tool. The others gain an `artifact` argument.

| The person says | What the assistant calls |
|---|---|
| "Keep this in Reef" | `keep_artifact(space, title, kind, source, description, based_on?)` |
| "Make it completely different" | `keep_artifact(..., artifact, expected_version)` stores a new version |
| "Change the chart to weekly" | `correct(space, artifact, old_text, new_text, message)` |
| "Open my budget dashboard" | `recall` or `search`, then `open` |
| "Go back to yesterday's version" | `undo(space, artifact, version?)` |
| "Delete it" | `forget(space, artifact)`, in two calls as today |

`correct` answers the ticket's question about editing a part. The assistant
sends the changed passage and not the whole source again.

A full replacement needs `expected_version`, so it cannot overwrite an edit
the assistant has not seen. `undo` stores the old source as a new version, as
it does for engrams.

An artifact's reference is `<space>/artifact/<id>`. Engram paths end in `.md`
and an id does not, so the two cannot be confused. `open` returns the latest
source as data, or with `as_of` the source at that moment.

### Finding one

Search matches the title and description, never the source.

**Artifacts come after the ordinary results of `recall`**, at most three, with
`kind: artifact`. They take no place from engrams or files and never enter
that ranking. RUG-77 showed what a new kind of row does there: files pushed
out engrams, and right answers in the first five fell from 38 to 29 of 40.
An artifact based on an engram that `recall` returns comes along too, so a
question about the budget leads to its chart. Artifacts found by their own words
go first, and the limit of three covers both.

`recall` answers with a list, so a separate field would change its shape for
every assistant; adding at the end does not.

`search`, which ChatGPT uses, does the same, and `fetch` returns an artifact's
source by its id. `brief` stays engrams only.

The first `load_index` answer gets an `artifacts` field: per space the ten
most recently changed, by title and reference, with the total. It is left out
when there are none. It stays outside the index budget, so an artifact never
pushes an engram out of the index. This also covers a question in another
language than the description, which matching words would miss.

Matching by meaning is left out. It needs its own vectors, a background job
and spending rules. Add it when real searches miss artifacts.

### Elsewhere

- **Export:** the full dump holds each version's source as its own file, plus a
  JSON file with the titles, descriptions, authors and dates. The JSON export
  holds the current source.
- **`catch_up`:** artifacts made or changed, with who and when.
- **Dreaming:** no change. It reads engrams, and nothing here is one.
- **Test account:** the reset removes artifacts.

## Approaches not chosen

- **Store it as a file and add versions to files.** Files pass through text
  reading and vectors, so the source would become searchable memory.
- **A second tool for editing and one for going back.** The person's words are
  the same as for engrams, so the same tools should answer them. Every extra
  tool also costs every conversation some room.
- **One ranking for everything.** See "Finding one".

## Building it

Three pull requests, each safe to release on its own.

1. Tables, access rules, limits, deletion and export.
2. `keep_artifact`, and `open`, `correct`, `undo` and `forget`.
3. `recall`, `search`, `load_index`, `catch_up` and the operating protocol.

There is no switch. Until the second one ships nobody can make an artifact,
and an account without artifacts gets the same answers as today. Between the
second and the third an artifact can be kept but not found, so the third
follows the second on the same day.

## Acceptance criteria

Step 1 is done when every box is ticked. A box is ticked only after its proof
has run and passed on the final code. "Test" means an automated test in the
repository; plan task numbers are in brackets.

### Keeping and changing

- [x] **A1. Exact source.** What `open` returns equals what was kept, character
  for character: trailing spaces, CRLF, emoji and `</script>` included. Test [2, 4]
- [x] **A2. Every version stays.** After a change, the old source, title and
  author can still be read. Nobody can alter a stored version. Test [1, 2]
- [x] **A3. No lost edits.** Two replacements at once: one succeeds, the other
  gets `version_conflict`. Two corrections of different passages at once: both
  are kept. No version number is used twice. Test [2, 4]
- [x] **A4. Going back works.** `undo` stores the old source, title and sources
  as a new version. Test [4]
- [x] **A5. Bad input is refused in plain words and stores nothing.** Too long,
  empty, a NUL character, an unknown kind, a passage that occurs twice, an id
  that does not exist. Never a database error. Test [2, 4]
- [x] **A6. Deleting takes two calls,** and a confirmation for one artifact
  cannot delete another. Test [4]
- [x] **A7. Sources are optional.** Without them there is no list and no notice.
  With them, each says `unchanged`, `changed`, `replaced` or `deleted`. Test [2, 4]

### Finding

- [x] **F1. Found by title and description,** in English and Dutch, and through
  an engram it is based on. Test [6]
- [x] **F2. Memory search does not change.** The ordinary results of `recall`
  and `search` are the same with and without artifacts, in the same order. At
  most three artifacts follow. Test [6], and the private benchmark gives the
  same results per question before and after [8]
- [x] **F3. The index lists the ten latest per space** and loses no engram to
  them. Test [7]
- [x] **F4. No artifacts, no difference.** `load_index`, `recall`, `search`,
  `open` and `catch_up` answer such an account exactly as today, apart from
  the protocol text. Test [4, 6, 7]

### Privacy and safety

- [x] **P1. Outsiders learn nothing.** They get the same answer for an artifact
  they may not see as for one that does not exist. Test, through a role with
  production's rights [1, 4, 6]
- [x] **P2. Viewers can read and cannot write.** Test [1, 2]
- [x] **P3. Private text stays private.** Text copied from a personal engram is
  refused in a shared artifact's title, description and source. Test [2]
- [x] **P4. A source never becomes memory.** Keeping, changing and restoring
  makes no engram, vector, job or usage record, and a word that is only in the
  source finds nothing. Test [4, 6]
- [x] **P5. No content in logs.** Title, description and source appear in no
  log, trace or audit record. Test [2, 4]

### Leaving

- [x] **L1. Deleting is complete.** Deleting the space, the account or the test
  account's data leaves no row behind. A shared artifact survives its author.
  Test [3]
- [x] **L2. The export is complete.** The full dump holds every version, byte
  for byte, under safe file names. The JSON export holds the current source.
  Nobody else's artifacts are in it. Test [3]

### In production

- [x] **R1. Each pull request** has green checks and a review by a fresh
  reviewer with no serious finding left open. The full test suite passes, apart
  from the nine HEIC tests that fail only on this Mac.
- [x] **R2. Live after each merge:** the migration is in the log, `reef_app` can
  read the three tables, and `load_index` and `recall` work.
- [x] **R3. Two providers, both ways.** With the made-up test account, Claude
  keeps a chart and ChatGPT finds it, changes one value and goes back; then the
  other way round. Sources and version numbers are exact. If ChatGPT offers
  only `search` and `fetch`, Codex does the changing and the ticket says so.

R2 and R3 need Wouter's yes for each merge. Everything else can be reached on
the branch.

**Result, 24 December 2026.** #361, #362 and #363 are live and checked. For R3,
Claude Code and Codex worked on each other's artifact in production, each step
in a new conversation. Claude kept a Mermaid chart; Codex changed one value and
went back. Codex kept an SVG chart; Claude did the same. Both ended at version
3 with the values of version 1. Codex limited to `search` and `fetch`, the two
tools ChatGPT may be limited to, also found and read the chart. On 25
December Codex also kept a chart and changed it from a new conversation, and it
opened in Reef. Wouter accepted Codex as the proof for R3. The ChatGPT app
itself was not tested; the safety test of step 4 opens one there.

## Showing an artifact inside the assistant (step 4)

Checked on 23 December 2026 against the MCP Apps specification (stable
2026-01-26 and the draft), the documentation of Claude and ChatGPT, and a
local test. None of it is built in step 1. It changes one thing there: the
size limit above.

**What the specification asks for.** A tool names one fixed screen, and the
app may fetch it before the tool runs. The content arrives later, as the
tool's input or result. So Reef ships one viewer and passes the source to it.

**Showing needs its own tool.** The screen is tied to a tool, not to one
result. If `open` had a screen, every engram would open one too. Step 4
therefore adds a tool such as `show_artifact`. The source goes to the viewer in
`_meta`, which both the specification and ChatGPT keep away from the model;
the text part says what is shown.

**The artifact runs in a locked inner frame**, never in the viewer itself. The
viewer may call Reef's tools as the reader, and a co-member wrote the artifact.
A local test used the policy the specification prescribes, with no inner
frames allowed, and an inline (`srcdoc`) frame with only `allow-scripts`:

| | Chromium 161 | WebKit 27.2 | Firefox 162 |
|---|---|---|---|
| The artifact runs | yes | yes | yes |
| Reads the viewer's page or storage | no | no | no |
| Sends data to another site, by request, image or navigation | no | no | no |
| Sends a request to the viewer's own address | yes | no | yes |
| Sends a message straight to the app around the viewer | yes | yes | yes |

- The viewer must give the inner frame its own policy that also blocks the
  viewer's address.
- The app must ignore messages that do not come from the viewer itself. It can
  tell them apart, but whether Claude and ChatGPT do is not documented. Test
  this in both before building; if either accepts one, do not ship step 4 there.
- Neither documents inline frames. A frame from Reef's own viewer domain is no
  way out: Claude allows embedded sites in custom connectors only for a limited
  set of organisations, and ChatGPT reviews them extra strictly.

**Where it shows.** Claude: web, desktop, iOS and Android, for all users.
Claude Code: text only. ChatGPT: custom servers on the web only, and documented
for Business, Enterprise and Edu.

**Already there:** the FastMCP version Reef uses (3.4.16) can declare screens.

**The order of the steps may change.** Showing an artifact in Claude does not
need the viewer domain of step 2. If the test in the real apps passes, step 4
can come first. Decide after step 1.

## Left for later steps

- The viewer's domain, which step 2 needs.
- Which ChatGPT plan Wouter uses. It decides whether ChatGPT can change
  artifacts and show them.
