+++
title = "ADR-007 certificate renewal"
tags = ["work", "peilnet", "adr", "operations"]
+++

# ADR-007: certificate renewal

decided 2 July 2026, after the expired certificate took the app down ([[work/peilnet-incident-log.md]]).

## What went wrong

The certificate was renewed by hand, by whoever remembered. This time nobody did. Customers saw a browser warning and then nothing. Embarrassing more than dangerous, but the alerts work makes it dangerous: an alarm that can't be sent is worse than no alarm.

## Decision

- Peilnet's certificates are renewed automatically 30 days before they expire.
- A warning goes out when a certificate expires within 14 days. If that warning ever fires, the automatic renewal has failed, and someone acts that day.
- This covers every environment in [[work/peilnet-environments.md]], the demo one included. The demo is the one customers see first.

## Not chosen

A calendar reminder. That's what we had, in effect, and it failed.

## To do

- Arno: renewal job, after his holiday
- Okan: the warning, in the same place as the disk alarm
- me: a line in the release checklist to check the expiry dates by eye until the job has run once
