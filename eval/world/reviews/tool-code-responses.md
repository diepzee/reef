# Responses to the review of tool-code

Round 1, review `tool-code-r1-sol.md` by GPT-6.2 Sol.

1. **[blocking] The brief of `code-01` does not name the code.** Fixed.
   A `code` brief now names the code Elke has in front of her, exactly as
   it stands in the expected item. The code is not the answer, so the
   brief still hides the answer. The `code-01` brief now reads "Elke has
   the roofer's quote 2026-117 in front of her …", and its draft copies
   it.
   - `validate` reports a `code` slot whose brief holds no word
     `reef.codes` finds.
   - B2 reports a `code` question that types none of its brief's codes.
   - Plan section 3 (Brief), the box of changes, and B2 in
     `ACCEPTANCE.md` say so.
   - Tests: `test_a_code_slot_brief_names_the_code`,
     `test_b2_code_needs_a_code_of_the_slot_brief`.
2. **[minor] No passing case with an expected engram.** Fixed.
   `test_b2_code_holds_on_an_expected_engram` asks for Bram's phone number
   by his e-mail address and expects his card.
3. **[minor] Complete B3 is not tested for `code`.** Fixed.
   `test_complete_b3_counts_the_code_family` checks that complete B3, with
   the real numbers, reports `code: 1 entries, need 15` on the examples.
