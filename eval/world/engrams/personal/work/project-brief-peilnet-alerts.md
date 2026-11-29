+++
title = "Project brief: Peilnet alerts"
tags = ["work", "peilnet", "project-brief", "alerts"]
+++

# Project brief: Peilnet alerts

Today Peilnet shows an alarm on the dashboard and that is it. Somebody has
to be looking. Water boards want to be told, on their phone, at night too.
Builds on the alarm levels ([[work/peilnet-alarm-levels.md]]) and the
alarm check ([[work/adr-003-alarm-check.md]]); left out of v2 on purpose
([[work/project-brief-peilnet-v2.md]]).

## The deal

- Alerts must reach the customer within 5 minutes of a level being passed
- Budget: 60,000 euro
- Start: 15 June 2026
- Launch: 1 October 2026
**Update 2026-09-10:** launch moved to 10 November 2026, the text message provider took longer than planned.
- Vlaamse Kreken gets alerts first; they know it is new

## People

- Screens and the settings page: our designer [[people/lotte-wynendaele.md]]
- Arno on the sending side, next to his battery work
- me: scope, customers, saying no

## What the customer can set

- who gets an alert, per level
- quiet hours for the lower levels, never for the highest
- a test alert, so they can see it works before the first real one

## Open

- e-mail and text message both, or text message only for the serious
  levels? Cost per message is not nothing.
- what if nobody reacts? Second person after a while, or not our problem?
- one alert per sensor or one per site? Sites with several sensors will
  flood people otherwise.

## Not now

No voice calls, no app with push messages, no alerts to the public.
