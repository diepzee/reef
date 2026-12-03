# Dream journal, undo and the two gates (3 December 2026)

Design for RUG-26 and RUG-27, step 7 of the build order. It builds on
`docs/specs/memory-engine.md`, sections 3.3 to 3.5, and settles its open
points 10 and 11. Nothing here dreams yet: dreaming itself is RUG-28. This
step builds what must exist before a dream is allowed to act.

## Intent

A dream changes a person's memory while nobody watches: it adds links,
writes summaries, flags duplicates. That is only acceptable when three
things hold:

1. **Everything a dream did can be seen.** Each change is written down,
   with what was there before and after.
2. **Everything a dream did can be undone**, one change or the whole night,
   by the person, in the web app or through their assistant.
3. **A dream that makes memory worse does not stay.** Before it counts, it
   is checked, and it is rolled back when the check fails.

## What exists today

- `revisions` keeps every version of an engram, with `channel`: who made
  the change (`assistant`, `person`, `system`).
- `links.source` already allows `dream`.
- The `undo` tool restores an earlier version of **one engram**. It knows
  nothing of links and nothing of a night's work.
- `catch_up` lists what changed in a person's spaces.
- Jobs run per person, after that person's own activity. Nothing runs
  nightly for everybody.
- Two-call actions with a signed token (`staged`): the first call describes
  the effect, the second acts after the person's yes.
- The eval world: a made-up household with 305 questions, loaded in the
  test account, and a measuring script.

## Design

### 1. What a dream may change

The rule "a dream only adds" is made simple enough for the database to
enforce:

- **A dream never edits an engram a person or an assistant wrote.** It
  adds to it only by adding rows beside it: a link (`links`, source
  `dream`), or a flag (section 2). The text a person wrote is never touched.
- **A dream may write its own engrams** (a gist, a summary). It may change
  or remove them later, as long as nobody else has changed them since.
- **The database refuses anything else.** A dream works in a transaction
  that is marked as a dream (a setting on the connection, like the
  person's identity today), and its revisions get a new channel, `dream`.
  A trigger on `engrams` refuses an update or delete in such a transaction
  unless every revision of that engram has channel `dream`. Inserting a new
  engram is allowed.

This replaces "it never shortens the text" in section 3.3: a dream does
not change a person's text at all, which is stronger and easier to check.

### 2. The journal

Two tables, both under row security.

**`dreams`**: one row per dream.

| Column | Meaning |
|---|---|
| `id`, `person_id` | The dream and the person it ran as |
| `started_at`, `planned_at`, `applied_at`, `finished_at` | When each phase ended |
| `status` | `planning`, `applied`, `kept`, `rolled_back`, `undone`, `failed` |
| `mechanisms` | Which kinds of change it was allowed to make |
| `gate` | The gate's numbers before and after, and its verdict (numbers only) |
| `reason` | Why it was rolled back or failed, as a code, never engram text |

**`dream_actions`**: one row per change.

| Column | Meaning |
|---|---|
| `id`, `dream_id`, `seq` | The change, its dream, and its order |
| `kind` | `link_added`, `engram_written`, `engram_changed`, `engram_removed`, `flag_added` |
| `space_id` | Where it happened |
| `engram_id`, `link_id`, `flag_id` | What it touched |
| `revision_before`, `revision_after` | For an engram: the two revisions, so the text before and after is already kept in `revisions` |
| `sources` | The engrams the change was drawn from (used by the privacy check) |
| `undone_at`, `undone_by`, `undo_note` | Set when it is undone, or why an undo skipped it |

The journal holds ids and revisions, not copies of text. Text before and
after lives where it already lives: in `revisions`.

**Flags** are a small table of their own (`engram_flags`: engram, kind such
as `duplicate_of` or `contradicts`, the other engram, the dream). A flag is
shown with the engram and can be dismissed. RUG-28 decides which flags it
writes; this step only provides the table and its undo.

**Who sees what.** The dream's person sees their dreams. A member of a
shared space sees the actions in that space, so they know what changed
there, even though only the owner's dream writes into it (decided 17
November).

### 3. Undo

**What it does, per kind:**

| Action | Undo |
|---|---|
| `link_added` | The link is marked `superseded`, as a removed wiki link is today |
| `engram_written` | The engram is removed, if nobody changed it since |
| `engram_changed` | The engram goes back to `revision_before`, as a new revision, if nobody changed it since |
| `engram_removed` | The engram comes back from `revision_before` |
| `flag_added` | The flag is dismissed |

- **Human edits win.** If somebody changed the engram after the dream, the
  undo skips that action and says so in `undo_note`. It never overwrites a
  person's change.
- **One action or the whole dream.** A whole dream is undone in reverse
  order. The dream's status becomes `undone` when every action is undone or
  skipped.
- **An undo is itself recorded**: the revision it makes has channel
  `person` or `assistant`, and the action row says who undid it and when.

**Two ways in:**

- **Web app:** a "Dream journal" page lists dreams, newest first, with what
  each one did, per space, and a button to undo one action or the whole
  dream. Small on purpose: the web app is to be redone, so this page uses the
  existing layout and nothing new.
- **Assistant:** the existing `undo` tool takes `dream` (and optionally
  `action`) instead of `engram`. It is a two-call action, like `forget`: the
  first call describes what will be undone and what will be skipped, the
  second, with the token and the person's yes, does it.

**Who may undo:** the dream's person may undo anything it did. In a shared
space, any member who may write there may undo an action in that space.

