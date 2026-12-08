# Dreaming (3 December 2026)

Design for RUG-26, RUG-27 and RUG-28: what a dream is for, what it may do,
and what keeps it safe. It replaces the first draft of this design (journal
and gates only) and changes sections 3.3 to 3.5 of
`docs/specs/memory-engine.md` (see "Decisions").

## What dreaming is for

Anthropic and OpenAI both use the word for the same thing (their posts are
linked at the end):

- An assistant writes memory **in the moment**, before it knows what will
  matter. Some notes are wrong from the start; others go stale.
- **A dream is a background pass over memory** that fixes this while
  nobody is waiting: it corrects notes, brings them up to date, merges
  duplicates, organises them into linked pages, and chooses what loads
  first.
- OpenAI's example: "You're going to Singapore in July" becomes "You went
  to Singapore in July 2026" once the trip is over. Anthropic's: notes
  checked against what happened, duplicates merged, a wiki of linked pages
  kept, details moved down with a link left behind, the important things
  promoted to the layer that loads first.

So a dream **rewrites** memory. The first draft of this design, and the
spec before it, only let a dream add things beside a note. That cannot fix a
stale note, which is the point. Decided by Wouter on 3 December 2026: a
dream may rewrite notes.

## What Reef has to work from

Anthropic checks notes against the original conversations. Reef never sees
a conversation, only what assistants write. Decided on 3 December 2026: a
dream works from the memory itself:

- the engrams and their full history (`revisions`);
- the links between them, including `replaces`;
- dates in the text, against today's date;
- what the person searched for and did not find, where the search log is
  on.

Episodes (RUG-24), a record of what happened in a session, can become a
further source later. This design does not need them.

## What a dream does

Five jobs. Each has its own switch, is measured on its own (section
"Gates") and goes on only after it passes.

1. **Bring time up to date.** A note that speaks of a date that has passed
   as future ("the roofer comes on 12 January", "deadline 30 September")
   is rewritten to say what is known: that it was planned for that date.
   A dream never invents an outcome it cannot find in memory.
   Built on 4 December 2026: `dream_time` selects every span containing a
   past calendar date, without guessing whether its wording is stale.
   Replaced notes, stored files and day/month-dated paths are excluded;
   bare event years are eligible. Files and dated paths are excluded also
   from outcome evidence. The planner reads one owned space
   through `DreamReader`, looks for explicitly recorded later outcomes,
   then sends only one note, selected spans, that evidence and today's date
   to Google (Gemini API), using the paid tier with global processing,
   including the United States. The model first confirms that the whole note
   describes the
   present, then decides for each candidate whether it still presents a
   past event as to come. Fine clauses return unchanged and must retain
   their exact text. Stale clauses return planned, with a
   planning phrase in the note's language, or happened, with a supplied
   evidence ID and citation. Changes outside the selected spans are refused. Rewrites
   go through the journal's `apply`, facts, scope and concurrent-edit checks.
   All switches remain off pending real-model measurement. Candidate
   selection finds 43 of 45 known defects (95.6%) and includes 44 of 125
   protected clauses as candidates. These must be left alone by the model;
   candidate recall is not rewrite precision or B1 passage. Ruling 5 moves
   two replaced-note clauses to protected. The two month-dated defects
   remain counted misses; their exclusion is accepted to protect dated records.
   Calendar references inside links also qualify for assessment. Twenty held-out notes
   yield ten current plans and seven records as candidates, with three dated
   paths excluded. The model controls whether any candidate changes. Attempts are
   remembered by note version, including fine clauses and the successfully
   assessed output version; one refusal cannot discard other rewrites,
   and per-person daily spend includes all spaces and retries.
   The runner and independent-provider hooks are
   documented in `eval/dream/README.md`.
2. **Resolve contradictions.** Two notes disagree on the same thing (the
   monthly advance is 179 euro in one, 196 in another). The dream finds
   which is newer from dates and history, rewrites the older note to say
   the value changed and when, and links the two. When it cannot tell
   which is right, it does not guess: it adds a short line "Conflicts with
   [[other note]]" and leaves the values alone.
3. **Merge duplicates.** Two notes about the same thing become one. The
   merged note keeps every fact of both. The other note stays, marked as
   replaced by the merged one, so nothing is lost and links still lead
   somewhere.
4. **Keep pages organised.** A log that grew too long is split by year,
   with an index note linking the parts. Notes on one topic get a topic
   page that links them. Broken links are repaired.
5. **Write what loads first** (builds on RUG-81). The budgeted index of
   RUG-81 chooses the main engrams by simple rules. A dream improves that:
   it keeps a short summary note at the top of the person's memory (who
   they are, what is going on now) and chooses which engrams count as
   main. It never makes the index larger than the budget.

