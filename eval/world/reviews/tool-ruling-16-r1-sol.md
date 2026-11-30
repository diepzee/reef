VERDICT: accept
FINDINGS: 3
BLOCKING: 0
SENT BACK: none

1. [minor] **tool-ruling-16** · `scripts/eval/world.py`, `Checks.schema`, and `eval/world/reviews/X-b-r4.toml`, `pl-brussels-airport` · **Ruling 16, plan §6.** The roster, facts and world stages accept the historical roster reference without reporting it. Print the history count at every stage that applies the exception, and assert the count in the staged test.

2. [minor] **tool-ruling-16** · `scripts/eval/world_schema.py`, `_Checker.review_item` and `history_items` · **Ruling 16, plan §3.** The checker uses dropped IDs only for `item.id` and renamed IDs only for `names[].roster`. The ruling covers a review entry that names either kind of listed ID. Apply the history lookup consistently in both fields and test acceptance and counting for each.

3. [minor] **tool-ruling-16** · `eval/world/examples/reviews/history.toml`, `l-09` and `pl-heverlee` · **Ruling 16, plan §3.** Ruling 6 names `l-08` and `l-17`, and round 2 of `X-a-responses.md` records no Heverlee rename. Mark the example citations as placeholders or use examples backed by the cited decisions.