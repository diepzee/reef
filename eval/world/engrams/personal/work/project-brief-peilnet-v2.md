+++
title = "Project brief: Peilnet v2"
tags = ["work", "peilnet", "project-brief"]
+++

# Project brief: Peilnet v2

Approved by Hilde [[people/hilde-verhaegen.md]] on 12 September 2025, after
more comments than expected. Her main point: keep the pilot date sacred, cut
scope before we move it.

## Why we do this

Peilnet v1 does what it was built for and not much more.
Readings come in late, the screens were made in a hurry, and every new site
needs one of us to set things up by hand. v1 sensors send a reading every
30 minutes. On a calm day that is fine. When a stream rises fast after a
storm, half an hour is too long, and that is exactly the moment a water
board looks at the screen.

v2 is the version we can sell to other water boards without rebuilding
it each time. If we cannot do that, Peilnet stays a side
project, and everybody here knows it.

## In short

- Start: 8 September 2025
- Budget: 240,000 euro, people and hardware together
- Team, 4 people: me, Okan, Lotte and Arno
- Must be ready for the Dender-Oost pilot by 12 January 2026
- Readings: every 15 minutes in v2, on the same sensor hardware where we can
- Sensor details: [[work/peilnet-sensor-specs.md]]

## Goals

1. Faster readings, without draining the batteries in a season.
2. A dashboard a water board can use without phoning us.
3. Alarm levels the customer understands and trusts. One false alarm too
   many and they stop looking.
4. A new site set up in an afternoon, not in a week of back and forth.
5. The pilot runs on v2, not on a patched v1.

## In scope

- A new store for the readings, with the v1 history moved over
- The dashboard, new from scratch
- Alarm levels per site
- A live feed from the sensors instead of the batch upload
- Simple user management per customer
- A proper staging setup, so we stop testing on the real thing

## Out of scope, for now

- Alerts by text message. Customers ask for it, but not in this round.
- A mobile app. The dashboard has to work on a phone, that is all.
- No billing inside Peilnet; finance keeps doing the invoices.
- Drinking water companies. Different rules, different world.
- New sensor hardware. We work with what we have and look at the battery
  later.

## How we work

Short sprints, a weekly sync, a demo whenever there is something to show.
Decisions that are hard to undo get a written ADR, so we do not have the
same discussion over and over. Okan [[people/okan-sevindik.md]] asked for
that in the first week, and he is right.

Hilde wants short written updates. Keep them to what changed and
what is blocked. She does not need the details, she needs to know when to
step in.

## What can go wrong

- The pilot date. Everything else can move; this cannot. If it slips, the
  water board loses interest and we lose the reference.
- Moving the v1 history. Old data is always messier than you think. Plan
  for surprises, test the move on a copy first.
- Battery life at the faster interval. Nobody has measured it in the field
  yet. If it drops too far, the whole business case changes.
- Four people, a lot of scope. One person ill for a few weeks and we are in
  trouble. Keep the scope list honest and cut early.
- The live feed depends on the mobile network at the sites. Some of those
  sites are in the middle of nowhere.

## Open questions

- Which alarm levels do water boards actually use? Ask at the pilot
  customer before we build too much.
- Do we keep v1 running next to v2 for a while, or switch in one go?
- Who answers the phone when a customer calls at night? Not solved, not
  for this project, but it will come up.
- Pricing for after the pilot. Not my call alone; sales wants a say.

## Done means

- The pilot sensors send readings to v2 and the customer can log in.
- Alarms go off when they should and only then.
- We can show the dashboard to a new water board without apologising.

## Notes to self

- Book the demo room well before the holidays, it fills up.
- Write the pilot brief as a separate note once the customer has said yes.
- Do not promise text messages to anyone. Not yet.
