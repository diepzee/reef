# T1: responses to review

Unit T1 (`scripts/eval/world.py`, `scripts/eval/world_load.py`,
`scripts/eval/world_schema.py`, `tests/test_eval_world.py`,
`eval/world/examples/`, the change to `scripts/eval/seed.py`). Writer: Claude
Opus 5.5 (`claude-opus-5.5`). Reviewer: OpenAI GPT-6.2 Sol (`gpt-6.2-sol`).

## Round 1

Review: `T1-r1-sol.md`.

1. rejected: the finding names no fault in T1; the reviewer could not read the files, so there is nothing to fix, and T1 needs a new review round with read access.

## Round 2

Review: `T1-r2-sol.md`.

1. fixed: each check now runs guarded and the checks tolerate wrong field types, so `about = [[]]`, `facts = 1` and a TOML datetime fail their lines and exit 1, and a file's parse error counts only from the stage that brings that file in.
2. fixed: A1 counts only `.md`, `.txt` and `.html` files and the planned A1 needs a personal engram, and A2 now checks each fact's id, statement, domain and date or period and each manifest entry's facts and anchors itself.
3. fixed: A4 reads bracketed groups as part of a phone run, masks a date after a space, splits `@` strings at commas and semicolons, and exempts only the fact's own value inside its anchor.
4. fixed: a current record of an engram or file needs a `names` list, must hold each machine-found form under one of its roster ids, may only cite a roster id the text is a name of, and names match on each word's first letter so `Bram COPPENS` is Bram.
5. fixed: a `log` needs two lines that start with a date, a language label must not contradict the note's Dutch-only and English-only common words, both fail A7, and words leave out HTML entities and tags; the other kind labels stay a judgement for Sol, as no machine can tell a how-to from a reference note.
6. fixed: A8 names links that resolve to no path, leaves self-links out of the count as Reef does, schema refuses a space name in a shared engram's links, and the round-trip test compares the complete loaded edge set, including a forward cross-space link.
7. fixed: the differing facts' anchors must share a word that is not a number, and a cluster under three engrams is reported but no longer fails A9; whether partners are the same kind of thing stays with Sol's E review ("clusters confuse"), since shared wording is the most the plan lets a machine check.
8. fixed: a superseding fact must have the same type as the old one, an update line inside a code fence does not count, and equal decimals now have their own A10 test.
9. fixed: a replacing engram must be dated after the one it replaces, the loader orders replacements after their targets whatever the dates, and schema reports a relation target named twice or naming no path.
10. fixed: B1 now fails a turn that asks about no fact, an expected item given no fact, and a missing id, family, language, text or check.
11. fixed: `cross_language` expects engrams only, every fact of an `updated` item must be a checked new value, every `replaced` item must replace another, a new `file` rule needs an expected file holding the check phrase, and B3 counts a `file` entry only when it expects a file.
12. fixed: isolation matches names in any case, blanks link paths and addresses, scans file names and descriptions, refuses a role engram that names the target, checks that the bridge anchor is a role term followed by the link to the card, and a linked draft must come from its own pair.
13. fixed: B6 refuses doubled turn ids, more than five hits, a hit whose kind does not match its ref and a recorded family that differs, and the record now takes its input digests before the world is read and refuses to be written when they moved during the search.
14. fixed: the loader checks the export (form, digest, replacement order) before any row, saves engrams as new only, compares title, tags and body, or a file's parent, name, description and pages, with what is there and stops on a difference, refuses a file whose engram is missing, and treats a parallel insert as "there already"; `seed.py` checks before it makes the person, and the markerless path is unchanged.
15. fixed: every failing line now carries numbers (A4, A6, A7, A8, B5, B6), the README and the module docstring say `stale` does not hold, and `stats --usage` prints B3's actual needs beside the plan's ledger.
16. fixed: the examples' roster now lists their capitalised words so they pass A4 unaided, A7 and B6 bounds each have a passing and a failing case, B4 tests all six words in mixed case, the database test asserts the exact search calls and the exact B6 line (5/5 fails the upper bound), the round trip covers all three formats and the whole graph, and the README gives `EVAL_WORLD_GATE=G5` with the G5 command.
17. fixed: the README now lists, under "Rules the tools add to the acceptance criteria", each rule the plan makes exact, and states the decimal rule, with a test that `1.25` passes while `1.250` stays refused.
