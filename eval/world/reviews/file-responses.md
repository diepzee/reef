# file: responses to reviews

Writer: claude-opus-5.5. Reviewer: gpt-6.2-sol. Record: `file-r1.toml`; summary: `S16-r1-sol.md`.

## Round 1

- file-01: good; no change.
- file-02: kept, wording unchanged; point rejected. "Hoeveel opzegtermijn heb ik bij Zonnedauw?" is ordinary Flemish Dutch, built like "hoeveel bedenktijd heb ik?". People ask it in just these words about a job or a contract. The `near` point is rejected too. Plan §3 defines `near` as a neighbour a word search may return that does not answer. `keuze-energieleverancier-2025.md` shares the subject and the words (Zonnedauw, opzeggen) and answers leaving differently: the new supplier cancels, and they need do nothing. So it stays.
- file-03: good; no change. The `near` suggestion is optional and is not taken: the 2026 service note is the engram the file is attached to. A word search will find it, and it does not give the number.
- file-04: good; no change.
- file-05: dropped (D3). The point holds. "Dit jaar" moves with the date, and the slot's brief itself asks for "this year's" bill, so no honest grounding fixes it. The spare `file-20` replaces it, drafted from its brief alone before any item was opened. `begroting-2027-jaarkosten.txt` now has no question. If Q0-6 gives slot `file-05` a new brief that names the 2026 bill, a new draft can follow.
- file-06: good; no change. The `near` suggestion is optional and is not taken: the January visit note is the engram the file is attached to. A word search will find it, and it gives no dose.
- file-20: new, from spare slot `file-20`. "What's the notice period for ending the Vlaamse Kreken contract?" is grounded in `work-317`, with the check "Either party may end the contract with 6 months' notice". That line stands only in `vlaamse-kreken-contract-terms.md`; no engram gives a notice period for Vlaamse Kreken. `near`: the customer sheet and the kick-off note discuss the contract and give no notice period. The Dender-Oost sheet is the other customer contract and says only that it is renewed yearly.

## Stage 4b

Open items: none. All six pilot questions (file-01, -02, -03, -04, -06, -20) are good on every point in their latest record (`file-r1.toml`, `file-r2.toml`); `S16-r3-sol.md` holds no point on this unit.

- file-05: redraft under ruling 8 (round 1 found Stable `fix`: "dit jaar"; Natural was good). The earlier text asked for "dit jaar"'s bill; its draft was removed from the drafts file in the pilot, so the exact words are not on record. New draft, from the brief alone, names the year: "Hoeveel was onze onroerende voorheffing in 2026?". Grounded in `money-036`, check "aanslag 2026: 1.096 euro". No engram gives the amount.
- file-07: new. `kids-039`, check "Een les van groep 3 duurt 45 minuten". Neither swimming note gives a lesson length.
- file-08: new. `travel-017`, check "Beddengoed huren: 14 euro per bed". The booking note and packing list weigh renting against bringing sheets but give no price.
- file-09: new. `everyday-053`, check "Nummer: vf26-0417". The number stands only in the invoice.
- file-10: new. `everyday-328`, check "set winterbanden op velgen 690 euro". The car notes name the winter tyres but give no price.
- file-11: new. `career-090`, check "Netto te betalen 3.542,43". The raise is the 2.5% from 1 July 2026, so July is the first payslip after it. The contract note gives the gross (5.278,75), not the net.
- file-12: new. `choir-088`, check "De eerste repetitie in 2027 is op donderdag 7 januari". No choir engram gives the January date.
- file-13: new. `work-059`, check "24 months of raw readings take about 12 gigabytes". ADR-005 gives only the extra cost (14 euro a month).
- file-14: new. `work-313`, check "Expected downtime: about 40 minutes". The 2.2 release notes say there is downtime but not how long.
- file-15: new. `work-318`, check "Kwelwater answers a critical fault within 4 hours". The only other "4 hours" (incident log) is a Dender-Oost outage, not a response time.
- file-16: new. `career-061`, check "Peilnet alerts launched by 31 December 2026 weight 30%". The review note says the weights are on the form and gives none.
- file-17: new. `running-702`, check "Week 4 17 August - 23 August recovery 28 km". The 28 km in `herstelschema-2026.md` is the peak week of the knee recovery schedule, not a recovery week of the half marathon schedule; kept as `near`.
- file-18: new. `travel-054`, check "Request number: 26-0147". The how-to says the itinerary carries a request number; only the itinerary gives it.
- file-19: dropped at grounding. The draft asks how many kilometres Elke ran in her first taper week. The pool fact (`running-135`, 34 km) is the planned total in the schedule, and the October log gives no week total, so no pool fact answers what she ran. The draft stays in `drafts/file.toml` as the record.
- file-21: new. `travel-056`, check "departs Copenhagen 18:35". The trip note says only that the flight back is in the evening.

