# paraphrase-a: responses to review

Writer: claude-opus-5.5. Reviewer: gpt-6.2-sol.

## Round 1

Review: `reviews/S16-r1-sol.md`, record `reviews/paraphrase-a-r1.toml`. All 23 questions were sent back on Fits: each shares distinctive words with its answer. That is right; the tool finds the same. The wording may not be edited, so 19 questions move to `plain`, the family they fit, unchanged. Four are dropped. Two come from the spares `para-11` and `para-44`, drafted from the brief alone; both share words with their answer too, so both are `plain`. No free `plain` slot expects these engrams, so each question keeps its `para` slot and only its family changes. The tool refuses that (schema: family differs from its slot's); see the note at the end.

- `paraphrase-a-01` (`para-01`) [Fits, No assumption]: accepted, dropped. No note names a red warning, and the wording may not be edited. Its place goes to the spare `para-11`.
- `paraphrase-a-02` (`para-02`) [Fits]: accepted, moved to `plain`. `adr-006-reading-interval.md` is taken out of `near`.
- `paraphrase-a-03` (`para-03`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-04` (`para-04`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-05` (`para-05`) [Fits]: accepted, moved to `plain`. `peilnet-sync-2026-09-16.md` is taken out of `near`.
- `paraphrase-a-06` (`para-06`) [True, Fits]: accepted, dropped. The question asks what the other customer wants. Geert's request to choose which sites get texts has no fact, and this unit cannot add one. So the grounding cannot cover the answer. Its place goes to the spare `para-44`.
- `paraphrase-a-07` (`para-07`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-08` (`para-08`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-09` (`para-09`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-10` (`para-10`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-11` (`para-12`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-12` (`para-13`) [True, Fits, No assumption]: accepted, dropped. Mileage is entered as kilometres, without receipts, so "my mileage receipts" assumes what the note does not say. No spare is left.
- `paraphrase-a-13` (`para-14`) [Fits]: accepted, moved to `plain`. `one-on-one-topics.md` is taken out of `near`.
- `paraphrase-a-14` (`para-15`) [True, Fits]: Fits accepted, moved to `plain`. True rejected. The question asks where the key is and then what the pressure should be; "daarna" means after using that key. The how-to puts the pressure check right after bleeding with the key (step 5), and `house-308`, `house-309` give the values.
- `paraphrase-a-15` (`para-16`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-16` (`para-17`) [Fits]: accepted, moved to `plain`. The grounding already holds the 3-month wait for disputes with contractors (`house-262`) beside the start date (`house-259`), so "vanaf wanneer" is answered in full.
- `paraphrase-a-17` (`para-18`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-18` (`para-19`) [Fits]: accepted, moved to `plain`. The reason the note gives, the roof replacement, is the answer to "waarom" (`house-039`).
- `paraphrase-a-19` (`para-20`) [Fits]: accepted, moved to `plain`. `verzekeringen-hoeksteen.md` is taken out of `near`.
- `paraphrase-a-20` (`para-21`) [Fits]: accepted, moved to `plain`.
- `paraphrase-a-21` (`para-22`) [Fits, No assumption]: accepted, dropped. The question says a sports club took money wrongly; no note says so. No spare is left.
- `paraphrase-a-22` (`para-23`) [True, Fits]: accepted, moved to `plain`. True: the grounding now adds the standing order of 25 euro a month per child (`money-088`), so the answer is the balance of 30 June 2026 plus what goes in each month since. That is all the notes hold. `spaarbank-ijzerberg.md` is taken out of `near`.
- `paraphrase-a-23` (`para-24`) [True, Fits, No assumption]: Fits accepted, moved to `plain`. True and No assumption rejected. "Hoeveel hebben we teruggekregen" asks the amount of the refund. The assessment gives it in those words, "1.371 euro terug", and says it goes to the joint account. The question does not hinge on the day the money arrived.
- `paraphrase-a-24` (`para-11`, new, `plain`): "How did the first week of the Dender-Oost pilot go, and what was the problem with the site that kept dropping out?" Expects `peilnet-sync-2026-01-21.md`, facts `work-039` (97.2 percent uptime) and `work-040` (one site needs a longer mast). It shares "first", "week", "pilot", "site", "dropping" and the customer's name with the note, so it is `plain`. `one-on-one-log-hilde.md` is added to `near`: it calls the first week rough but gives neither figure nor cause.
- `paraphrase-a-25` (`para-44`, new, `plain`): "Hoe lang op voorhand moet ik een opleiding aanvragen, en hoeveel opleidingsdagen krijg ik per jaar?" Expects `opleidingsbudget.md`, facts `career-068` (4 weeks) and `career-067` (3 days). It shares "opleiding", "aanvragen", "voorhand" and "opleidingsdagen", so it is `plain`. `near`: the course decision (only "weken op voorhand"), the leave how-to (14 days for leave) and the October one-on-one.

**Needs a decision outside this unit.** All 25 drafts of this unit, the two fresh ones included, share distinctive words with their answer. A natural question about a note of 150 to 300 words nearly always does. The paraphrase rule (no distinctive word in common with title and body, prefixes matching) seems out of reach for natural questions. This unit now adds no `paraphrase` question, and the family needs 40. Two things need the integrator or the owner: (1) the 21 moved questions sit on `para` slots, which the schema line refuses; the `para` slots would need to become `plain` slots in `slots/Q0-2.toml`, or be given matching `plain` slots; (2) whether the paraphrase family's definition or minimum changes. The four dropped items also leave "names no item of the world" lines in `reviews/paraphrase-a-r1.toml`, as in the other units that dropped questions.

## Round 2

Review: `reviews/S16-r2-sol.md`, record `reviews/paraphrase-a-r2.toml`. Sol judged 19 of 21 questions good on all five points. The blocking finding on every one is the slot: a `plain` question sits on a `para` slot (plan sections 3 and 5). Sol's fix, a compatible `plain` slot or a matching spare, is not open: no `plain` slot expects any of these engrams (checked across all six slot files), and all five `para` spares are taken (para-11 and para-44 here, para-33, para-50 and para-51 by paraphrase-b). The wording may not change, so no question can become a `paraphrase` one. So every question leaves the set. The 20 good ones stay in `questions/paraphrase-a.toml` as comments, grounded and with this round's fixes, ready to restore unchanged if their slots become `plain` slots. No new draft is written: no spare is left, and the four free slots of this unit (para-01, 06, 13, 22) had their drafts judged in round 1.

- `paraphrase-a-02` (`para-02`) [slot]: accepted. Held out; no `plain` slot or spare to move to.
- `paraphrase-a-03` (`para-03`) [slot]: accepted. Held out. `cos-14` expects the same engram but is a `change_of_subject` slot, so it does not fit.
- `paraphrase-a-04` (`para-04`) [slot]: accepted. Held out.
- `paraphrase-a-05` (`para-05`) [slot]: accepted. Held out.
- `paraphrase-a-07` (`para-07`) [slot]: accepted. Held out.
- `paraphrase-a-08` (`para-08`) [slot]: accepted. Held out.
- `paraphrase-a-09` (`para-09`) [slot]: accepted. Held out.
- `paraphrase-a-10` (`para-10`) [slot]: accepted. Held out.
- `paraphrase-a-11` (`para-12`) [slot]: accepted. Held out.
- `paraphrase-a-13` (`para-14`) [slot]: accepted. Held out.
- `paraphrase-a-14` (`para-15`) [slot]: accepted. Held out.
- `paraphrase-a-15` (`para-16`) [slot]: accepted. Held out.
- `paraphrase-a-16` (`para-17`) [slot]: accepted. Held out.
- `paraphrase-a-17` (`para-18`) [slot]: accepted. Held out.
- `paraphrase-a-18` (`para-19`) [slot]: accepted. Held out.
- `paraphrase-a-19` (`para-20`) [slot]: accepted. Held out. `id-11` expects the same engram but is an `identifier` slot, so it does not fit.
- `paraphrase-a-20` (`para-21`) [slot]: accepted. Held out. `cos-07` expects the same engram but is a `change_of_subject` slot.
- `paraphrase-a-22` (`para-23`) [slot, True]: slot accepted, held out. True accepted: the standing order (`money-088`) is taken out of the grounding, so the answer is the last noted balances of 30 June 2026 (`money-091`, `money-092`), which is what the brief asks for ("the last time she noted"). Sol's new wording is not used; the text stays the draft.
- `paraphrase-a-23` (`para-24`) [slot, True, No assumption]: accepted, dropped for good. "Teruggekregen" says the money came in; the assessment only says it is due back. A No assumption fault is not reworded.
- `paraphrase-a-24` (`para-11`) [slot, near]: accepted. `one-on-one-log-hilde.md` is taken out of `near`. Held out.
- `paraphrase-a-25` (`para-44`) [slot, near]: accepted. `one-on-one-2026-10-06.md` is taken out of `near`. Held out.

**Needs a decision outside this unit**, as in round 1. This unit now adds no question at all, and the `paraphrase` family has none toward its 40. Natural questions about these notes share words with them, so the family's word rule looks out of reach without bending wording, which the owner forbids. Two choices for the integrator or the owner: (1) turn the 20 `para` slots of the held-out questions into `plain` slots in `slots/Q0-2.toml`, and restore the questions from the comments unchanged; (2) decide whether the `paraphrase` definition or minimum changes. The records `paraphrase-a-r1.toml` and `paraphrase-a-r2.toml` now name items that are not in the set ("names no item of the world"); only the integrator or reviewer can clear those.

## Stage 4b

Last records: `reviews/paraphrase-a-r2.toml` (S16-r3 judged no question of this unit). Under ruling 9 the 20 held-out questions are back, unchanged, each in the family the tool gives (9 `paraphrase`, 11 `plain`). Their r2 records are good on all five points but out of date, because the family or `near` changed; they need a recheck only. One question in the set had an open point, and five dropped questions have open records.

- `paraphrase-a-22` (`para-23`) [True, r2]: redrafted once under ruling 8, by naming the date. Before: "Hoeveel geld hebben Tuur en Mila op de bank?" Now: "Hoeveel geld hadden Tuur en Mila eind juni 2026 op de bank?" The balances of 30 June 2026 (`money-091`, `money-092`) are the last ones noted, and no other item gives them (`world.py find 1.836`, `1.402`). Grounding, `check` and `near` unchanged; the draft carries the old text as a comment. Still `plain` (Mila, Tuur in the title).
- `paraphrase-a-23` (`para-24`) [True, No assumption, r1 and r2]: stays dropped. Two rounds found the same fault, so under ruling 8 it does not come back.
- `paraphrase-a-01` (`para-01`) [Fits, No assumption, r1]: stays dropped. Its slot is free, and in this stage another unit of the family takes the free slots, so this unit does not redraft on it.
- `paraphrase-a-06` (`para-06`) [True, r1]: stays dropped, for the same reason: its slot is free for the other unit.
- `paraphrase-a-12` (`para-13`) [True, No assumption, r1]: stays dropped, for the same reason.
- `paraphrase-a-21` (`para-22`) [No assumption, r1]: stays dropped, for the same reason.
