# Question-free private corpus measurement

Frozen before reading the newly authorized owner's export or its numbers.
Only aggregate numeric results may leave the private output directory.
There are no questions, answer labels, models, embeddings or database loads.

Measure every current engram whose body exceeds 6,000 Unicode characters.
Ignore revisions; this measures delivery size, not retrieval or editing.
Replay the actual `_open_one` shaping code with an in-memory authorized
reader providing the exported title, tags, body, numeric version and timestamp.
Use a fictional space alias. Preserve the source path only inside private
artifacts so ref lengths remain realistic. Set links and linked_from to empty
lists because the export contains no link-edge table. Thus whole metadata is
a lower bound for linked engrams; this is a payload-shaping replay, not an
end-to-end database/access-control benchmark.

For each eligible body:

1. Read the plain ref once.
2. Independently read three 5,000-character cores starting at zero, at
   `max(0, floor(length / 2) - 2500)`, and at `length - 5000`. These fixed
   first/middle/last positions do not inspect content or questions. Each
   part uses the unchanged 500-character context allowances.
3. Walk from core `0-5000` through every `read_after` to the end. Count every
   delivered character, including repeated context and any table header.

Do not request outlines or follow suggested matching parts. Record body
characters, metadata JSON characters excluding the body field, complete JSON
characters, and opens. Report count, mean, median and maximum by whole,
first/middle/last part, and complete walk; report aggregate total as well.
Keep exact payloads, per-source rows, source digest and code digests private.
No source titles, paths, tags, text, questions or identifiers enter git,
PR text, public reports or coordinator messages.

This method is frozen by the commit adding this file. Product correctness
fixes may precede the run, but cannot change positions, budgets or accounting.