## Record round 4

Review: `reviews/S20-r4-sol.md`, record `reviews/file-r4.toml`. Three questions have a point that is "fix": file-13, file-14 and file-21. None was redrafted before, so each is redrafted once under ruling 8. A fault in the next review drops it. The drafts file keeps each old text as a comment. The seven minor `near` points are rejected once, with the reason below.

- file-05: good on all five; no change.
- file-07: good on all five; `near` point rejected. No note gives a lesson length (no "minuten" in any kids note), so there is no competing value to name. The three swimming notes are what a word search returns first and do not answer: that is what plan §3 asks of `near`. No change.
- file-08: good on all five; `near` point rejected. No note gives a price for bed linen; the booking note and packing list only weigh renting against bringing sheets. They stay as the neighbours a search returns. No change.
- file-09: good on all five; `near` point rejected. No note gives an invoice number. The washer notes are the neighbours a search returns and do not answer. No change.
- file-10: good on all five; `near` point rejected. No note gives a price for the winter tyres. The car notes are the neighbours a search returns and do not answer. No change.
- file-11: good on all five; no change.
- file-12: good on all five; no change.
- file-13: True "fix". Redrafted once under ruling 8, by asking for a value only the file holds: Okan's estimate for 24 months, which is the one sizing figure (150 sensors). Before: "How much disk space will the raw readings take now that we keep them longer?" Now: "How much disk space did Okan estimate for 24 months of raw readings?" ADR-005 says Okan's estimate is attached to it. Facts, `check` and expected file unchanged (`work-059`). The `near` point is rejected: no note gives a storage figure in gigabytes (`find` and a search for "gigabyte" and "GB" give only the file), so the ADRs stay as the neighbours a search returns.
- file-14: True and No assumption "fix". Redrafted once under ruling 8: the upgrade is past, so it now asks how long the outage was expected to be. Before: "How long will Peilnet be offline during the 2.2 upgrade?" Now: "How long did we expect Peilnet to be offline for the 2.2 upgrade?" The 16 September sync gives the actual 38 minutes and "faster than we said", but not the 40; it is now in `near`, as Sol suggested. The 2.3 and 2.1 release notes are taken out of `near`; the 2.2 release note stays. Facts, `check` and expected file unchanged (`work-313`).
- file-15: good on all five; `near` point rejected. No note gives a response time for a critical fault. The customer notes and the Dender-Oost contract note are the neighbours a search returns and do not answer. No change.
- file-16: good on all five; `near` point rejected. No note gives a weight for the alerts launch; the review note says the weights are on the form. No change.
- file-17: good on all five; no change.
- file-18: good on all five; `near` point rejected. No note gives a request number; the how-to says only that the itinerary has one. No change.
- file-20: not in this record; its latest record (`file-r2.toml`) is good. No change.
- file-21: No assumption "fix". Redrafted once under ruling 8, by naming the date: the flight was on 13 February 2026. Before: "What time does my flight home from Copenhagen leave?" Now: "What time was my flight home from Copenhagen in February 2026?" Facts, `check`, `near` and expected file unchanged (`travel-056`).