Which model reads and rewrites: see "Decided by Wouter".

## What keeps it safe

### Nothing is lost

- Every rewrite is a new revision, as any edit is today, with channel
  `dream`. The old text stays in history.
- **A rewrite may not drop a fact.** Before a rewrite is kept, a check
  compares old and new: every number, date, name and code in the old text
  must still be in the new one, or in the note it was merged into. A
  rewrite that drops one is not applied. (This also settles open point 14,
  the guard against shrinking, for dreams.)
- A merge keeps the merged-away note, marked as replaced.

### People win

- A dream plans first, then applies. If anyone changed a note after the
  dream read it, the dream leaves that note alone.
- An undo never overwrites a person's later change; it skips that change
  and says so.

### Everything can be seen and undone

- **The journal.** Every change a dream makes is one row: what kind, which
  note or link, the revision before and after, and the notes it drew on.
  It holds ids, not copies of text: the text is in `revisions`.
- **Undo**, of one change or a whole dream:
  - in a small "Dream journal" page in the web app;
  - through the assistant: `undo` takes a dream (and optionally one
    change), in two calls with the person's yes, as `forget` does.
- `catch_up` tells the person what the last dream did, in counts and
  titles, with how to undo it. (As built, it gives counts without titles;
  see `docs/memory/dreaming.md`.)

### Limits

- A dream runs per person, as that person, after their own activity. It
  never runs across people.
- At most 200 changes per space per dream. Until the person has used
  memory enough to judge from (200 pairs of search and use), at most 10
  rewrites per dream.
- **Shared spaces:** only the owner's dream writes there. Every note a
  dream writes into a space draws only on notes of that same space; a
  private note never feeds a shared one. The journal's "drew on" column
  makes this a query, and a failure undoes the dream.

## Gates

**Before a job goes on for anyone** (mechanism gate):

- The job runs on the eval world in the test account.
- **Facts check:** the eval world has 1,279 known facts, each with the
  text that states it. After the dream, every fact must still be stated
  somewhere in memory, with the same value. One lost fact fails the job.
- **Search check:** the eval world's questions are asked again. No family
  may lose more than one answer in the first five, and all questions
  together none at first place. The benchmark, locally, may lose nothing.
- **The job's own gain:** each job must show what it was built for. For
  example, "bring time up to date" must fix the stale statements planted in
  a copy of the eval world, and "merge duplicates" must reduce the notes
  without losing a fact.

These settle open point 10: the measures are the ones Reef already reports
(found in the first five, found first), plus the facts check.

**Every dream, for every person** (nightly gate):

- Always: the limits above, the facts check on every rewritten note, the
  privacy check for shared spaces, and "nothing a person changed since was
  touched". A failure undoes the dream through the journal.
- When the person has 200 pairs of search and use: their searches are
  asked again after the dream; fewer found in the first five, by more than
  one point, undoes it.
- New notes get their vectors after the dream; the search part of the
  check runs again then, and can still undo the dream.

This settles open point 11: the privacy check is "drew only on its own
space", checked per dream, together with row security. Nothing runs across
people.

## Build order

1. **The journal, undo and the checks** (RUG-26, RUG-27): tables, the
   facts check, undo in the web app and through `undo`, `catch_up`, the
   gates. Tested with made-up dreams.
2. **The first job: bring time up to date** (RUG-28). It is the clearest
   case, the easiest to check, and OpenAI's own example.
3. Then, one at a time and each through its gate: contradictions, merging,
   organising, what loads first.

Each step is its own pull request and its own switch, off by default.

## Decisions this changes

| Was | Now |
|---|---|
| A dream only adds; it never shortens a person's text (section 3.3) | A dream may rewrite notes; it may not drop a fact; people's later changes win |
| Duplicates are flagged and linked, never merged (17 November) | Duplicates are merged; the old note stays, marked as replaced |
| The index with a budget is separate from dreaming (RUG-81) | RUG-81 builds the simple budget now; a dream improves what loads first later |
| The gates measure nDCG@10 | Found in the first five, found first, and the facts check |

## Decided by Wouter, 3 December 2026

1. **Which model dreams** (open point 6): **an outside model**, behind two
   switches, the deployment's and the space's,
   both off by default, as for scans. This extends the decision of 20
   November ("only scans may leave Reef"): note text leaves Reef only for a
   space where dreaming with an outside model is switched on. A model Reef
   runs itself stays possible later. The privacy page says so before the
   switch can go on.
2. **A dream's "replaces"** (open point 12): **a dream may** mark a merged
   note as replaced without asking. The journal shows it and it can be
   undone.
3. **Who may undo in a shared space:** **any member who may write there.**

## Decided by Wouter, 4 December 2026

