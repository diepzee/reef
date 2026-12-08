# Spaces and sharing

**Status:** live. Spaces predate November; the "Allow outside AI" setting
was added on 5 December 2026 (PR #228) and is not used by any live
feature.

## What it does for a person

Every person has one **personal space**, made at first sign-in. They can
create **shared spaces** for a household, a project or a team, and invite
people. Engrams in a personal space are seen by that person alone. Engrams
in a shared space are seen by every member. An engram moves from personal
to shared only when the person says yes to `share`.

## How it works

- **Tables:** `spaces` (kind `personal` or `shared`, owner,
  `allow_outside_model`), `memberships` (role `member` or `viewer`),
  `persons`. Models in `src/reef/models.py`.
- **Who may do what:** the creator owns a space. Only the owner changes
  its member list or deletes it. Members write; viewers read. An owner who
  leaves hands the space to a successor; a space is deleted only by
  whoever is alone in it (`src/reef/spaces.py`).
- **Row security** in `src/reef/rls.py` enforces all of this in the
  database. Every read and write, search included, runs as the person.
- **`share`** (`methods/share.py`) moves a personal engram, or one
  section, into a shared space. The first call returns the exact text that
  would be shared; the second, with the token, writes it. A path that is
  taken in another spelling is refused (RUG-83).
- **Spaces and members are managed on the website**, not by a tool (since
  RUG-40).

### What stays private inside a shared space

Usage, activation, the search log and the call log belong to the person,
also for engrams in a shared space. One member's reading habits are not
another member's business (rule 2 in
[`memory-engine.md`](../specs/memory-engine.md)). A person's usage rows of
a space end when their membership ends (PR #194).

A link is visible only to someone who can read both ends. A link from a
shared space into a personal one is never stored (see [links.md](links.md)).

### The "Allow outside AI" setting

- **Where:** the space's page in the web app
  (`frontend/src/components/OutsideModelSetting.tsx`, shown by
  `views/SpaceView.tsx`), stored as
  `spaces.allow_outside_model`, default off.
- **Who:** only the owner changes it; members see it. Every ownership
  change resets it to off (database-enforced), so a new owner must opt in.
- **What it allows:** dreaming with an outside model may send text from
  that space to Google (Gemini API, paid tier, global processing). It is
  one of four switches; the other three are deployment switches
  (`REEF_DREAM_ENABLED`, `REEF_DREAM_TIME`, `REEF_DREAM_OUTSIDE_MODEL`),
  all off in production. **So today the setting sends nothing.**
- It was meant for scan reading too (RUG-37 phase 2). That was dropped on
  8 December 2026 (see [files.md](files.md)).

## Switches and limits

None of its own beyond the outside AI setting. Invitations have a budget
kept as a constant in `invitations.py`.

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 17 Nov 2026 | Only the owner's dream writes content into a shared space; per-person state runs for every member | Wouter | One person decides for a shared space |
| 20 Nov 2026 | Text leaves Reef only where both the deployment and the space allow it | Wouter | Consent per space, by its owner |
| 3 Dec 2026 | Any member who may write a shared space may undo a dream's change there | Wouter | Dreaming design |
| 4 Dec 2026 | Outside AI consent resets on every ownership change | Wouter (review of #228) | Consent does not carry over to another person |

## Known limits and open work

- **A shared space whose owner is inactive gets no dreaming.** A system
  account for that was designed as RUG-41; it is frozen.
- The file-reading design (21 Nov) planned a separate owner-only table per
  outside reader (`space_scan_readers`). It was never built; the generic
  `allow_outside_model` column replaced it.

## Links

- Specs: [`memory-engine.md`](../specs/memory-engine.md) sections 1 and 3.5,
  [`2026-12-03-dreaming-design.md`](../specs/2026-12-03-dreaming-design.md).
- Runbook: "Phase 2 — Who is allowed in", "Bringing old plans up to date (RUG-28)".
- PRs: #183, #194, #228. Tickets: RUG-41, RUG-83.
