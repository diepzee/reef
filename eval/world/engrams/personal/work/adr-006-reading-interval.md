+++
title = "ADR-006 reading interval"
tags = ["work", "peilnet", "adr", "sensors"]
+++

# ADR-006 — reading interval set by the customer

Decided 18 June 2026.

## Background

Every v2 sensor reads every 15 minutes, the same for everyone, and the storage in [[work/adr-001-time-series-storage.md]] was sized on that. Vlaamse Kreken wants faster readings at the creeks that rise quickly after rain ([[work/customer-vlaamse-kreken.md]]). Other customers are happy as they are.

## Decision

- A customer can set the reading interval as low as 10 minutes.
**Update 2026-07-15:** the shortest interval a customer can set is now 5 minutes; the battery tests held up better than we feared.
- The default stays at 15 minutes.
- A shorter interval means a shorter battery life. The customer sees that in the settings screen, in plain words, before saving.

## Why not leave it to us

We could set it per sensor on request. We'd forget, nobody would know what runs where, and support would drown. The customer sets it and owns it.

## What follows

- More rows for the sensors that read faster. The partitions cope; check the disk alarm thresholds anyway.
- The alarm check sees more readings, so "two readings in a row" goes by faster on those sensors. Fine, but tell the customer, with some background.
- Battery project to confirm the effect on battery life with real numbers, not ours.
