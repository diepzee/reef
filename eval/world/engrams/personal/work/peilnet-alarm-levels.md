+++
title = "Peilnet alarm levels"
tags = ["work", "peilnet", "alarms", "reference"]
+++

# Alarm levels (v2)

Three alarm levels. The same for every customer, unless they change the margins.

P1, fast rise
Water rises more than 5 cm in an hour. Says nothing about how high it is, only that it's going up quickly. Often the first sign after a heavy shower.

P2, getting high
By default at 30 cm below top of bank.

P3, almost over
By default at 10 cm below top of bank.
P3 is also raised when a sensor sends nothing for 2 hours. A silent sensor on a rising creek is the worst case we have, so it gets the top level.

Margins
- A customer can set its own alarm margins per sensor. The defaults above are only where we start.
- "Top of bank" is whatever the customer gives us per site. We don't measure it ourselves.

What a sensor can and can't see: [[work/peilnet-sensor-specs.md]]. Where the levels come from: [[work/project-brief-peilnet-v2.md]].

Still open: does a level go away by itself, or does someone have to acknowledge it first? Arno and Okan don't agree. ADR to follow.