**`catch_up`** gets one line per dream since the given moment: what it
did, per space, in counts ("added 4 links and wrote 1 summary in Household"),
and how to undo it.

### 4. How a dream runs

The order the spec asks for, made concrete:

1. **Plan**, with no transaction open. Model calls are slow and may fail;
   nothing is held while they run. The plan is a list of intended actions
   with their sources.
2. **Apply and check**, in one short transaction marked as a dream:
   apply the actions and write the journal; run the checks of section 5;
   commit, or roll back and record why.
3. **Late check**, after commit. New engrams only get vectors once the
   worker has embedded them, so the check inside the transaction cannot
   see their effect on search by meaning. When their vectors are ready, the
   same check runs again. If it fails then, the dream is undone through the
   journal, as a person would undo it, and its status says why.

A dream is a job like any other: queued by the person's own activity, run
as that person, never across people.

### 5. The two gates (RUG-27)

**Mechanism gate: before a kind of change is switched on for anyone.**

- Each mechanism (link mentions, gists, duplicate flags, and so on) has its
  own switch, off by default, as priming and spreading do.
- Before its switch goes on, the mechanism runs on the eval world in the
  test account, and on the benchmark locally. The dream is applied, the
  questions are asked again, and the numbers are compared.
- **What is measured** (settles open point 10): answers found in the first
  five, and answers at first place. These are what the eval world and the
  benchmark already report. nDCG is dropped: nothing measures it, and it
  would add a third number with no new information.
- **Passes when:** no family of the eval world loses more than one answer in
  the first five, all questions together lose none at first place, and the
  benchmark loses nothing. A mechanism that is meant to help must also show
  the gain it was built for.

**Nightly gate: every dream, for every person.**

The spec planned to check each dream against the person's own pairs of
search and use. Production has almost none: searches are not logged unless
switched on, and the usage log held two rows on 28 November. So the nightly gate has two parts:

- **Always: the structural checks.** Inside the transaction, before commit:
  - Every action is of a kind the dream was allowed.
  - No more than the caps: 200 content actions per space per dream, and 10
    gists or flags per dream until the person has 200 pairs.
  - **The privacy check** (settles open point 11): every engram a dream
    wrote into a space draws only on engrams of that same space. The
    `sources` column makes this a query. A private engram never feeds a gist
    in a shared space. A failure rolls the dream back and raises an alert
    that names the dream, never the text.
  - Nothing a person wrote changed (the trigger of section 1 already
    refuses it; the check confirms it).
- **When the person has 200 pairs or more: the quality check.** Their pairs
  are asked again after the dream. If fewer are found in the first five
  than before, by more than one point, the dream is rolled back.

The first design's leak test with a second made-up person needs something
that runs across people. Reef has nothing like that, on purpose. The
privacy check above, together with row security, takes its place.

### 6. Switches

| Setting | Default | What it does |
|---|---|---|
| `REEF_DREAM_ENABLED` | `false` | Dreams may run at all |
| `REEF_DREAM_<MECHANISM>` | `false` | One per mechanism; RUG-28 adds them |
| `REEF_DREAM_MAX_ACTIONS` | `200` | Content actions per space per dream |
| `REEF_DREAM_SMALL_CAP` | `10` | Gists and flags per dream below 200 pairs |

With `REEF_DREAM_ENABLED` off, nothing in this step changes what a person
sees, except an empty "Dream journal" page and an `undo` that also accepts a
dream.

## How to test it before RUG-28

There is no real dream yet, so this step needs a way to make one:

- **In tests:** a test dream that writes each kind of action, so every undo,
  every skip and every check is exercised.
- **Proposal, for one real mechanism to ship with it: "link mentions".** When
  an engram names another engram by its exact title but has no link to it,
  the dream adds a `dream` link. It needs no model, it only adds, and the
  eval world can measure it (the `linked` family). It would let the whole
  path, from plan to journal to undo to gate, run in production behind its
  own switch. See "Left open".

## Tests

- The trigger refuses a dream's update of an engram a person wrote, and
  allows one of an engram only dreams wrote.
- Each action kind undoes, and skips when a person changed the engram
  since, with the note.
- A whole dream undoes in reverse order; its status follows.
- The privacy check rolls back a gist in a shared space drawn from a
  personal engram.
- The caps roll back a dream over the limit.
- A member of a shared space sees that space's actions and nothing else of
  another person's dream.
- `undo` with a dream takes two calls; a stale or foreign token is refused.
- `catch_up` shows a dream's counts and no text.
- The late check undoes a dream whose check fails after embedding.

## Documentation

- `docs/specs/memory-engine.md`: sections 3.3 and 3.4 rewritten to this
  design; open points 10 and 11 closed; decisions added.
- `protocol.md`: `undo` with a dream, and the `catch_up` line.
- The runbook: the new settings.

## Left open, for Wouter

1. **Ship one real mechanism with this step?** Proposal: yes, "link
   mentions", behind its own switch, off. Without it the journal and undo
   can only be tested with made-up dreams until RUG-28.
2. **Who may undo in a shared space.** Proposal: any member who may write
   there. The alternative is the owner only.
3. **The gates' measure.** Proposal: found in the first five and first
   place, as above, instead of nDCG.
4. **A dream's text never changes a person's engram.** Proposal: yes, as
   in section 1. This is stricter than the spec (which allowed adding
   lines), and it means a pointer to a gist is a link row, not a line in
   the text.

## Out of scope

- What a dream does and which model it uses (RUG-28).
- Duplicates and merging (RUG-39).
- The index with a budget (RUG-81).
- A system account for shared spaces with an inactive owner (RUG-41).
