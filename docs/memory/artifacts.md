# Artifacts

**Status:** built in December 2026 (RUG-204, step 1).

## What it does for a person

An assistant makes a chart, a diagram, a web page or a document. The person
asks to keep it. Any other assistant of theirs can then open it, change it, or
go back to an earlier version. Members of a shared space can do the same.

## How it works

An artifact lives in a space, like an engram, but **it is not memory**. Its
source is never searched, embedded, quoted by `recall` or read by a dream.
Facts in it that matter belong in an engram.

| The person says | What happens |
|---|---|
| "Keep this chart" | `keep_artifact` stores the exact source with a title and a description |
| "Open my budget chart" | `recall` finds it, `open` reads it |
| "Change the rent to 900" | `correct` replaces one exact passage |
| "Go back to yesterday's" | `open` with `as_of` gives `version_then`; `undo` restores that number |
| "Delete it" | `forget`, in two calls |

- **Versions.** Every change adds a complete version. The app may add and read
  versions, never alter them. Two changes at once wait for each other. A
  replacement on an old version is refused.
- **Sources.** A version may name the engrams it was made from, in the same
  space. `open` then says whether each is unchanged, changed, replaced or
  deleted. Opening an engram names the artifacts made from it.
- **Links.** An engram links to an artifact in its own space with
  `[title](artifact/<id>)`, as it links to a file. `open` on the engram lists
  them in `artifact_links`, with `missing` for one that is not there. `open` on
  the artifact names the engrams that link to it. That is read from the text
  each time, so nothing is stored and nothing can go out of date. `forget`
  names the engrams that link to it; `share` warns that the artifact stays
  behind.
- **On the website** Artifacts has a heading of its own beside Files, with a
  search and a filter by space. A space lists its artifacts, and an engram the
  ones made from it. The page of one artifact, `/app/s/<space>/artifact/<id>`,
  shows a preview, the source and the history, and can go back to a version or
  delete the artifact.
- **What the preview shows.** An SVG is loaded as an image, where a browser runs
  no script and fetches nothing. Markdown takes the sanitized route engrams
  take, but an image from another site becomes a link: loading it would tell
  that site who opened the artifact.
- **Web pages, React components and Mermaid diagrams** run in two locked frames
  from `view.reefwith.me`, a host that serves the viewer and answers 404 to
  everything else. The app hands the source over in a message, so the viewer has
  no session and no address holds a source or an id. While `REEF_VIEW_ORIGIN` is
  empty the app shows their source only. If an artifact froze the page, the app
  asks before it runs that version again.
- **React** is one JSX or TSX file with a default export. The viewer brings
  React, Recharts, Lucide icons and Tailwind.
- **Finding.** `recall` and `search` add at most three artifacts after their
  ordinary results. First come those whose title or description matches the
  words, in English or Dutch. Common words of either language do not count.
  Places left go to artifacts based on an engram
  in the answer. They take no place from engrams or files.
- **`load_index`** lists the ten latest per space, outside the index budget.
- **`catch_up`** names the 20 latest versions, with who and why. They take no
  place from engrams.
- **Privacy.** Row security decides who reads and who writes, as for engrams.
  Text copied from a personal engram is refused in a shared artifact. No
  title, description or source reaches a log.
- **Leaving.** Deleting a space deletes its artifacts. The full export holds
  every version.

The code is in `artifacts.py` (storage and search), `artifact_schema.py`
(tables and rights), `methods/artifacts.py` (what the tools do),
`web/view_host.py` (the viewer's host and its policy) and `frontend/viewer/`
(the viewer). `just test-viewer` tries to break out of it in three browsers.

## Limits

| What | Limit |
|---|---|
| Source | 100,000 characters |
| Title, description | 200 and 2,000 characters |
| Engrams named as sources | 20 per version |

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 22 Dec 2026 | Artifacts stay separate from engrams | Wouter | They are what was made, not what is known |
| 23 Dec 2026 | Naming sources is optional | Wouter | Not every artifact comes from memory |
| 23 Dec 2026 | No search by meaning | Design | It needs its own vectors and job; add it when real searches miss artifacts |
| 24 Dec 2026 | Engrams link to artifacts with ordinary Markdown links | Wouter | A link with a title keeps ids out of sight. The first design left links out because of those ids |
| 24 Dec 2026 | Artifacts stand beside Files on the website, not among the spaces | Design, after Wouter's question | A space decides who sees something; an artifact is something in a space |
| 24 Dec 2026 | Web pages will be shown from `view.reefwith.me`, in a locked frame | Wouter | A subdomain is enough once the session cookie is a `__Host-` cookie, which a subdomain cannot set. The host serves artifacts only |

## Known limits and open work

- There is no public link and no showing inside the assistant yet. The plan
  describes these as later stages.
- A hostile artifact can use WebRTC in Chromium and Safari to tell its maker
  that it was opened, and from which network address. No browser rule stops
  that. It cannot reach the reader's session or anything else in Reef.
- An endless loop freezes the tab in Firefox and Safari. In Chromium the app
  stays usable.
- A question in another language than the description may miss an artifact.
  The list in `load_index` covers part of that.
- A link always opens the latest version, and only within one space.
- `search` and `fetch` can read an artifact, not change one.

## Links

- Plan for parity with Claude: [`2026-12-24-artifact-parity.md`](../plans/2026-12-24-artifact-parity.md)
- Design: [`2026-12-23-artifacts-design.md`](../specs/2026-12-23-artifacts-design.md)
