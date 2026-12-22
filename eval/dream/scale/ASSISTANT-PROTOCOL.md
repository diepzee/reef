# Second pilot: actual assistant, two person profiles

Declared before assistant calls, 14 December 2026. Stop after 40 sessions
per profile. Keep the first pilot and its results. No dream and no blind set.

Use the existing conversation runner's Codex command builder and event parser,
model `gpt-6-astra`, with the real Reef MCP tools, descriptions and protocol.
Each dated session is a fresh conversation against the same persistent memory
for that profile. No system instruction about filing, tags, lengths, links,
engram counts or the production calibration. The person asks ordinary memory
questions during ten sessions; whether the assistant recalls or opens is its
choice. The human-side script cannot see answers or retrieval scores.

The 114 original life episodes are grouped chronologically into 40 sessions.
Both profiles receive the same primary assertions on the same session dates.
They know Nora, Mats, Liv and Bo as one invented household. Neither receives
ledger ids, expected refs, evaluation questions, search measurements or future
events. The 12 development questions stay unchanged except `space=null`:
filing location is the assistant's decision, so measurement searches all
spaces readable by the owner.

- **Many notes:** short conversational updates containing the primary facts.
- **Living documents:** those updates with their narrative context; every
  fifth session the person pastes the cumulative dated household/work
  notebook they keep outside Reef. Every second session they also upload
  two fictional Markdown files: the current material and their dated archive.
  This adds detail and repeated exposure, deliberately; this is a comparison
  of person profiles, not an isolated treatment of filing instructions.

Files arrive through the product attachment write/read paths, as person
uploads, before the assistant sees their refs. The assistant chooses whether
to open them and what to record. A local disk object-store adapter replaces
remote storage; text extraction, pages, search and embeddings remain product
code. File downloads are local artifacts, not production signed URLs.
All ordinary tools remain available. No scripted engram writes are supplied.

The eval-only MCP wrapper binds the fictional principal and session clock;
records actual tools, arguments, results and snapshots; waits for local
file reading and embeddings after changes; and timestamps reads as well as
writes. Activation uses the fictional date with unchanged weights/decay.
Do not silently accept failed query embeddings. A failed/incomplete Codex
session stops that profile, preserving its writes; never resend an ambiguous
write automatically. Completed sessions resume from saved snapshots. A
pending session requires inspection, not an implicit retry. No automatic
person replies to clarification requests: report any facts left unwritten.

Bind the ledger after writing, before recall measurement. Exact spans are
candidate bindings, not semantic proof. The builder reviews the source
context and records a literal quote and ref/version for every accepted
paraphrase; a number match alone is insufficient. Search labels come only
from this source review, never from recall results. Keep current and historical
recording separate. List unrecorded facts and uncertain bindings separately;
do not charge either as retrieval misses. Questions lacking a recorded
required fact are marked unanswerable from the stored memory and excluded
from the all-facts retrieval denominator. Show coverage of their recorded
facts separately. Files may supply evidence: report file and engram sources
separately, rather than relabelling a file as an engram.

Reuse the fixed first-5/first-20, changed-value and word-trigram near-copy
diagnostics. Measure index visibility and recursive folder expansion. No
answerer or judge. Show length median/p90/max and >6k/>24k counts, revision
median/p75/max, top-level paths and folder sizes, wiki-link prevalence/count,
tags, logs, inboxes, files, creation weeks, engrams per session and reads.
The real-memory figures are rounded calibration, never acceptance targets.

Reranker probe: freeze eight bilingual query/candidate lists before scoring.
Compare the pinned production Q8_0 image against the existing full-precision
CrossEncoder service, using identical 500-character queries and 1,000-character
passages. Report top-five set/order agreement, score differences and latency;
five-second failures count as fallbacks. Also record completed scores with a
longer diagnostic timeout if necessary, without calling that production
latency. Do not tune the fixture or model. A failed build/runtime is a reported
blocker. The small memory pilot does not activate the 1,000-engram reranker.

Estimate future sessions from each observed creation rate, and hours from
measured seconds per session; include uncertainty and any changing rate.
Living documents are compared at the same session counts, not forced toward
300/1,000 engrams. Stop at a proposed 300-engram many-notes checkpoint for
human review, with hard session/spend limits to be agreed before generation.
No large run is authorised here.
