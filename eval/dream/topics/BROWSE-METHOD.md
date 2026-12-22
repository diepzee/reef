# RUG-163: browsing baseline without topics

This method is frozen before the first baseline conversation. The private
manifest binds its exact bytes, the approved questions, the runner and product
source. Do not edit frozen inputs during the run, tune retrieval, replay a failed
session, extend a limit or grade an answer. Stop and ask the coordinator if a
limit or unresolved failure prevents completion.

## Questions and source of truth

The independent vetter returned 24 keep, 12 fix and no drop decisions. Apply
`fixed_question`, `expected_add`, `expected_remove` and `expected_corrections`
mechanically, preserving their exact wording. Recompute support counts, retain
the draft and vetting, and write `questions-approved.json`. Vetting overrides
conflicting draft notes. Stored memory, not omitted facts in the life script,
is the truth for this baseline. Any disagreement is reported, not silently
overruled.

There are 36 questions, all Dutch: 10 about a whole subject, 12 lists across
one-off matters, six across subjects, four counting or overview questions, and
four whose answer is absent. The simulated reference date is 1 July 2025.
Only the existing 300-session checkpoint supports the answer key. Neither the
600 later script messages nor the key is shown to the answering assistant.

Browse-11 and browse-30 share the same 15 engrams. Browse-19 is a subset of
browse-22. Their scores are not independent; report these overlaps alongside
any later quality results. The two repeats of each question are also repeated
measurements, not additional independent questions. Some subject facts have
alternative supporting engrams; a complete answer need not read redundant notes.

## Product and isolation

Use the product and protocol on `origin/main`, pinned at freeze to commit
`9f1fa18`. Keep product source and the existing conversation runner unchanged.
Use default settings plus `REEF_SEARCH_PARTS=true`, local Ollama at
`http://127.0.0.1:11434` with `embeddinggemma:300m`, and the local reranker at
`http://127.0.0.1:18787` with `BAAI/bge-reranker-v2-m3`. Clear inherited product
tuning and external service credentials. Dream and file text processing stay
off. No Gemini, production service, personal export or original fixture database
is accessed.

The default reranker threshold is 1,000 engrams. This memory has 90 including
the persona, so the configured local reranker is normally skipped. Preserve
that default; do not force reranking or reuse the earlier scale-run tuning of
passage count, passage length or timeout. Embedding failures stop the run rather
than silently turning it into keyword-only search.

Pin `DATABASE_URL` before importing Reef to the application-role connection
`reef_topics_base_163` on localhost:5433. Reject alternate database URLs and
migration overrides. No migration, account creation or vector repair runs here.
Verify the copy against the saved checkpoint and require complete vectors.

Choose **refusal of write tools**, not resetting the copy. Keep the product tool
list, descriptions, instructions and read results. The harness refuses any
method outside load_index, recall, open, brief, catch_up, search and fetch before
invoking it. It returns an explicit read-only error. Also suppress usage recording
and index backfill scheduling, so reads do not persist incidental changes.
All PostgreSQL connections use `default_transaction_read_only=on` as a backstop.
Search activation is off by default; copied account priming and spreading must
be off. This suppression does not change those disabled ranking features.
Hash every visible public-table row before the run and after each session,
including memory, versions and vectors, and require equality. No background
worker starts.

## Sessions and limits

Use `gpt-6-astra` through the existing conversation runner's command builder and
public event parser. Each approved question is sent verbatim twice, each time
in a fresh ephemeral conversation with product MCP tools only. Shell, web and
agent delegation are disabled by the runner. Work in an empty directory; do not
pass expected items, labels, supporting IDs or previous answers to the model.
No additional answer-format instruction is added. Preserve the product persona.

Shuffle the 72 question/repeat pairs once with Python `random.Random(16320261216)`
and save their order at freeze. Run sequentially. Start a continuous 90-minute
wall-clock deadline immediately before the first conversation, including startup,
between-session checks and model time. Stop at 72 sessions or 5,400 seconds,
whichever comes first. The server checks the deadline before each tool call;
the parent kills the conversation process group at the deadline. Save partial
public output and mark interruptions. Never automatically resume or retry an
ambiguous or failed turn. Refused ordinary tool calls are observations, not a
reason to replay a conversation.

## Measurements and blind judging

For every session save the full public answer, calls by tool name, total calls,
tool outputs and seconds from process launch to exit. Also save per-method tool
durations. Do not persist private reasoning events or the inherited environment.

Characters received are the sum of delivered MCP text blocks, counted once by
the existing parser; structured JSON is used only when no text block exists.
Exclude the first `operating_protocol` JSON field and its separator from that
total. This field includes the persona, as delivered by the product. Count
later repeated protocols, errors and empty responses normally. Retain the raw
total and excluded amount. MCP transport envelopes, tool schemas, model input,
assistant output and thinking are not part of this character measure.

Report session counts and medians of total calls, characters excluding the first
protocol and elapsed seconds for each question kind. Report median calls per
tool with zero for sessions not using it. Costs include failed attempts; report
failed or interrupted sessions separately. Do not infer correctness from cost.

After the run, shuffle saved responses with seed 16320261217. Give the external
judge `judging.json`: anonymous case ID, question, expected items, applicable
vetter notes and the full answer. No model, arm, repeat, question ID, session ID,
tool trace, timing or cost labels are included. Keep `judging-key.json` separately
to map cases back to sessions. The coordinator arranges a judge from another
model family. The runner and its author do not judge answers.

All question text, keys, answers, calls, manifests and logs stay under
`~/.reef-eval-private/topics-fiction/2026-12-15/browse/`. Git contains only the
runner, this method, pure checks and an aggregate research note. Tests run only
with `just test-py --noconftest`, avoiding the shared test database.
