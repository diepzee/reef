+++
title = "Sync Peilnet, 15 October"
tags = ["work", "peilnet", "sync"]
+++

# Sync 15 October 2025

31 open issues. Up from last time, but mostly because testing has actually started. Not panicking yet.

Feed
- The live data feed runs on staging since Monday 13 October. Arno very happy, rightly so.
- It needs sensor firmware 4.2 or later. Anything older just doesn't show up. No error, nothing. That has to change before a customer sees it.
- Which customers still have sensors below 4.2? Nobody knew. Me to find out.

Dashboard
- Lotte's first screens came in on 10 October, a week after the date we'd set. Fine, they're good. The chart screen needs a second pass; the overview is close.

Storage
- Partitions per month as in [[work/adr-001-time-series-storage.md]], working on staging (addresses in [[work/peilnet-environments.md]]).
- Next question is how long we keep the raw readings. Okan has figures and wants to write it up as the next ADR.

To do
- me: firmware list per customer
- Arno: an error, or at least a log line, for old firmware
- Lotte: second round on the chart screen
- everyone: stop adding "small" things to the board without a description
