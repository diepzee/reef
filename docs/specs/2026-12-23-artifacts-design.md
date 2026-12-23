# Artifacts, step 1: keep, find, edit, go back

Date: 23 December 2026. Status: draft, waiting for Wouter's approval. Ticket: RUG-204.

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
- A list or editor in the web app. The frontend will be redone.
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

## Done when

- Tests prove each failure above does not happen, including a read by someone
  outside the space, by a viewer who tries to write, and through production's
  own role.
- The private benchmark gives the same results before and after the third
  pull request, and a test shows that artifacts leave the ordinary results of
  `recall` unchanged.
- One test conversation in Claude and one in ChatGPT keep, find, change and
  restore an artifact made by the other.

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
