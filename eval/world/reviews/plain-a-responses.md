# plain-a: responses to review

Writer: Claude Opus 5.5 (`claude-opus-5.5`). Reviewer: GPT-6.2 Sol
(`gpt-6.2-sol`).

## Round 1

Record: `reviews/plain-a-r1.toml` (sitting S16).

- plain-a-01: good. Kept as is. The note on `near` is a suggestion, not blocking; left for the final sweep.
- plain-a-02: good. Kept as is.
- plain-a-03: good. Kept as is. Same note on `near` as plain-a-01.
- plain-a-04: True fix, accepted. "What did we discuss" needs the storage section too, and no fact holds it. Dropped; the wording was not changed.
- plain-a-05: True fix, accepted. "What was in it" needs the export change and the other changes, and no fact holds them. Dropped.
- plain-a-06: good. Kept as is.
- plain-a-07: good. Kept as is.
- plain-a-08: True fix, accepted. The retro's battery brief and release-night checklist are part of the answer, and no fact holds them. Dropped.
- plain-a-09: True bad and No assumption fix, accepted. Dropped. In its place, plain-a-24 from the spare slot plain-40.
- plain-a-10: good. Kept as is.
- plain-a-11: True fix, rejected. The question does not say there were several objectives. The note names one objective, career-005, and says the others are "the usual ones", not yet written up. So career-005 is every objective the notes hold, and the answer is complete. No change.
- plain-a-12: good. Kept as is.
- plain-a-13: good. Kept as is.
- plain-a-14: True fix, accepted. Added house-028 (total 4,980 euro) to `facts` and to the expected item. No other item states it.
- plain-a-15: True fix, accepted. "Wat dekt" can also ask which risks are covered (fire, storm, water, glass, theft), and no fact holds those. Dropped.
- plain-a-16: True and No assumption fix, accepted. The invoice does not split off a charge for fitting the pump. Dropped.
- plain-a-17: good. Kept as is. Same note on `near` as plain-a-01.
- plain-a-18: good. Kept as is.
- plain-a-19: good. Kept as is.
- plain-a-20: True fix, partly rejected. The world is frozen on 30 November 2026, and 31 August 2026 is the latest balance any note gives, so that dated balance is the answer an assistant can give. Added money-086 (350 euro a month goes in by standing order), so the answer can say the balance has grown since. Removed `spaarbank-ijzerberg.md` from `near`, as asked.
- plain-a-21: True fix, rejected. The note gives exactly two box numbers (1361 and 1384), both in `facts`, and one deadline. "Moest" points back to the last return, the only one with a deadline in the notes. Added money-079 (service vouchers no longer go on the return), which is also part of "which box is what".
- plain-a-22: True fix, rejected. The note gives the appointment (3 June) and the day the card was ready (24 June), so the answer is "about three weeks". That she collected it on a later day is nowhere in the notes, and the question does not say so. Removed `travel-documents.md` from `near`, as asked.
- plain-a-23: good. Kept as is.
- plain-a-24 (new, slot plain-40): drafted from the brief alone, then grounded on `personal/koor/ledenvergadering-2026-01-22.md` with choir-008, choir-014, choir-018 and choir-019: the singers, the fee for next season, the account at the end of 2025 and the Christmas profit. Choir-014 is outside the slot's pool, but the answer needs it. `koor-vijfklank.md` (37 singers, a later season) and `koorkosten.md` (fee 95 euro before) are `near`; both also state the new fee of 110 euro, but neither gives the balance or the profit.

Plain-a now has 18 questions (was 23).

## Round 2

Record: `reviews/plain-a-r2.toml` (sitting S16, `reviews/S16-r2-sol.md`).

