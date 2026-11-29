+++
title = "Peilnet sync, March 4"
tags = ["work", "peilnet", "sync", "pilot"]
+++

# Peilnet sync — 4 March 2026

Lotte, Arno, me. Figures from the data lead [[people/okan-sevindik.md]], who sends them in writing beforehand.

Numbers
- 24 open issues. Lowest since before 2.0.
- Pilot data uptime in February: 97.8 percent. Better than January, still under the bar. Nearly all of the gap is the gateway outage and the sensors that stopped in the frost.

Mid-term review with Dender-Oost was yesterday. Went better than feared. They liked the buffer story ([[work/adr-004-gateway-buffer.md]]) and asked when it reaches their gateways.

What came out of it
- From 9 March a weekly CSV export of readings goes to Dender-Oost. They want our data in their own flood reports. Arno sets it up.
- They also asked how long we keep raw readings. Under [[work/adr-002-raw-reading-retention.md]] the answer is a year, and that's not what they wanted to hear. Me to think it over before the freeze.

Release
- Code freeze for 2.1: 24 March. Battery level per sensor is the main thing in it.
- Anything that isn't ready by then goes to 2.2. No exceptions this time.

Agreed
- CSV export: Arno
- retention proposal: me
- buffer rollout plan: Arno, after the export
