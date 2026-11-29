# Responses of unit follow_up-b

Writer: claude-opus-5.5. Reviewer: gpt-6.2-sol.

## Round 1

Record: `follow_up-b-r1.toml` (sitting S16).

- **follow_up-b-01** (fu-16, Porto parking and departure): dropped. Sol is right. The note gives the parking price as planned and still lists "parking reserveren", so "hoeveel hebben we betaald" assumes a payment no note records (No assumption). In turn 2, "vertrokken" can mean leaving home or the flight (Fits, True). The rules say to drop, not reword.
- **follow_up-b-02** (fu-17, Copenhagen fee and flight): dropped. Sol is right. Both amounts come from the estimate for the travel desk. The expense log says the trip cost more than the estimate, so the actual fee and fare are not in any note. No grounding can fix this.
- **follow_up-b-03** (fu-18): kept, unchanged. Good on every point. Point on `near` not followed: plan section 3 defines `near` as neighbours a word search may return "that do not answer". The two concert notes share the subject and give no audience count, which is what `near` is for.
- **follow_up-b-04** (fu-19): kept, unchanged. Good on every point. Point on `near` not followed, for the same reason as 03. `koorkosten.md` shares the subject (choir money) and gives no choir balance.
- **follow_up-b-05** (fu-20, meeting time and sprint length): dropped. Sol is right. "And how long are our sprints?" makes sense alone (Fits). The brief asks for a second fact with its own subject, so no honest draft from it can depend on turn 1.
- **follow_up-b-06** (fu-21): kept, unchanged. Good on every point. Point on `near` not followed, for the same reason as 03. Both quotes share the subject (works on the house) and give no energy label.
- **follow_up-b-07** (fu-22, new): Tuur's lentefeest, total cost and the caterer's share. Drafted from the brief alone, then grounded on kids-093 and kids-094. For Sol: the school bill holds 12 euro for the lentefeest at school. The note says that part is not counted in the party total, so I put the school bill in `near`.
- **follow_up-b-08** (fu-23, new): Mila's swimming camp in 2026, the week and the price. Drafted from the brief alone, then grounded on kids-100 and kids-101. I wrote "in 2026", not "deze zomer", to keep B4 and Stable. For Sol: `zwembrevetten-mila.md` gives the camp's last day (10 July 2026), not the week. Please judge whether that counts as a second answer.
- **follow_up-b-09** (fu-25, new): the 2027 budget, the amount per month for the children and for the car. Drafted from the brief alone, then grounded on money-028 and money-029.
- **fu-30, fu-31, fu-32 (spare slots)**: not used. I drafted and grounded all three first. Then `validate` showed that follow_up-a had taken the same three spares. I withdrew mine.
- **fu-24 (own slot)**: drafted and dropped before grounding. Draft: "How long was the app down when the certificate expired?" then "And how many minutes of readings did we lose when the database disk filled up?" Turn 2 has to name a second outage, so it makes sense alone and does not fit `follow_up`. The fault is in the slot's brief.

## Round 2

Record: `follow_up-b-r2.toml` (sitting S16, `S16-r2-sol.md` findings 33 and 34).

- **follow_up-b-03** (fu-18): kept, unchanged. Not sent back.
- **follow_up-b-04** (fu-19): kept, unchanged. Not sent back.
- **follow_up-b-06** (fu-21): kept, unchanged. Not sent back.
- **follow_up-b-07** (fu-22, Tuur's lentefeest): dropped. Sol is right on True: "in totaal" can include the 12 euro at school, which the note leaves out of its 712 euro. Grounding cannot fix it: the 12 euro is not in the expected engram, and a `follow_up` item must state every fact. The rules say drop, not reword.
- **follow_up-b-08** (fu-23, Mila's swimming camp): dropped. Sol is right on True: `zwembrevetten-mila.md` dates the camp's last day to 10 July 2026, which gives the week. That note's manifest does not state kids-100, so it cannot be added as an expected item. Dropped, not reworded.
- **follow_up-b-09** (fu-25): kept, unchanged. Good on every point.
- **follow_up-b-10** (fu-26, new): the robot vacuum's schedule, then when the main brush was last replaced. Drafted from the brief alone, then grounded on everyday-066 and everyday-067 in `robot-vacuum-log.md`. `world.py find` shows no other note with the schedule or the brush.
- **follow_up-b-11** (fu-27, new): the dishwasher's rinse-aid setting, then how often the salt needs topping up. Drafted from the brief alone, then grounded on everyday-058 and everyday-059 in `dishwasher-log.md`. For Sol: `waterontharder-zout.md` also says "about every 6 weeks", but for the water softener's salt. After turn 1 the salt is the dishwasher's, so I put that note in `near`, not in `expect`. Please judge whether it counts as a second answer.
- **Choice of slots**: fu-26 and fu-27 are this unit's own unused slots. I took them over fu-30 to fu-32, whose ownership the two units' notes disagree on. Both new conversations are in English; the unit's other four are Dutch.
