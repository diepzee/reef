+++
title = "ADR-005 raw readings kept 24 months"
tags = ["work", "peilnet", "adr", "data"]
+++
---
replaces: [[work/adr-002-raw-reading-retention.md]]
---

# ADR-005: raw readings, 24 months

Decided 26 March 2026. Okan, Arno, me. Replaces [[work/adr-002-raw-reading-retention.md]], which said a year was enough. It isn't any more.

## What changed

Two things in the same month.

First, Dender-Oost asks for the raw readings of two full winters for its flood reports. They asked at the mid-term review, and again in writing afterwards. Hourly averages are not good enough for them: a flood report wants to show how fast the water rose, and an hourly average flattens exactly that. One winter isn't enough either, because they want to compare a wet winter with a dry one. Discussed at [[work/peilnet-sync-2026-03-04.md]].

Second, the full database disk in March ([[work/peilnet-incident-log.md]]). We lost readings, and nobody saw it coming, because nothing was watching the disk. That has nothing to do with retention on paper, but it has everything to do with it in practice: if we keep more, we need to know when we run out of room.

## Decision

- Raw readings are kept for 24 months instead of 12.
- Once raw readings are deleted, their hourly averages are still kept for 10 years. No change there.
- Raw readings past their retention are deleted in the first night of each month, one monthly partition at a time. The job writes a line to the log when it's done, and a warning when it isn't.
- The larger database disk costs 14 euro a month more. Okan's estimate is attached to this note.
- A disk alarm goes off when the database disk is 80 percent full. It goes to the same people as the other alarms, not to a mailbox nobody reads.

## Options we looked at

1. **Keep the year and export on request.** When a customer wants older raw readings, we dig them out of the backups and send a file. Cheap on disk, expensive in people. And it only works as long as the backups go back far enough, which they don't.
2. **Retention per customer.** Each customer chooses how long. Sounds flexible. In practice it means a setting nobody remembers, a delete job with branches in it, and a support question every time someone asks why their chart stops where it stops. No.
3. **24 months for everyone.** Simple, one rule, and the cost is small. Chosen.

Okan would have liked longer still. My answer for now is no: two winters is what a customer asked for with a reason, and longer is what we think someone might want one day.

## What it means

- For customers: the charts of raw readings go back two years instead of one. Older than that, hourly averages, as before.
- For Dender-Oost: their flood reports get the two winters they asked for, once the second winter is in. The weekly CSV export doesn't change.
- For us: the database grows, backups take longer, and a full restore takes longer too. Arno wants to time a restore on staging before the summer, so we know the real number instead of guessing.
- For the monthly delete: the first run under the new rule deletes nothing, because nothing is older than two years yet. Check that it really deletes nothing.

## Not decided here

- Whether raw readings older than the retention can be bought as an extra. Sales asked. Not now.
- What happens with a customer who leaves. Probably the same rule, but it needs a line in the contract, not in an ADR.

## Follow-up

- [ ] Okan: larger disk, before the 2.1 release
- [ ] Arno: disk alarm, and test it by filling a disk on staging on purpose
- [ ] me: tell Dender-Oost, in writing, and give them the date their second winter is complete
- [ ] me: update the customer documents that still say one year
- [ ] Arno: timed restore on staging
