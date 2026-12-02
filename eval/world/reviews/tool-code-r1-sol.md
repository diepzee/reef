VERDICT: revise
FINDINGS: 3
BLOCKING: 1
SENT BACK: tool-code

1. [blocking] **Ruling 21, plan §§3 and 5.** The `code-01` draft types `2026-117`, but its slot brief omits the number. The plan tells the writer to read only the brief before saving the draft. Specify how the slot supplies the exact lookup code while keeping the answer hidden, and show it in `code-01`. [Slot](/Users/wouter/Repositories/haai/internal/rif/.worktrees/code-family/eval/world/examples/slots/Q0-9.toml:7) · [Draft](/Users/wouter/Repositories/haai/internal/rif/.worktrees/code-family/eval/world/examples/drafts/code.toml:8)
2. [minor] **B2, plan §6.** The passing `code-01` tests only exercise an expected HTML file. Add a passing case for an expected engram. The Bram card already has an email address to type and a phone number to ask about. [Tests](/Users/wouter/Repositories/haai/internal/rif/.worktrees/code-family/tests/test_eval_world.py:2586)
3. [minor] **B3, plan §6.** The tests assert the `code` minimum in configuration and stats. The complete B3 fixture omits it. Assert that complete validation reports `code: 1 entries, need 15` for the example containing `code-01`. [Tests](/Users/wouter/Repositories/haai/internal/rif/.worktrees/code-family/tests/test_eval_world.py:2558)