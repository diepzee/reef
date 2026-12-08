# Links: wiki links, typed links and replaced engrams

**Status:** live. Wiki links since 18 November 2026 (PR #128); typed links
and "replaces" in search since 27 November 2026 (PRs #196, #199).

## What it does for a person

- A `[[wiki link]]` in an engram connects it to another engram. The web
  app and `open` show what links to an engram (backlinks).
- An engram can say that it **replaces**, **contradicts**, is **about**,
  or is **part of** another. "Replaces" is the one that changes behaviour:
  when a new contract replaces the old one, search shows the new one where
  the old one stood, and the old one says what replaced it. Nothing is
  deleted.

## How it works

### Wiki links

- `links.sync_wiki_links` turns every `[[target]]` in a saved body into a
  row in `links` (kind `references`, source `wikilink`).
- `[[plan.md]]` names an engram in the same space; `[[family:plan.md]]`
  names a space by the *writer's* name for it.
- A link whose words leave the body is marked `superseded` by
  `reef_retire_links`, decided from the text alone, and kept.
- A link to an engram that does not exist yet waits, and
  `connect_waiting_links` connects it when the engram appears.
- `backfill_links` (job `backfill_links`) fills the table for older
  engrams.

### Typed links

- Written in a short block at the top of a `write`
  (`relations.take_block`): `replaces:`, `contradicts:`, `about:`,
  `part_of:` with `[[targets]]`, at most `MAX_RELATIONS` (20). The block
  is taken out of the body; it is never stored as text
  (`refuse_stored_block`).
- `links.sync_typed_links` stores them under an advisory lock
  (`_TYPED_LINK_LOCK_KEY`), so two saves cannot make a replacement circle.
- **"Replaces" needs the person's yes.** `write` with a `replaces`
  relation answers first with the effect and a token; the second call
  writes. The token works once (`used_write_tokens`, RUG-97).

### What "replaced" changes

- An engram is replaced *for a reader* when an active `replaces` link from
  an engram that reader can read points at it. Chains resolve to their
  ends (`links.replacements`, `_replacement_groups`).
- **Search** (`search._replacement_order`): replaced hits move behind
  current ones and carry `replaced_by`; if the replacement is not among
  the hits, it is inserted at the old hit's place and carries `replaces`.
  A replaced engram that holds a code typed in the question does not step
  back (RUG-104).
- **`brief`, `open`, `fetch`** carry `replaced_by`.
- **`load_index`** ends the line with `(replaced by <path>)`.

### Privacy

A link is visible only to a reader who can read both ends; row security
enforces it (`rls.link_statements`). A link from a shared space into a
personal one is refused, in code and by the database.

### Room left in the table

`links` has `confidence`, `valid_from`, `valid_to`, `from_anchor`,
`to_anchor` and a `dream` source. Nothing writes the validity dates,
confidence or anchors. Dream undo removes a link row the dream created
(PR #232).

## Switches and limits

No switch: links are always on. `MAX_RELATIONS` = 20 per write. Spreading
along links is a separate, switched-off mechanism (see
[priming-spreading.md](priming-spreading.md)).

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 17 Nov 2026 | "Replaces" waits for a click in the web app | Wouter | Replaced on 26 Nov |
| 26 Nov 2026 | An assistant's "replaces" takes two calls and the person's yes | Wouter | Works in any client, no web detour |
| 26 Nov 2026 | Only "replaces" changes behaviour; the other kinds are recorded | Wouter | Keep the effect small and testable |
| 26 Nov 2026 | Validity dates and confidence wait for dreaming | Wouter | Nothing could fill them reliably |
| 27 Nov 2026 | A yes works once | Wouter | RUG-97, found in testing |
| 2 Dec 2026 | A typed code keeps a replaced engram from stepping back | Wouter | RUG-104 |
| 3 Dec 2026 | A dream may mark a merged engram as replaced without asking | Wouter | Dreaming design; undo makes it reversible |

## Measurements

On the eval world (1 Dec 2026), the `replaced` family finds 14 of 14 in
the first five at every setting measured. Linked questions (8) find 3 at
`rrf_k` 60 and 6 at 10; the misses start too low for spreading to lift
(see [priming-spreading.md](priming-spreading.md)).

## Known limits and open work

- "Replaced" is not "no longer valid". A test conversation on 28 Nov 2026
  had a contract that replaces another but starts five weeks later. The
  assistant had to read both, and it did. Validity dates would fix this;
  they wait for dreaming, which is frozen.
- `contradicts`, `about` and `part_of` change nothing in search. A
  `contradicts` link never reaches an answering model: it sees only note
  text (PR #233).

## Links

- Spec: [`2026-11-26-typed-links-design.md`](../specs/2026-11-26-typed-links-design.md),
  [`memory-engine.md`](../specs/memory-engine.md) section 2.3.
- PRs: #128, #186, #196, #199, #221, #232. Tickets: RUG-36, RUG-84, RUG-97, RUG-104.
