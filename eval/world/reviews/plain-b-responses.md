# plain-b: responses to Sol's reviews

## Round 1

Review: `reviews/S16-r1-sol.md`, record `reviews/plain-b-r1.toml`. Three questions sent back; one point rejected, two groundings fixed, one question dropped and replaced.

- `plain-b-01`: good, unchanged.
- `plain-b-02`, Natural: rejected. "Wat zei de juf over zijn lezen?" is how a Flemish parent says it; "hoe gaat het met zijn lezen" is everyday speech. The wording stays as drafted. True: fixed. The teacher's eye-test advice (`kids-009`) is now grounded beside the 14 letters (`kids-008`). Her remarks that his pace is normal and that we should read books together hold no value, so no fact exists for them; they stand in the same expected engram.
- `plain-b-03`: good, unchanged. The minor note on `near` was not applied, to keep the record current.
- `plain-b-04`, True: fixed. The question asks what Elke noted, so all main points of the note are now grounded: fever start (`kids-055`), peak (`kids-056`), visit date (`kids-057`), diagnosis (`kids-058`), antibiotic (`kids-059`) and weight (`kids-062`). The medication schedule leaves `near`, because it states the same antibiotic and so does not answer differently.
- `plain-b-05`, True: dropped. The calendar note holds only the autumn, Christmas and spring breaks and one closed day; no note has the rest of the school year, so the grounding cannot be fixed. Slot `plain-30` is left free.
- `plain-b-06`: good, unchanged.
- `plain-b-07`: new, from spare slot `plain-45`, drafted from its brief alone and then grounded on `personal/reizen/decision-travel-insurance.md` (`travel-074`, `travel-075`, `travel-076`). A first replacement from spare `plain-40` was dropped unused, because `plain-a` took that slot in the same round.

## Round 2

Review: `reviews/S16-r2-sol.md`, record `reviews/plain-b-r2.toml`. Two questions sent back, both on True. Both points accepted; both questions dropped, because the missing parts have no fact and a question unit adds none. No spare plain slot is left, so the new drafts come from this unit's own later slots, each from the brief alone.

- `plain-b-01`: not sent back, unchanged.
- `plain-b-02`, True: accepted, dropped. The teacher's main feedback (14 letters is normal, read books together without forcing it) stands in the engram but in no fact, so the grounding cannot be fixed. Slot `plain-27` is left free.
- `plain-b-03`: not sent back, unchanged.
- `plain-b-04`: good, unchanged.
- `plain-b-06`: not sent back, unchanged.
- `plain-b-07`, True: accepted, dropped. The reasons for the yearly cover stand in the engram but in no fact. Slot `plain-45` is left free.
- `plain-b-08`: new, from slot `plain-32`. Grounded on `personal/lopen/10km-aalst-2025.md` with the race date and finish time (`running-029`, `running-030`); `near` are the Leuven 10 km and the Heverlee half marathon, which give other times.
- `plain-b-09`: new, from slot `plain-34`. Grounded on `personal/lopen/fuelling-long-runs.md` (`running-089`, `running-090`, `running-091`); `near` adds the Heverlee race note, which gives gels by kilometre on race day.
- Draft from slot `plain-33` ("What did I write about my shin pain in November 2025?"): dropped at grounding, unused. The Aalst race note also writes about the shin, and of the shin story only the five days of rest are a fact.

## Stage 4b

Last record: `reviews/plain-b-r3.toml` (sitting S16, `reviews/S16-r3-sol.md`). One question had an open point. New questions come from the free plain slots of Q0-1 and Q0-7, each drafted from its brief alone; all 16 drafts were saved before any engram, fact or manifest was opened.

- `plain-b-08` (`plain-32`) [True, r3]: redrafted once under ruling 8, by asking for a value only the race note holds. Before: "Hoe ging mijn wedstrijd in Aalst in november 2025?" Now: "Welke tijd liep ik op mijn wedstrijd in Aalst in november 2025?" Facts, `check` and `near` unchanged (`running-029`, `running-030`); `world.py find 0:56:12` gives only this note. The draft keeps the old text as a comment. Still `plain` (Aalst in the title). A fault in the next review drops it.
- `plain-b-09`: good on all five points; the minor note on `near` was not applied, to keep the record current.
- `plain-b-10` (`plain-31`): new. Home party cost, 712 euro (`kids-093`). The school bill gives only the 12 euro school part, so it stays in `near`.
- `plain-b-11` (`plain-37`): new. Programme of the spring concert 2026 (`choir-095`).
- `plain-b-12` (`plain-38`): new. All choir costs (`choir-010` to `-013`, `-016`). The writer added `choir-014` (fee 2026-27, 110 euro), which is outside the slot's pool: the question asks for all costs, and the note gives that fee. The club card and the meeting note also give the 110 euro fee, but neither lists Elke's costs; both are in `near`.
- `plain-b-13` (`plain-39`): new. Ticket price, tickets Elke sold, audience (`choir-049` to `-051`).
- `plain-b-14` (`plain-41`): new. The gîte in Durbuy (`travel-041`).
- `plain-b-15` (`plain-42`): new. Rent 1,180 euro and advance 354 euro paid (`travel-022`, `travel-024`); what is still due follows from the two. No other item gives the winter rent's balance.
- `plain-b-16` (`plain-44`): new. Train time and ticket price to Copenhagen (`travel-070`, `travel-071`).
- `plain-b-17` (`plain-46`): new. Meat and beer in the stoofvlees (`everyday-009`, `everyday-011`).
- `plain-b-18` (`plain-47`): new. Rinse-aid dose set to 4 (`everyday-058`).
- `plain-b-19` (`plain-49`): new. Sinterklaas 2025 gifts and budget per child (`everyday-278` to `-280`).
- `plain-b-20` (`plain-52`): new. Plate of the grey estate car (`everyday-250`).
- `plain-b-21` (`plain-53`): new. Yearly gas use 11,800 kWh (`house-046`).
- `plain-b-22` (`plain-54`): new. 21 years left on the old loan (`money-040`). The decision note says "ruim twintig jaar", a different value; it stays in `near`.
- Drafts from `plain-35`, `plain-43` and `plain-48`: dropped at grounding. Each is in a language other than its note's (English to a Dutch note, Dutch to an English note, English to a Dutch note), so it fits `cross_language`, not `plain`. The drafts stay as the record.

