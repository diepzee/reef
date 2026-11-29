# Responses to plan reviews

## Round 1

Review: `reviews/plan-round-1-sol.md` (OpenAI GPT-6.2 Sol). Responses by Claude Opus 5.5.

1. Fixed: gates G0–G5 with `validate --stage`, each checking finished inputs only; (J) lines come from current review records; the real-world test is never skipped.
2. Fixed in the plan: `linked` has a `bridge` fact (role engram) and an asked fact (card), `two_engrams` has one fact and one check phrase per engram; ACCEPTANCE B1 is left as it is and listed as an open point.
3. Fixed: checked in `evalkit.private_engrams` and `measure_recall.ref_of`; T1 now owns one loader, extends `seed.py --private` for exports with files and `replaces`, and tests an export round trip.
4. Fixed: the B6 record is written before asserting, holds raw counts plus world and `src/reef` digests, `validate` applies the bounds and reports `stale`, and G5 needs a fresh run; exact bounds are stated.
5. Fixed: checked in `search.py`; `object_key` is now the filename so refs match `ref_of`, any expected engram or file counts as found, and turns are searched alone with Reef's replacement ordering; the "engram" wording in B6 is an open point.
6. Fixed: 15 person cards (one per pair target), 18 named candidates with source, card and asked fact, Mila's teacher tied to third year, the roof pair moved off the quote, and a removal test for every pair.
7. Fixed: new unit Q0 assigns every slot before writing, with targets of 140 distinct and 140 clustered expectations and at most three planned turns per engram; clusters count only with three or more members.
8. Fixed: the "short and lists are linkless" rule is gone; two named linkless engrams per domain, each domain averages at least 1.8 links, the relation block does not count, and the 150–300 middle band is binding.
9. Fixed: writers record `why` and draft before reading the answer; reviewers search the whole corpus for competing answers and premises and reject contrived wording and B6-driven edits.
10. Fixed: tokens, distinctive words, stop words and the match rule are defined; the follow-up title check includes stop words; change-of-subject turns share no item or domain; cross-language passages are reviewed.
11. Fixed: clusters must share the words of a fact whose value differs, and every clustered question names a `near` neighbour that the reviewer confirms.
12. Fixed: history now starts June 2025 (17 months), the span is checked in calendar months, and replaced and updated values must differ, with ordered dates, placed anchors and unique pairs that match the manifest.
13. Fixed: A4 uses an inventory of roster names, aliases, addresses and words, a lower-case rule for sentence starts, wide phone and e-mail detection, and review of unmarked names; `pl-home` and Lyceum Ter Beke are in the roster.
14. Fixed: schemas for timeline, fact, roster, manifest, question and review record, with required fields, explicit card refs, the anchor text and the rejection rules; T1 writes the same into the README (C4).
15. Fixed: batches capped at 120 facts, 22 engrams or 30 turns, each unit writes only its own files and id range, an integrator merges, judgements bind to a revision hash, B5 is per turn, and drops that break a minimum trigger new items.

## Round 2

Review: `reviews/plan-round-2-sol.md` (OpenAI GPT-6.2 Sol). Responses by Claude Opus 5.5.

1. Fixed: every question now maps each expected item to the facts it states (`[[question.expect]]`), the bridge fact included, and `check` is always one string; the conflict in B1's own wording cannot be fixed in the plan and stays an open point for the owner.
2. Fixed: dates (ISO and day-month-year) are taken out before the phone scan, dashes no longer join digits, code and amount values are exempt, tests cover the update line; lower-case names are caught through `unlisted_names` in review records, which A4 reads.
3. Fixed: B6 now counts only expected engrams, as written, with file hits printed apart; turns are searched alone; the record digests `src/reef` (migrations included), `scripts/eval/` and the test, lists the turn ids, and is failed when missing or malformed and `stale` when anything differs.
4. Fixed: the insurer, bank and rental cards get ref slots in house, money and travel, so 18 pairs are real; candidate 5 now comes from a May 2026 note; the bridge anchor is the role word plus its link; L0 drafts every pair before outlines freeze; the removal test searches the rest of the corpus, titles, reverse links and aliases.
5. Fixed: a pilot (plain-a and paraphrase-a) is measured before the other question units, and one repair round may change clusters or replace slots for reasons a reviewer accepts, never question wording; B6 runs again on the final corpus.
6. Fixed: one outline file per F unit with disjoint id ranges for batches a and b, card refs owned by R1 and frozen at G1, and a `[[file]]` allocation with format, `attached_to` and facts in every outline.
7. Fixed: schemas for slots, questions, conversation turns and both exports, with `examples/` from T1-schema that validator, exporter and tests are built from; `near` is a list, `check` a string, `answer` only on file questions; B2 predicates are spelled out per family.
8. Fixed: world exports carry `"format": "reef-eval-world"` and `seed.py` uses the new loader only for that marker; a test shows an ordinary schema-2 export with file metadata loads as before.
9. Fixed: anchors match in title or body, never across; every fact must appear in a manifest entry; A6 names its date set and cutoff; A10 compares values normalised by `type` and requires the same `attribute` and `about`; tests cover each false pass.
10. Fixed: the writer now reads the situation, writes `why` and the unaided question before picking a fact from the slot's pool, and moves or drops a question that fits no family; slots carry 10% spare; the comparison text and a stop list frozen at G0 are fixed. The facts-first design itself stays, as the README requires.
11. Fixed: the per-domain link average and the shared template and title rule are gone, links come from notes that naturally link, and every cluster names a concrete competing fact; the person-card cluster stays, because contact cards are a real series and each card holds a competing phone line.
12. Fixed: Q0 is split into Q0-a and Q0-b, written in batches of at most 60 slots against one ledger; T1 is split into T1-schema, T1-check and T1-load, each reviewed by Sol.
13. Fixed: Sol reviews each `rounds.md` entry; verdicts are per criterion; A3 and A5 allow no `fix`; `validate` checks writer and reviewer identity and full coverage; a question's revision includes its facts and the text of every engram in its expected items' domains.
