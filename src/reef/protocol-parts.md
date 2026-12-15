`passage_is_partial` means text is omitted; `engram_chars` is the full length.
For a partial long engram, `ref` opens the matching part and `whole_ref` opens
the whole engram. Copy `ref` when the passage is not enough. Other partial
results retain a `read_more` whole-open call.
A part is a window of at most 6,000 characters, possibly cut mid-sentence;
`heading_path` locates it. Before declaring a fact missing, follow
`read_before` or `read_after` (null means that end), or read the whole engram.
Use the whole ref for comparisons, complete lists, before `write`, or when
a second part would be needed. One part cannot establish absence elsewhere.
Copy supplied refs. On `engram_changed`, use a current outline ref or recall
again; retain the same `as_of` for historical reads. `outline=true` requests
a capped outline. Open at most eight parts per call. Parts have no edit token.
`correct` needs exact old text: `body` is literal; `table_header` is separate
repeated context.
