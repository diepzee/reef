+++
title = "ADR-002 raw reading retention"
tags = ["work", "peilnet", "adr", "data"]
+++

# ADR-002: how long we keep raw readings

Decided 23 October 2025. Okan, Arno, me.

Background: with monthly partitions ([[work/adr-001-time-series-storage.md]]) we can drop old months cheaply, so the only question is how far back customers need the raw 15-minute readings. Came up at [[work/peilnet-sync-2025-10-15.md]].

What customers actually look at: the last weeks in detail, older periods as trends. Okan went through the v1 logs: requests for old raw readings are rare, and when they come it's about a flood, not a random week.

Decision
- Raw readings are kept for 12 months.
- Once raw readings are deleted, their hourly averages are kept for 10 years.
- The hourly averages must exist before a month of raw readings is dropped, never the other way round, so a failed job loses nothing.

Why not longer: disk is cheap, but backups and restores grow with it, for data nobody reads.

Why not shorter: water boards compare with the same season last year. A year covers that, just.

We look at this again when a customer asks for more, or when we sign a big one.