## Record round 4

Review: `reviews/S18-r4-sol.md`, record `reviews/plain-b-r4.toml`. Five questions sent back, all on True. All five points accepted. None of the five was redrafted before, so each is redrafted once under ruling 8 to remove exactly that fault. A fault in the next review drops it. The drafts file keeps each old text as a comment.

- `plain-b-01`, `plain-b-03`, `plain-b-04`, `plain-b-06`: not in this record, unchanged.
- `plain-b-08`: good, unchanged.
- `plain-b-09`: not in this record, unchanged.
- `plain-b-10` (`plain-31`) [True]: redrafted. Before: "Hoeveel heeft het lentefeest van Tuur gekost?" Now: "Hoeveel heeft het feest thuis voor het lentefeest van Tuur gekost?" The note gives only the cost of the party at home; the school charge is not in it. Facts, `check` and `near` unchanged (`kids-093`). Still `plain`.
- `plain-b-11`: good, unchanged.
- `plain-b-12` (`plain-38`) [True]: redrafted. Before: "Wat kost het koor mij allemaal?" Now: "Wat heeft het koor mij gekost in het seizoen 2025-26?" It now asks for the finished season, which the slot's pool covers. Facts now `choir-010` to `choir-013`; `choir-014` (outside the pool) and `choir-016` (season 2026-27) are out. `check` and `near` unchanged. Still `plain`.
- `plain-b-13` (`plain-39`) [True]: redrafted. Before: "Hoeveel tickets hebben we verkocht voor het kerstconcert van 2025, aan welke prijs, en hoeveel volk was er?" Now: "Hoeveel tickets heb ik verkocht voor het kerstconcert van 2025, aan welke prijs, en hoeveel volk was er?" The note gives only Elke's own sales. Facts and `check` unchanged. The dress rehearsal leaves `near`, as Sol suggested: it gives no ticket figures. Still `plain`.
- `plain-b-14`: good, unchanged.
- `plain-b-15`: good, unchanged.
- `plain-b-16` (`plain-44`) [True]: redrafted. Before: "What did I find out about going to Copenhagen by train?" Now: "How long is the train to Copenhagen, and what did a return ticket cost when I checked?" It now asks for the two values the note holds, not for the outcome of the comparison. Facts, `check` and `near` unchanged (`travel-070`, `travel-071`). Still `plain`.
- `plain-b-17`: good, unchanged.
- `plain-b-18`: good, unchanged. The minor note on `near` was not applied, to keep the record current.
- `plain-b-19` (`plain-49`) [True]: redrafted. Before: "Wat kregen de kinderen van Sinterklaas in 2025, en hoeveel was het budget per kind?" Now: "Welke cadeaus stonden er op de lijst voor Sinterklaas 2025, en hoeveel was het budget per kind?" It now asks what was on the list, not what the children got. Facts, `check` and `near` unchanged (`everyday-278` to `-280`). Still `plain`.
- `plain-b-20`: good, unchanged. The minor note on `near` was not applied, to keep the record current.
- `plain-b-21`: good, unchanged.
- `plain-b-22`: good, unchanged.

## Record round 5

Review: `reviews/S18-r5-sol.md`, record `reviews/plain-b-r5.toml`. Two questions sent back, both on True. Both points accepted. Both questions were redrafted in round 4, so under ruling 8 each is dropped, not redrafted again. Their slots are used up (ruling 11); no new question is drafted, because the task allows a new draft only after a Natural fault. The drafts file keeps both texts with a note.

- `plain-b-01`, `plain-b-03`, `plain-b-04`, `plain-b-06`, `plain-b-08`, `plain-b-09`, `plain-b-11`, `plain-b-14`, `plain-b-15`, `plain-b-17`, `plain-b-18`, `plain-b-20`, `plain-b-21`, `plain-b-22`: not in this record, unchanged.
- `plain-b-10`: good, unchanged. The minor note on `near` was not applied, to keep the record current.
- `plain-b-12`: good, unchanged. The minor note on `near` was not applied, to keep the record current.
- `plain-b-13` (`plain-39`) [True]: accepted, dropped. The note gives Elke's 14 tickets only up to the dress rehearsal, not for the whole concert. Second fault after the round 4 redraft.
- `plain-b-16`: good, unchanged. The minor note on `near` was not applied, to keep the record current.
- `plain-b-19` (`plain-49`) [True]: accepted, dropped. The list also holds a bike bell for Tuur and a possible sketchbook for Mila, and no fact covers them. Second fault after the round 4 redraft.
