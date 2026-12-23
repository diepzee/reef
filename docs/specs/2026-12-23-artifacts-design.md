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
- Folders. An artifact can belong to an engram, which places it well enough.

## What would make it a failure

- An artifact's source shows up as memory: quoted by recall, embedded, or read
  by a dream.
- Someone outside the space learns that an artifact exists.
- An edit silently overwrites another assistant's edit.
- An artifact is missing from the export, or outlives its space.

## The design

### Storage

Two tables, both in Postgres.

- `artifacts`: `id`, `space_id`, `engram_id` (optional), `title`, `kind`,
  `description`, `version`, `created_at`, `updated_at`.
- `artifact_versions`: `artifact_id`, `number`, `title`, `description`,
  `source`, `message`, `author_id`, `channel`, `created_at`. The pair
  `artifact_id`, `number` is unique.

`kind` is `html`, `svg`, `mermaid` or `markdown`, and does not change.

The source goes in Postgres and not in object storage. It is text, it is
small, and one transaction then covers the artifact and its version. The
nightly database backup covers it too.

**Limits.** A source holds at most 200,000 characters. Every version is kept,
as for engrams. Neither counts toward a storage limit, because Reef has none.

### Access

- Both tables get forced row-level security, with the rules engrams have:
  members of the space read, members who may write write, viewers only read.
  A version follows its artifact.
- An artifact and its engram must be in the same space. The database enforces
  this. Deleting the engram clears the link and keeps the artifact.
- Deleting the space or the account removes its artifacts and all versions.
- Grants name all six roles, `rif_app` included, and a test checks them.
- The guard that refuses private text in a shared space also checks an
  artifact's title, description and source.

### Tools

One new tool. The others gain an `artifact` argument.

| The person says | What the assistant calls |
|---|---|
| "Keep this in Reef" | `keep_artifact(space, title, kind, source, description, engram?)` |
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

**Artifacts come back in their own list**, at most three, beside the ordinary
results of `recall`. They do not enter the ranking of engrams and files.
RUG-77 showed what a new kind of row does there: files pushed out engrams, and
right answers in the first five fell from 38 to 29 of 40. A separate list
cannot do that, and it leaves the search code's ranking alone.

`search`, which ChatGPT uses, returns one flat list by contract. Artifacts
come at its end.

`load_index` lists each space's most recently changed artifacts by title and
reference, at most ten, with the total. This also covers a question in another
language than the description, which matching words would miss.

Matching by meaning is left out. It needs its own vectors, a background job
and spending rules. Add it when real searches miss artifacts.

### Elsewhere

- **Export:** each version's source as its own file, plus a JSON file with the
  titles, descriptions, authors and dates.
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
and an account without artifacts gets the same answers as today.

## Done when

- Tests prove each failure above does not happen, including a read by someone
  outside the space, by a viewer who tries to write, and through `rif_app`.
- The private benchmark gives the same results before and after the third
  pull request.
- One test conversation in Claude and one in ChatGPT keep, find, change and
  restore an artifact made by the other.

## Left for later steps

- The viewer's domain, which step 2 needs.
- Which ChatGPT plan Wouter uses, and whether Claude on a phone shows MCP Apps
  screens. Both only matter for step 4.