- plain-a-11: True fix, rejected again. The note names one objective and says the others are "the usual ones", not yet written up. The answer is fully known from the notes: that one objective, and that the rest were not written down. The question claims nothing more. Sol's suggestion would change the wording, which the plan forbids. No change.
- plain-a-20: True fix, partly accepted. Removed money-086 from `facts` and the expected item: the 350 euro standing order became 300 euro on 14 September 2026 (`begroting-2026-herzien.md`), so it was the wrong grounding. The rest is rejected: the balance of 31 August 2026 is the only balance any note gives, and a balance from notes is always given with its date. Facts now money-083, -084, -085.
- plain-a-21: True fix, partly accepted. Removed money-079 (service vouchers): it is not a box, and it was outside the slot's pool. The rest is rejected: the note gives exactly two box numbers (1361, 1384) and one deadline, all in `facts`; "moest" points back to the last return. Facts now money-076, -077, -078.
- plain-a-22: True fix, accepted. The note itself separates "ready" (24 June) from collecting the card with a second appointment, and gives no collection date. "Voor ik ze had" asks for that date. Dropped; the wording was not changed. No spare plain slot is left, so there is no replacement.
- plain-a-24: plan §§3 and 5, accepted. Removed choir-014 (the fee for next season), which was outside the pool of plain-40. "De kas" is the account: the balance at the end of 2025 (choir-018) and the Christmas profit (choir-019); with the singers (choir-008), all from the pool. This also leaves the `near` items without a share in the answer, since both state the 110 euro fee. Facts now choir-008, -018, -019.

Plain-a now has 17 questions (was 18).

## Stage 4b

Last records: `reviews/plain-a-r3.toml` (sitting S16, `reviews/S16-r3-sol.md`). Four questions had an open point on True. Each is redrafted once under ruling 8; the draft keeps the old text as a comment. My reading: the faults of rounds 1 to 3 came before ruling 8, so this is the one redraft, and a fault in the next review drops the question. Four more questions were good on all five points but are out of date only because their family changed to `paraphrase` under ruling 9; they need a recheck, not a change.

- plain-a-11 (`plain-12`) [True, r1 to r3]: redrafted by leaving out the part the notes do not answer (the objectives). Before: "When was my 2025 review with Hilde, what raise did I get and what objectives did we set?" Now: "When was my 2025 review with Hilde, and what raise did I get?" Facts now career-001, career-003 (career-005 out). `check` and `near` unchanged; no other item gives 12 June 2025 or the 3% raise. Still `plain`.
- plain-a-20 (`plain-23`) [True, r1 to r3]: redrafted by leaving out the balance, which the notes give only for 31 August 2026. Before: "Hoeveel rente geeft onze gezamenlijke spaarrekening, en hoeveel staat erop?" Now: "Hoeveel rente geeft onze gezamenlijke spaarrekening?" Facts now money-084, money-085 (money-083 out). `check` "0,75%" and `near` unchanged; only this note gives the joint account's rates (the children's accounts give 1,25% then 1%). Still `plain`.
- plain-a-21 (`plain-24`) [True, r1 to r3]: redrafted by asking for the values only the expected note holds and naming the year. Before: "Welk vak op de belastingaangifte is wat, en tegen wanneer moest ze binnen?" Now: "In welk vak op de belastingaangifte komen het pensioensparen en de kinderopvang, en tegen wanneer moest de online aangifte over 2025 binnen?" Facts, `check` and `near` unchanged (money-076, -077, -078); no other item gives box 1361 or 1384. Still `plain`.
- plain-a-24 (`plain-40`) [True, r2 and r3]: redrafted by asking for the values only the slot's pool holds: "de kas" also took in the new fee (choir-014, outside the pool). Before: "Wat werd er op de algemene vergadering van het koor in januari 2026 gezegd over de kas en de leden?" Now: "Wat werd er op de algemene vergadering van het koor in januari 2026 gezegd over het saldo en het aantal leden?" Facts now choir-008, choir-018 (choir-019, the concert profit, out: it is not the balance). `check` unchanged. `near`: `koor-vijfklank.md` gives 37 singers for 2026-27, `koorkosten.md` the fee; neither gives the balance. Still `plain`.
- plain-a-02, plain-a-13, plain-a-17, plain-a-19: good on all five points in r1; out of date only because the family is now `paraphrase` (ruling 9, as `validate` gives it). No change; recheck only.

Plain-a has 17 questions (13 `plain`, 4 `paraphrase`). No new drafts in this stage.
