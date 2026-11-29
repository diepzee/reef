VERDICT: revise
FINDINGS: 2
BLOCKING: 2
SENT BACK: tool-rulings

1. [blocking] **tool-rulings** · `eval/world/reviews/updated-r2.toml`, `updated-08` · **Ruling 12, plan §3.** `dropped_question` accepts this review record even though the specific draft was removed from `eval/world/drafts/updated.toml`. The test still expects `plain-a-07` to pass with only an unrelated draft in the same unit. Require evidence linking each exempted ID to its retained draft. Test a confirmed drop and an unknown numeric ID in the same unit.

2. [blocking] **tool-rulings** · `eval/world/questions/paraphrase-a.toml`, `paraphrase-a-17` · **Ruling 9, section B family definitions.** The draft shares “voor” and “de” with “Checklist voor de dakwerken”, so it belongs in `plain`. `_named` filters out both words, and the new test expects the draft to pass as `paraphrase`. Include stop words in the title and filename comparison, keep excluding numbers, and update the test to expect `plain`.