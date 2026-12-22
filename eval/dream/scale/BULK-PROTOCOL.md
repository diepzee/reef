# Real memory with fictional surroundings — frozen method

RUG-156, 14 December 2026. The owner approved this generation run. Earlier
pilot limits remain history; this run stops at 1,000 live fictional engrams,
3,500 assistant sessions or 30 hours of generation, whichever comes first.
No dream and no owner-approved questions run here.

## Separation and ordinary life

The writer sees one invented person, Nora, with an ordinary household and a
freelance role helping small organisations organise practical projects. A new
bounded life script supplies work briefs, household matters, visits, purchases,
travel, hobbies and administration. Each entity is invented independently of
the private export. New projects and places arrive over time; dated follow-ups
resolve or change some earlier facts. The previous pilot is not repeated and
no growing notebook is pasted. Templates express short life events, not target
engram paths or desired errors. The script and seed freeze before generation.
Every message starts with its full simulated date, including follow-ups.
The person asks the assistant to remember practical information; there are no
instructions about length, filing, headings, tags or links.

Two conversations may run concurrently, on the same simulated day, for the
same person and persistent fictional account. Product tool calls are serialized
with a process lock; ordinary optimistic version checks remain in force.
There is no merge of separately invented people or independently filed corpora.
Completed batches save a full checkpoint and each conversation's public calls;
an ambiguous or failed batch stops rather than replaying writes automatically.
The generation server refuses every database except its dedicated fiction
database. Codex has only the product MCP tools, no shell, browser or file tools.
It never connects to either database containing real text.

Stop launching sessions at 1,000 live authored engrams; a tool-level count guard
refuses any create that would exceed the ceiling. The automatic persona is not
bulk. At 1,000 completed sessions and then each 100, project the remaining count
using the last 200 sessions' net creation rate. Stop if that rate cannot reach
1,000 within the remaining session or measured-time budget; do not change the
script or tell the assistant to split more. This is a conservative futility
rule, not a way to tune the count.

## Three isolated databases

Use the application role, never a superuser, on localhost:5433:
`reef_scale_bulk_156` for fiction, `reef_scale_base_156` for real-only baseline,
and `reef_scale_mix_156` for the combined memory. Each has a made-up account.
Only current real bodies are imported. Original paths and the separately
provided personal/shared aliases remain unchanged in both measured accounts.
Provenance maps from original ids to new refs remain private. Body, title, tags,
links, sections and vectors go through product writes and embedding code; the
reserved persona uses the product instruction path. No production identities
or credentials are imported. Original creation/update times are retained for
the search clock; the import receipt records that versions restart locally.

Fictional personal-space paths are imported below one fixed fictional namespace
to avoid collisions with real refs; local wiki links are remapped structurally,
including links from any fictional shared space. The same mapping is used at
both checkpoints. The fiction writer never sees the destination namespace.
Real bodies and their links are unchanged. Any unsupported link or protected
path stops loading instead of silently dropping content.

All material that can contain real text, refs, queries, errors or tool payloads
is written only below `~/.reef-eval-private/own-engrams/`. Repository artifacts
contain code, wholly fictional material and aggregate numbers only. Disable
external telemetry and search logging for the private measurement processes.

## Fixed known-item probes and timing

For each real engram, query once with its exact title and once with the middle
Markdown heading in document order (ATX levels 1–6, excluding fenced code;
zero-based index `floor(n/2)`). If there is no heading, report that missing
heading probe; do not substitute a query selected for its results. Duplicate
queries remain separate target probes. Search both readable spaces, as an
ordinary unscoped `recall` does. Save the actual product responses separately
for limits 5 and 20, including rank or absence of the target ref. Freeze these
private queries once before the baseline, and reuse them unchanged at 300 and
1,000 bulk engrams. They are known-item probes, not natural-answer questions.

Use the same fixed clock at all three checkpoints: the later of the newest
real update and final scripted fictional date. Do not copy generation usage
into either measured account: both start with no read history. Measurement
calls use no conversational session, preventing probes from training later
rankings. Save settings, input hashes, local service identity and code version.
Report first-call and subsequent latency separately, plus median/p95/max;
do not silently discard cold requests or retry a slow probe for a better time.

At 0, the first completed batch reaching 300, and the final completed batch
(1,000 or an earlier cap), report title/heading targets in first five and twenty,
paired gains/losses versus baseline, fictional results in the first five and
near-copy passage pairs. Near-copy means casefolded word-trigram Jaccard ≥0.85,
with at least ten trigrams per passage, unchanged from earlier pilots.
This detects repetition, not factual equivalence.

Measure `load_index`, recurse through the product's folder expansions, and
record listed/reachable counts, expansion count, character totals and latency.
The product embedding and ranking defaults remain in force. Run the pinned
production BGE v2-m3 Q8_0 image built with llama.cpp b12464, on loopback only,
with production passage and timeout settings. Observe reranker calls, successes,
fallbacks and breaker rests without changing decisions. Its threshold remains
1,000 searched engrams; report whether it actually activated. Permit a local
embedding cap of 100,000 pieces per day for the explicitly approved bulk run.
Refuse missing vectors or word-only query fallback.

## Reading, checkpoints and report

At 300, pause the next batch, export the fictional bodies and read twenty live
engrams spread evenly across creation order, including both endpoints. Report
whether they resemble useful assistant-kept notes, including repetition,
omission and awkward filing. Send the coordinator a checkpoint status and
continue without approval unless a service, privacy or integrity check failed.
The final shape table uses the earlier definitions for lengths, revisions,
links, paths, tags, files and creation rate; exclude the automatic persona and
report it separately. Generation and measured accounts remain available locally.
Do not open or write the owner's question set. Stop after the aggregate report.
