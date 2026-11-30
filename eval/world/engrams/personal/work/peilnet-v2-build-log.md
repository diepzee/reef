+++
title = "Peilnet v2 build log"
tags = ["work", "peilnet", "v2", "log"]
+++

# Peilnet v2 build log

My own running notes on the v2 build, from the kick-off [[work/peilnet-v2-kickoff-2025-09-08.md]] to the release [[work/release-notes-peilnet-2-0.md]]. The sync notes have the issue counts. This is what happened in between, and what it felt like at the time.

2025-09-08 — kick-off. Everyone in one room for a morning, for once. Good energy. Too many ideas, but that's normal at the start.

2025-09-19 — end of the first sprint. The feed reads real readings, on Arno's laptop. That's it, and that's fine. Lotte has wireframes, Okan has a plan for the history.

2025-09-22 — the six test sensors in the pond run firmware 4.2 from today. Arno did them himself and came back with wet shoes. Readings look sane.

2025-09-25 — storage settled: [[work/adr-001-time-series-storage.md]]. Good that's out of the corridor. Okan not thrilled, but he signed it.

2025-10-03 — planned day for both the history move and Lotte's first screens. Neither is in. Not worried yet, but noted, because the demo date doesn't move.

2025-10-08 — v1 history move done. Okan ran it in one go and the counts match before and after. Not one customer noticed, which is the best review a migration can get. A few days later than planned, and nobody cares now.

2025-10-10 — Lotte's first screens. Late, but good. The overview is close to what was in my head; the chart screen isn't yet.

2025-10-13 — feed on staging, see [[work/peilnet-environments.md]]. Sensors on old firmware are dropped without a word. On the board as an issue.

2025-10-30 — demo to Hilde. We clicked through charts on the pond data, then on the real history. She asked mostly about customers and hardly about the tech, which is a good sign. She wants the pilot date confirmed before Christmas.

2025-10-23 — ADR-002 on raw readings signed. Short meeting. For once nobody disagreed.

2025-11-06 — load test on staging.
- 500 simulated sensors.
- 95 percent of chart queries answered within 340 ms.
- database cpu peaked at 62 percent.
- no errors in the feed. A few slow queries on the overview screen, all the same query. Okan has a fix.

Honestly better than expected. The partitions do what the ADR said they would. Wrote the numbers on the whiteboard and left them there for a week.

2025-11-13 — alarm levels written down. Took longer to agree on the words than on the numbers.

2025-11-20 — alarm check decided. The v1 script can retire after 2.0. Nobody will miss it.

2025-12-03 — sync. The issue list is the longest it has been. Expected, with a release coming, but still not nice to look at.

2025-12-11 — security test. Three issues to fix before 2.0. None of them scary, one of them embarrassing. Mine to tell Hilde, theirs to fix.

2025-12-19 — code freeze. Release candidate on staging. Security fixes not all in yet; they're allowed past the freeze, nothing else is.

2025-12-22 — deploy freeze starts. Laptop closed. Mostly.

2026-01-06 — all three findings of the security test fixed and checked again. Last thing between us and 2.0.

2026-01-09 — 2.0 is out. A couple of days after the planned date, and nobody minded. Cake on the table at noon.

What to do differently next time
- Fewer meetings about storage, more trying things out on staging.
- Load test earlier. It answered the storage question better than any meeting did.
- Get the firmware question answered in the first week, not the fifth. We lost time on sensors that were simply too old.
- Put the security test before the code freeze with real room between them, not right up against it.
- Keep this log from day one. The first weeks are thin: the log started late, and those entries are filled in from memory.
