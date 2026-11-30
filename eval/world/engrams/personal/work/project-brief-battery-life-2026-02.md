+++
title = "Brief: longer sensor battery life"
tags = ["work", "peilnet", "project-brief", "battery"]
+++

# Brief: longer sensor battery life

Small project next to the pilot. Came out of the frost trouble at
Dender-Oost ([[work/peilnet-incident-log.md]]) and out of the sums sales
keeps sending me.

## Problem

Today a Peilnet sensor lasts 14 months on one battery
([[work/peilnet-sensor-specs.md]]). Every battery swap means a van, a
person, often a ladder or waders. On a big network that eats the margin.
Customers also hate the visits: every swap is a gap in the readings and a
gate somebody has to open.

## Goal

- Target: 24 months on one battery, same hardware, same reading interval
- Budget: 45,000 euro
- Deadline: 30 June 2026
- Firmware lead: Arno De Smet

## Ideas on the table

- let the radio sleep longer between readings
- send in batches when the level is calm, at once when it moves
- cheaper, bigger cells, if they fit the housing (doubt it)
- better measuring of what actually drains the battery; we mostly guess now

## Not in scope

New hardware. If firmware alone cannot do it, that is a different project
with a different budget.

## Next

- Arno to measure the current draw on the test sensors first
- check with the supplier what the cells do in the cold
- review with the team before the summer
