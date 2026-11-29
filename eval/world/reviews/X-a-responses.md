## Round 1

- personal/file/peilnet-storage-estimate.md: fixed: 150 sensors is now a round figure to size against, not a two-year forecast, the measurement is no longer placed in March production, and the unlisted "March incident" is gone too.
- personal/file/peilnet-2-2-changelog.txt: fixed: the upgrade text and issue 402 now put the buffering on the gateway when its connection is down, and the work-312 anchor reads "Issue 402: missed sensor readings were not resent after an outage".
- personal/file/vlaamse-kreken-contract-terms.md: fixed: advance billing, indexation, next-working-day support, the two copies and the registered letter are gone; the price line now names the 50-sensor threshold for work-329 and also anchors work-288.
- personal/file/loonbrief-2026-07.txt: fixed: the August loading month is gone; the vouchers just go "op uw elektronische kaart".
- personal/file/review-2026-form.html: fixed: the rating scale and the "above expectations" label are gone, and the training objective now shows only its weight, with no course or deadline.
- gezin/file/zonnedauw-contractvoorwaarden.txt: fixed: the yearly settlement and the weekday hours are gone, and house-051 is taken off this file, since a contract states the supply start, not the family's decision; E-house-a states that fact.
- gezin/file/onderhoudsrapport-cv-ketel-2026.txt: fixed: it is now a report with the costs, not an invoice, the customer name and the payment instruction are gone, and the attestnummer line stays as a plain keep-this note.
- gezin/file/hypotheekofferte-ijzerberg-2026-10-21.html: fixed: the 241.600 euro is now shown apart, as the balance of the current loan on 7 October 2026, and the money-038 anchor follows that wording.
- gezin/file/begroting-2027-jaarkosten.txt: fixed: the usual June billing and the one-payment line are gone; the 2026 bill and the 2027 estimate stay.

## Round 2

- personal/file/peilnet-2-2-changelog.txt: fixed: the issue 402 passage no longer says who failed to resend; it says the readings did not reach the platform and now come in once the connection is back, which fits both work-312 and ADR-004; work-312 itself is F-work-b's fact and stays as it is.
- gezin/file/onderhoudsrapport-cv-ketel-2026.txt: fixed: the report now says the maintenance certificate with this number comes separately, and that it is the certificate you keep.
- gezin/file/hypotheekofferte-ijzerberg-2026-10-21.html: fixed: the offer now states the amount lent, "bedrag van het krediet: 241.600 euro", grounded in the new fact money-700 in facts/X-a.toml; it matches the rate, term, monthly payment and total interest exactly.

## Round 3

Sitting summary: `reviews/S9-r3-sol.md`. Fixed across units, as set out in ruling 7.

- personal/file/peilnet-2-2-changelog.txt: fixed. Issue 402 now reads "gateways did not resend buffered readings after an outage", as in ADR-004 (work-045, work-047). work-312 and its anchor say the same. A closing "so no readings are missed" keeps the lower-case "missed" in the world, which the name check needs.

## Round 4

Recheck: `reviews/G3-close-sol.md`, point 1.

- personal/file/peilnet-2-2-changelog.txt: fixed. Issue 402 no longer promises that no readings are missed. It now says the gateway resends the readings still in its buffer once the connection is back, so those are no longer missed. This fits ADR-004 (work-045, work-047): the buffer holds up to 72 hours and drops the oldest when full. The anchor of work-312 is unchanged.
