+++
title = "ADR-004 gateway buffer"
tags = ["work", "peilnet", "adr", "gateway"]
+++

# ADR-004: buffer readings in the gateway

Decided on 12 February 2026, from Arno's proposal.

**Why.** The gateway outage at Dender-Oost ([[work/peilnet-incident-log.md]]) lost every reading from the time the line was down. Discussed at [[work/peilnet-sync-2026-02-04.md]].

**What we do**
- A gateway keeps up to 72 hours of readings when its line is down. When the buffer is full, the oldest go first.
- After an outage, it sends its buffered readings in batches of 500, oldest first, in between the live readings. A gateway that comes back doesn't flood the feed, and live data still arrives on time.
- The feed must drop doubles, so a batch that is sent twice does no harm.

**What we don't do**
- No buffer on the sensor itself. Memory is tiny, and battery is the thing we can least afford to spend ([[work/peilnet-sensor-specs.md]]).
- No promise beyond the buffer. A gateway that is down longer than that needs a site visit anyway.

**Open**
- Rollout of the new gateway firmware in the field: Arno to plan, pilot sites first.
- The alarm check must not raise alarms on old readings that arrive late. Okan to check how the job handles them.
- Tell Dender-Oost before the review, not at it.