Google (Gemini API) replaces Anthropic for dreaming, and is intended to be
the same outside provider for later scans. Only the paid tier may be used:
the project behind the key must have billing enabled, so Google does not use
this content to improve its products. Each request sends the whole note and
short passages from related notes in the same space; the Developer API
processes globally, including the United States, without EU residency.

## Decided by Wouter, 5 December 2026

The model is Gemini 4 Hydrogen (`gemini-4-hydrogen`). It cannot turn
thinking off and defaults to high thinking, so every request sends `LOW`
explicitly. Thinking tokens are billed as output and count towards the cost
and the daily cap. The price settings default to US$1.50 input / US$7.50
output per million tokens. All existing gates, checks and caps remain.

The route is the Gemini Developer API with an AI Studio key
(`REEF_DREAM_GEMINI_API_KEY`). The Vertex EU path was only a hedge until this
decision and is removed. Nothing is enabled yet. Independent B2/B6 hooks
default to OpenAI Codex `gpt-6.2-sol`.

## Changed on 7 December 2026: code writes the time labels

The first real run of "bring time up to date" (7 December) fixed 6 of 45
known stale statements, refused 26 others, changed one clean note, and spent
US$0.93 on one space, so the other space got nothing under the US$1 daily
cap. The causes, in short: the output check refused the past tense the prompt
asked for; Dutch notes were often read as English; what passed could reverse
a meaning; a concert note written the day after the concert, with its own
recap, was marked "planned"; refusals could not be traced to a note; and every
request carried many unrelated passages and copied back every unchanged
passage. What changed:

- **The model decides, code writes.** The model only gives a status per
  stale passage: planned, expired or happened (with the record it relies on
  and a short outcome copied word for word from that record). Code adds a fixed label after
  the dated sentence, in the note's language, for example "(planned; outcome
  not recorded here)" or "(gepland; uitkomst hier niet vastgelegd)". Nothing
  is removed, so no fact can be lost, and the model can no longer reverse a
  meaning. "Expired" exists because a warranty or validity date is not a plan.
  "Here" is in the label because another note may record the outcome.
- **Records are left out before any request.** A section under a recap
  heading, and everything before it, is history. A passage dated on or
  before the day its note was written needs plan wording to be sent. A
  passage that already carries a label is never sent again.
- **A neutral prompt.** It no longer pushes towards "planned"; leaving a
  passage out is always safe, and a note's own recap counts as a record.
- **Refusals per note.** Each refusal is stored with the note id, version,
  passage and the closed name of the failed check, never text.
- **Fair and smaller spend.** Each space that may dream gets an equal share
  of the person's daily cap. A dream sends at most `REEF_DREAM_MAX_REQUESTS`
  notes, likeliest plans first. Each passage and evidence record is sent once,
  evidence needs two shared content words, and thinking tokens are recorded
  separately. The eval world now needs 97 requests instead of 156, estimated
  at US$0.67 for both spaces.
- **Judging fits Codex.** The independent judge runs per changed note.

## Parked on 8 December 2026: job 1 stays off

Job 1, "bring time up to date", is parked. It stays switched off
(`REEF_DREAM_TIME` off). The 8 December measurement missed the bars:

- It repaired 64% of the known stale statements. The bar is 80%.
- 50% of its changes were judged correct. The bar is 95%.
- It changed 22 notes that had nothing wrong with them.
- The independent answerer got all 18 time questions right, both before and
  after the dream. So the job made no answer better.

Next is job 2, contradictions. Before building it, check that its questions
fail without a dream; otherwise a dream cannot show a gain there either.

## Parked on 8 December 2026: job 2 is not built

Job 2, "resolve contradictions", is parked before it is built. The check
of its questions showed too little room for a dream to help:

- The 20 questions were rewritten to be natural, without naming the
  wrong value or the note (ruling 6 in `eval/dream/RULINGS.md`).
- Without any dream, the independent answerer, reading Reef's first five
  recall results, got 15 of the 20 right.
- Given only the notes with the correct fact, it got 19 of 20 right.
- So only 4 of 20 questions could improve. The target was at least 6.
- The 6 pairs where the notes cannot tell which value holds showed no
  room at all: recall returned both notes every time.
- A "conflicts with" mark kept only as a link never reaches the answerer.
  It sees only note text.

The rewritten questions stay in the eval. Whether to go on with the
other jobs is still open.

## Out of scope

- Episodes and wrap-ups (RUG-24).
- Associations and learned cues (RUG-29 to RUG-31).
- A system account for shared spaces with an inactive owner (RUG-41).

## Sources

- Anthropic, "The components of agent memory", 6 November 2026:
  https://www.anthropic.com/research/components-of-agent-memory
- OpenAI, "Dreaming: Better memory for a more helpful ChatGPT", 4 June
  2026: https://openai.com/index/chatgpt-memory-dreaming/
