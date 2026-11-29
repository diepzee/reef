+++
title = "Peilnet v2 kick-off"
tags = ["work", "peilnet", "v2", "meeting"]
+++

# Peilnet v2 kick-off, 8 September 2025

Okan [[people/okan-sevindik.md]], Lotte [[people/lotte-wynendaele.md]], Arno and me, most of the morning. Brief is in [[work/project-brief-peilnet-v2.md]]. We went through it page by page, which was slow, but at least everyone has now read it.

## Why v2, in one breath

v1 was built for a handful of sensors and it shows. Charts crawl as soon as someone scrolls back more than a few weeks. The alarm check is an old script that nobody dares to touch. Every new customer is hand work for Okan. v2 has to be something we can show a water board without me apologising halfway through the demo.

## Who does what

- Arno builds the live data feed: gateway to database, the new path every reading takes. He wants to start from the gateway side, because that is where v1 hurts most.
- Okan moves the v1 history into the new store. 3.2 million readings, give or take. He'd rather do it in one go than drip it over, with a way back if it goes wrong. Fine by me, as long as there is a dry run first.
- Lotte makes the first screens of the new dashboard, by 3 October.
- Me: the brief, the customers, and saying no to things.

## How we'll work

- Sprints of two weeks. First sprint ends 19 September, so it is a short one.
- Peilnet sync: usually Wednesday, 10:00. Short. Figures sent before, not read out during.
- Book all v2 hours on kw-pn2-2025, not on the general product code. Finance was very clear about that last time. Not having that conversation again.
- First demo to Hilde: 30 October. Something she can click through, even if the data behind it is old.

## What we talked about

**Storage.** Long discussion, no conclusion. Arno would keep everything in Postgres and be done with it. Okan likes the idea of a separate time-series database, mostly for the charts. Both had good points and neither had numbers. Asked them to write it up as an ADR, short, so we decide once and stop having this talk at the coffee machine.

**Alarms.** Not touching them in the first sprints. The v1 script keeps running until v2 has something better. Not great, but rebuilding the alarms and the feed at the same time is asking for trouble.

**Old sensors.** Arno doesn't know yet which firmware the new feed will need. He'll know once real readings come through. Until then nobody promises a customer anything about their old sensors.

**Who the dashboard is for.** Lotte asked whether we design for someone at a desk, or for someone standing on a dyke with a phone in the rain. We said desk first, phone later. Lotte wasn't convinced, and she's probably right that the phone matters more than we admit. Come back to it after the first screens.

**The name.** "Peilnet 2" or "Peilnet v2"? Far too long on that one. Nobody but marketing cares. Parked.

## What worries me

- The history move. If it goes wrong, customers lose years of charts. Dry run on staging first, and a count of readings before and after.
- Arno alone on the feed. If he's out sick, nobody else knows the gateway side. Ask him to write things down as he goes, even rough.
- Scope. The brief is already too long and we haven't started.
- Me being pulled into sales calls. Block the Wednesday morning, at least.

## To do

- [ ] Arno: first readings through the new feed, on his own laptop if need be
- [ ] Okan: plan for the history move, with the way back in it
- [ ] Okan and Arno: storage write-up, as an ADR
- [ ] Lotte: first dashboard screens, 3 October
- [ ] me: brief final, send to Hilde for sign-off
- [ ] me: put the sync in everyone's calendar as a recurring meeting
- [ ] me: check with finance that kw-pn2-2025 is open for booking
