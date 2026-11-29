# F-people: responses to reviews

Writer: claude-opus-5.5. Reviewer: gpt-6.2-sol. Finding numbers are those of `S8-r1-sol.md`.

## Round 1

- 16 fixed: Tom's card no longer links to the car note and no longer holds the garage, drop-off or replacement-car facts; people-040 to 042 are now his call times, home town and who gave Elke his number (Marc, linked), so nothing on the card points to cars.
- 17 fixed: people-049 now holds only the 50 percent Saturday surcharge, and the new people-061 holds the emergencies-only Saturday availability.
- 24 rejected: the checking tool requires every fact whose attribute contains "phone" to match `000 00 00 NN` (world_schema.py), so a four-digit extension cannot use `phone-extension`; people-238 keeps `extension`, and the comment in `links/pairs.toml` should say so.
- 25 fixed: Ann's card now links to Jens's card through the new fact people-062 (Jens gave Elke her name), which names no role, so only Sarah's and Leen's cards stay linkless.
- 26 fixed: Jens's card gains two practical contact facts, people-063 (he prefers a text message to a voicemail) and people-064 (away 1 to 15 August 2026), while the coaching link stays in the role engram.
