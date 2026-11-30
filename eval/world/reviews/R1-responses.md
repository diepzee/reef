# R1: responses to review

Unit R1 (`roster.toml`, `timeline.toml`). Writer: Claude Opus 5.5
(`claude-opus-5.5`). Reviewer: OpenAI GPT-6.2 Sol (`gpt-6.2-sol`).

## Round 1

Review: `R1-r1-sol.md`.

1. fixed: every `roles` field is now one flat list holding the Dutch and English terms.
2. fixed: every event date and period end is now an unquoted TOML date.
3. fixed: the data lead is now Okan Sevindik (`p-okan`), with new alias, e-mail and card `personal/people/okan-sevindik.md`.
4. fixed: the designer is now Lotte Wynendaele, with new e-mail and card `personal/people/lotte-wynendaele.md`; the id stays `p-lotte`.
5. rejected: A5 bars names "a reader would recognise", and a curator known in arts databases is not that; Stijn Maes is a common Flemish name, and any replacement would match someone equally obscure.
6. rejected: same reason as 5; a photographer named only in photo credits is not a name a reader would recognise.
7. rejected: same reason as 5; a researcher with a publication list is not recognisable, and renaming Joris would also rename both children.
8. fixed: the garage is now Garage Kesselberg (`o-kesselberg`), in the roster and in t-16; Tom Vanhove keeps his name.
9. fixed: the roofing firm is now Dakwerken Leiendal (`o-leiendal`), with Koen's e-mail at `leiendal.example`, in the roster and in t-13, t-21 and t-33.
10. fixed: the school is now Basisschool Het Klaverveld (`o-klaverveld`), with all school e-mails at `klaverveld.example`, and t-03 updated.
11. fixed: the old supplier is now Stroomvast (`o-stroomvast`), in the roster and in t-10.
12. fixed: the new supplier is now Helderwatt (`o-helderwatt`), in the roster and in t-10.
13. fixed: the swimming club is now Zwemclub De Waterhoentjes (`o-waterhoentjes`).
14. fixed: the Gérardmer rental is now Chalet Bruyère-Haute, card `gezin/reizen/chalet-bruyere-haute.md`, and t-25 updated.
15. fixed: the Durbuy lodging is now Gîte Les Coudriers, and t-07 updated.
16. fixed: the Porto guesthouse is now Casa da Ribeira Azul, and t-20 updated.
17. fixed: Belgium, France, Portugal, Denmark, the Ardennes and the Vosges are now `[[place]]` entries with Dutch aliases, and the Vosges terms are gone from Gérardmer's roles.
18. fixed: home is now Kwikstaartdreef 14, 3010 Kessel-Lo, Kwelwater is at Peilkaai 9, and IJzerberg's address (a real main road) is now IJzerbergplein 6.
19. fixed: role strings no longer carry dates; a comment above Hilde, Bram, Sarah, Wim and Karolien gives the period each role holds, and says "my manager" before 1 April 2026 is Hilde.
20. fixed: a roster comment gives Elke's birth year and age at the freeze and the children's birth years, and says no birthdays are fixed.

## Round 2

Review: `R1-r2-sol.md`.

1. rejected: `PLAN.md` is not an R1 file, so R1 cannot change it; the roster and timeline are the source of names, and the plan's sections 1 and 4 need a sync by whoever owns the plan before L0 starts (reported to the integrator).
2. fixed: the Vlaamse Kreken contact is now Sofie Mortelmans, with e-mail `sofie.mortelmans@vlaamsekreken.example`; the id stays `p-sofie`.
3. fixed: the new manager is now Bram Vercauteren, with new e-mail and card `personal/people/bram-vercauteren.md`, and t-18 and t-22 updated.
4. fixed: the mechanic is now Tom Lievrouw, card `personal/people/tom-lievrouw.md`.
5. fixed: Mila's third-year teacher is now Sarah Verlinde, with new e-mail and card `gezin/people/sarah-verlinde.md`, and t-04 and t-24 updated.
6. fixed: the plumber is now Stijn Moerman, card `gezin/people/stijn-moerman.md`; renaming is cheaper than arguing recognisability again.
7. fixed: the HR contact is now Nathalie Ostyn, with new e-mail and card `personal/people/nathalie-ostyn.md`.
8. fixed: Elke's partner is now Joris Vanmaele, with new e-mail, and the children are Mila Vanmaele and Tuur Vanmaele.
9. fixed: the paediatrician is now Leen Haesaert, alias "dokter Haesaert", card `gezin/people/leen-haesaert.md`.
10. fixed: the physiotherapist is now Ann Bauwelinck, card `personal/people/ann-bauwelinck.md`.
11. fixed: the new energy supplier is now Zonnedauw Energie (`o-zonnedauw`, alias "Zonnedauw"), in the roster and t-10.
12. fixed: the old energy supplier is now Netvonk (`o-netvonk`), in the roster and t-10.
13. fixed: the Durbuy lodging is now Gîte du Vieux Saule, alias "Vieux Saule", and t-07 updated.
14. fixed: the concert venue is now Zaal Ter Wilgen (`pl-ter-wilgen`, alias "Ter Wilgen"), and t-08 updated.
15. fixed: Hilde's new employer is now Hydrolune NV (`o-hydrolune`), with her e-mail at `hydrolune.example`, and t-17 updated.
16. fixed: the school is now Basisschool Het Bramenpad (`o-bramenpad`), with all school e-mails at `bramenpad.example`, and t-03 updated.
17. fixed: the comments above Hilde and Bram now state both sides of 1 April 2026 in Dutch and English: before it Hilde is named only by name and no note uses the manager terms, so each role term points to one card; from it the manager terms mean Bram and the "old manager" terms mean Hilde.
18. fixed: a comment above the suppliers says which terms mean Netvonk up to 31 December 2025 and which mean each supplier from 1 January 2026, and Netvonk's list now holds both sets.
19. fixed: Sarah's and Karolien's comments now give t-04 as the start, 30 June 2026 as the end, and t-24 as a meeting within the period.
20. fixed: Nathalie's `roles` list holds "HR" once.

## Engrams stage, round 3

- New place pl-brussels-airport ("Brussels Airport"), for X-b's Copenhagen itinerary (ruling 7).

## Round 4

- The place pl-brussels-airport ("Brussels Airport") is now pl-zaventem ("Zaventem"), so no file names the airport operator's brand (`reviews/G3-close-sol.md`, point 2).
