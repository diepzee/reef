# L0: responses to the reviews

Writer: claude-opus-5.5. Reviewer: gpt-6.2-sol.

## Round 1

Numbers follow `reviews/S4-r1-sol.md`.

1. l-04, fixed: the role is now "the HR partner", and the brief and question ask for that one person's own extension, which is what people-238 holds.
2. l-08, rejected: the insurance-policy notes are Hoeksteen's own policies (plan section 2), so naming the insurer there is needed for realism (A11) and allowed by plan section 4; the context now also bars them from role terms, from saying how to report damage and from Hoeksteen's phone number.
3. l-09, rejected: money-038 and money-039 do not name IJzerberg, and F-money already writes them as "de huidige lening"; the context now says so, so there is no conflict to resolve.
4. l-10, fixed: the context now says only the source tells where the savings are kept; the children's savings log neither names IJzerberg nor links its card (F-money's outline must drop that link).
5. l-11, fixed: the context now says no other note names Sarah or links her card; the November 2025 meeting is written without the teacher's name (F-kids must restate kids-001 without her).
6. l-12, fixed: the context now says Mila's March visit neither names Leen nor links her card (F-kids must restate kids-065 and kids-068 and drop the link).
7. l-17, rejected: the chalet is the thing booked, so the booking notes and the rental terms must name it (A11); plan section 4 allows that, and the context now bars them from "vakantiehuis" and from the key-box code.
8. l-18, fixed: the context now says only the service note states everyday-240 and links Tom's card; the purchase note may name the garage only (F-everyday-b must move the fact and drop the link).
9. l-01, fixed: the context gives 1 April 2026 as the start of Bram's role and 6 October 2026 as the date of the source, separately.
10. l-14, fixed: the comment now gives 20 July as the writing date and 27 July as the start of the twelve-week plan.
11. l-17, fixed: the brief now gives Elke a practical reason, the winter stay at the same house, and the question asks for the code of the July stay.

## Round 2

Numbers follow `reviews/S4-r2-sol.md`.

1. l-04, rejected: right in substance, but the stale anchor sits in F-career's outline and the comment on career-241, which L0 may not write; pairs.toml now spells out the exact bridge anchor, "the HR partner [[people/nathalie-ostyn.md]]", for F-career to copy.
2. l-08, fixed: the pair is dropped, because the policy notes must name Hoeksteen to be real and the card's own name says "insurer", so no row can make the claim note necessary; the id is not reused and 16 pairs remain (12 needed).
3. l-10, rejected: right in substance, but the two-way link sits in F-money's outline, which L0 may not write; the context now names gezin/geld/spaarrekeningen-kinderen.md and says neither it nor the card links the other.
4. l-11, rejected: right in substance, but kids-001 and its outline entry belong to F-kids, which L0 may not write; the context now says kids-001 is stated without Sarah's name.
5. l-12, rejected: right in substance, but kids-065, kids-068 and the March card link belong to F-kids, which L0 may not write; the context now says both facts are stated without Leen's name and the March note has no card link.
6. l-17, fixed: the pair is dropped, because the booking notes must name the chalet with its July dates to be real and the card alone then answers, so no row can make the trip note necessary; the id is not reused.

## Round 3

Numbers follow `reviews/S4-r3-sol.md`. Rulings 5 and 6 let one worker fix these across units.

1. l-04, fixed: F-career's outline and the comment on `career-241` now give the bridge anchor as "the HR partner [[people/nathalie-ostyn.md]]"; bare "HR" stays the department's word and is never the bridge.
2. l-10, fixed: in F-money's outline the IJzerberg card no longer links the children's savings log, and the log links `spaarrekeningen.md` instead of the card; `money-088` to `money-092` no longer list IJzerberg in `about`.
3. l-11, fixed: `kids-001` now gives the meeting date without Sarah's name, and `kids-001` and `kids-002` no longer list her in `about`; the results stay.
4. l-12, fixed: `kids-065` and `kids-068` now say "the doctor" instead of Leen's name and no longer list her in `about`; the March visit no longer links her card, and the date and suspected hay fever stay.
5. l-08 and l-17, no change: ruling 6 accepts sixteen pairs and no pair is added; the header of `links/pairs.toml` now records this.
