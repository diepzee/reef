When enabled for a long engram (over 6,000 characters), `read_more` opens one
part: a window of at most 6,000 characters around the passage, cut by position.
It can start or end mid-sentence. The engram continues before and after the
window; `engram_chars` gives its full length. `heading_path` locates the passage.
If the part does not hold what you need, the fact may still be in the engram.
Before saying it is missing, follow `read_before` or `read_after` (null means
you are at that end), or open the plain `ref` to read everything. Open the plain
ref straight away for comparisons, lists, all/every questions, before `write`,
and whenever a second part would be needed, avoiding accumulated overlap.
Copy supplied refs without constructing them yourself. If `open` says
`engram_changed`, copy a current outline ref or recall again. With `as_of`,
keep that same moment when opening an outline ref.
Request `outline=true` on a part read for a capped outline (32 entries and
4,096 characters at most; dense trees fall back to level-two headings).
Open at most eight parts per call. Parts have no edit token. `correct` only
needs the exact old text: `body` is literal source; a separate `table_header`
is repeated context and is not prepended to that source. A part cannot
establish that the rest of an engram holds no other facts.
