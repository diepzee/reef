+++
title = "Peilnet 2.2 release notes"
tags = ["work", "peilnet", "release-notes"]
+++

# Peilnet 2.2

Release date: 7 September 2026. Last release: [[work/release-notes-peilnet-2-1.md]].
Full changelog in the attachment.

## Upgrade

- The upgrade to Peilnet 2.2 runs on the night of Sunday 6 September 2026.
  Downtime, so outside the usual window. Both customers warned in writing.
- Vlaamse Kreken goes live a week later ([[work/customer-vlaamse-kreken.md]]),
  so this is the version they start on. No room for a bad release.

## What changes

- 17 issues closed
- From Peilnet 2.2 a customer can set the reading interval as low as
  5 minutes, per sensor. Why and how: [[work/adr-006-reading-interval.md]].
- Battery level no longer jumps around in frost
- After an outage, the gateway sends on the readings it kept
- Small fixes in the export and the sensor list

## Warn customers about

- A shorter interval eats battery. Say it every time, with the battery
  project in mind ([[work/project-brief-battery-life-2026-05.md]]).
- The setting is per sensor, not per site. Sofie will ask.

## After the upgrade

- Check the night's readings on Monday morning, both customers
- Watch the battery figures for a week; the frost fix is hard to test in
  September
