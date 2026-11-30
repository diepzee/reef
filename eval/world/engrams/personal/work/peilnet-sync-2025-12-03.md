+++
title = "Peilnet sync, 3 December"
tags = ["work", "peilnet", "sync", "release"]
+++

# Peilnet sync, 3 December 2025

Lotte, Arno, me. Okan's notes by mail.

38 open issues. Highest so far. The load test and the alarm work both turned things up; most are small, some are not. Went through the list and marked what has to be in 2.0 and what can wait.

Release
- Peilnet 2.0 planned for 7 January 2026. The pilot at Dender-Oost needs it, so no room to slide.
- Code freeze for 2.0: 19 December. After that, only fixes for what we find in testing.
- No Peilnet deploys from 22 December to 4 January. People are off, and no fix goes out to an empty office.

Alarms
- The new check from [[work/adr-003-alarm-check.md]] runs on staging. Levels as in [[work/peilnet-alarm-levels.md]].
- p3 for silent sensors fires a lot on staging, because the pond sensors keep dropping out. Arno to look. Probably a test-only thing, but want to know for sure.

Build status in [[work/peilnet-v2-build-log.md]]. Security test still to come before the freeze.

Next steps
- me: tell Dender-Oost the date, and that 2.0 lands before their pilot starts
- Lotte: last screens for the release notes
- Arno: silent-sensor alarms on staging
- me: holiday cover, who picks up the phone if a customer calls
