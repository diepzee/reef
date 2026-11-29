+++
title = "ADR-001 time-series storage"
tags = ["work", "peilnet", "adr", "architecture"]
+++

# ADR-001: time-series storage

Status: accepted
Decided: 25 September 2025
Who: Arno, Okan, me

## Why this came up

At one reading every 15 minutes, a sensor gives 35,040 readings a year, and we want to sell to water boards with a lot of sensors. v1 keeps everything in one big table and the charts show it. Background in the brief [[work/project-brief-peilnet-v2.md]] and in the discussion at [[work/peilnet-sync-2025-09-17.md]].

## Decision

Readings go into Postgres, one partition per month. A chart reads only the partitions it needs. Old months can be dropped or moved without touching the rest.

## Not chosen

A separate time-series database. Okan's preference, and on paper faster for charts. But it means a second database to run, back up, upgrade and be woken up for, and we are a small team. We keep one database to run.

## What follows

- Arno writes the feed against Postgres only.
- Okan's history move lands in the same partitions.
- If charts get slow anyway, we try summary tables before we try another database.
- How long we keep raw readings is a separate question. Not decided here.
