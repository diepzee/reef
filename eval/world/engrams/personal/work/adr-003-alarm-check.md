+++
title = "ADR-003 alarm check"
tags = ["work", "peilnet", "adr", "alarms"]
+++

# ADR-003: how we check alarm levels

- status: accepted
- decided: 20 November 2025
- ends: the v1 alarm script, finally

## Problem

The levels are written down ([[work/peilnet-alarm-levels.md]]). v1 checks them in a script that runs when it feels like it and fails without telling anyone. v2 needs a check we can trust and explain to a customer.

## Options

1. Check each reading as it comes in, inside the feed.
2. A separate job that looks at the latest readings on a fixed beat.

## Decision

Option 2. A job that runs every minute and checks each sensor's latest reading against its levels. Keeps the feed simple and fast, and we can rerun the check when a customer changes a margin.

An alarm clears only after two readings in a row below the level. One low reading on a windy day doesn't mean the water went down, and without this rule we'd send on, off, on.

## Notes

- Reads from the partitions of [[work/adr-001-time-series-storage.md]].
- Option 1 reacts faster, by at most a minute. Not worth the extra weight in the feed.
- Arno owns the job. Okan wants a chart of how long each run takes. Fine.
