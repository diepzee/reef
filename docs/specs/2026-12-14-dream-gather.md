# Gather dream — revised design before the second trial

Status: RUG-152 rework, 14 December 2026. This replaces the first trial's
candidate method and atomic-batch behaviour. The first trial and its refusals
remain recorded. This design is fixed before implementation and the new trial.
Dreaming stays off; neither pull request is merged by the worker.

## Candidates: section neighbours, not title words

Work only in a consenting space with exactly one member, its owner. Count and
skip other spaces. Retain the current-author check as a second guard; missing
revisions are an explicit skip. Every engram with any historical gather
provenance is excluded from sources and from other dream jobs, including time.

Compare two approaches:

| Approach | Benefit | Limit and cost |
|---|---|---|
| Model proposes search phrases from the index, then product search finds sources | Compact discovery input and readable topic labels | Index descriptions can omit a paragraph-only subject; adds paid discovery calls and query embeddings, and proposal wording changes retrieval |
| Neighbours of existing section vectors | Finds paragraph-level similarity despite unrelated titles; deterministic, no new embeddings or discovery model call | Needs current compatible vectors; semantic similarity is not identity, and unrelated text can be close |

Choose section neighbours. Use only current section vectors from the configured
embedding model; the whole-engram vector is a fallback for an engram without
sections. Verify the stored content hash against the current text. Bound the
read to 2,000 sections in stable path/anchor order; use at most 128 evenly
spaced seeds from that order to bound distance work. For each seed, retain at
most nine nearest other engrams with cosine similarity at least 0.80. Together
with its own engram, a seed needs at least three distinct engrams. These are
fixed engineering limits for a small, cheap proposal stage, not measured bars
or claims that a score proves identity.

Merge member sets with Jaccard overlap at least 0.60, using deterministic order;
do not expand a group beyond ten sources. Compare with historical overview
source sets too, so another anchor cannot recreate substantially the same topic.
Prefer the stable existing topic identity for renewal. Exact duplicate sets
collapse. Consider at most eight model requests per space sweep, within the
existing spend/request caps. Unvisited or over-budget candidates remain eligible.
A group with more actions than the remaining cap is skipped, not a stop signal.
A gather-specific small-memory cap defaults to 21 actions: one text action plus ten source links
and up to ten retired links permits a ten-source renewal. The time job keeps its existing small-memory cap. Other defaults and
all off switches remain unchanged.

Send whole source bodies, at most 60,000 characters for one group. Skip larger
groups rather than silently truncating evidence. Missing/stale vectors, weak
similarity, subjects split across section boundaries, groups beyond ten sources,
and the seed/section/input caps can all hide a topic. Differences-first model checks
must reject similar names, separate identities and different editions. No rule
or prompt mentions a subject from an eval scenario.

## Independent topics and bounded output

Plan, validate and apply each topic independently, like the time job's isolated
rewrites. An invalid proposal or a source-version race drops only that topic,
with a reason code. A decision to gather fewer than three relevant sources is
a decline. Remember declines/drops by the examined source-version snapshot;
retry only after one of those sources changes. Do not mark cap-skipped groups
as tried, and never release successful or declined claims because another topic
failed. Persist completed topic claims with their closed outcomes as each topic
finishes. An explicit eval recovery can release only an interrupted claim with
no completed outcome, retaining all completed claims. A network, quota or timeout error fails the run, preserving previously
committed topics and their claims. Retain exception class and reason code in
the journal and Logfire, never exception text or source content. Do not create
an empty dream header when there is no work; counted shared-space skips are
work to report.

Model content contains only each source's path, title and body. A path is its
citation key. Versions, revision ids and database timestamps stay in internal
checks/provenance, never in the content request. Today is explicitly context,
not a source of facts or event dates. Dates in an overview must come from bodies.

Each statement is plain text, at most 500 characters. The rendered overview,
including wiki links, is at most 6,000 characters. Every statement needs a quote
of at least 20 non-whitespace characters, matched after whitespace normalisation.
This prevents one-character evidence but does not prove a meaningful inference.
Any web address in a statement must occur in its quoted evidence. Reject markup,
control characters and generated links; code appends same-space wiki links.
Store each statement, its quotes and the exact source ids/versions/revision ids
in provenance. Independent audits still judge entailment, chronology, identity,
completeness and unresolved contradictions: syntax alone cannot prevent a
misleading paraphrase, selective quote or unsupported inference.

## Provenance, ownership and migration

Use a separate small `gather_provenance` table, unique by engram id and generated
version, with space id, stable topic identity and JSON evidence. Its space index
supports one cheap existence probe. Space-level row security follows the other
space tables. Keep historical rows after engram deletion or undo; there is no
cascading foreign key to engrams/revisions. This is the topic tombstone: a missing
or human-edited overview suppresses future creation, including overlapping source
sets. There is no self-service reset in this version; a person can ask a
maintainer to review and clear a suppression. Normal undo can restore text but
does not silently restore permission for dreaming to take it over.

A human edit creates a version with no matching generated record: its text is
human-owned and loses the claim. Renewal only rewrites an untouched generated
version, in place, through gather-specific source checks. Fewer than three
remaining sources leave it stale and counted. Undo restores the previous
provenance/version association when appropriate and refuses to overwrite a
person's later edit.

The migration creates only the new table, indexes, policies and grants. It does
not alter or exclusively lock engrams/revisions. The foreign-key definition briefly locks `spaces`; the five-second lock timeout
bounds waiting. The new table and its indexes take their normal DDL locks. Reversal drops the new table;
old code works on the new schema because no existing columns change. The old,
unmerged column migration is replaced; local dedicated/test databases that ran
it must roll it back with that old migration before applying the revised one.
No production database has this migration.

## Read cost and ranking

Within a top-level read, share one indexed existence result. With spreading
on, probe all readable spaces; with spreading off, probe only searched spaces.
The owner approved this exception: readable cross-space edges compete within
the neighbourhood's 2,000-edge cap, so an overview elsewhere must be excluded
even when the searched space has none. Exact ordinary-result preservation takes
priority. This costs one indexed probe in either case; a positive result permits
the filtered neighbourhood query even for an overview-free searched space.
With no overview anywhere the probe covers, issue main's original statements plus at most that
one probe; in particular link neighbourhood SQL is byte-for-byte unchanged.
No extra embedding, rerank or outside-model call is introduced.

With provenance, read source ids, space ids, paths and versions only for live
freshness; never source bodies. Missing, moved or inaccessible sources make a
machine-owned overview stale immediately. Do not cache freshness across reads.

Recall needs two **candidate rankings**, not two complete searches. A single
search pipeline gathers the ordinary candidates with overviews excluded before
all limits, and the candidates for ordinary ranking with overviews. Share the
single query embedding, candidate/document reads where possible, and one batched
cross-encoder request over the union of needed documents. Run deterministic
fusion, lifts and replacements independently on the two rankings; generated
links and session hits never affect the ordinary branch. Use the ordinary
branch's five results unchanged, then append at most one current overview from
the normal branch's first five, capped at 1,500 characters. File handling and
space filters apply to both. The cross-encoder contract scores query/document
pairs independently; a listwise reranker would not support this equivalence.

A single truncated mixed ranking cannot guarantee main's ordinary five: its
candidate cut and reranker/lift population can already have displaced a source.
The paired candidate collection above is the least extra work that preserves
that guarantee. It may add bounded database candidate/lift statements when
provenance exists, but never repeats the complete search, query embedding or
rerank HTTP request. Pin statement traces and call counts for keyword, semantic,
reranked, lifted and no-overview cases before the new trial; report the actual
counts. Plain search sorts a stale overview after its already-matching sources,
or last when none match. It never inserts a source that did not match.

The local eight-source-plus-overview fixture measures the following complete
recall costs (identity statements included). Larger memories and file results can
add their existing reads; these are observations, not universal query budgets.

| Route | Lifts off / on: statements | Query embeddings | Rerank calls |
|---|---:|---:|---:|
| Words | 18 / 22 | 0 | 0 |
| Hybrid | 22 / 25 | 1 | 0 |
| Reranked hybrid | 24 / 27 | 1 | 1 |

No-overview tests pin the complete statement list to the unchanged pipeline plus
one existence probe, with both lifts on and off. Open, brief, catch_up, fetch,
index and export have corresponding statement comparisons. The cross-space cap
fixture adds more than 2,000 generated edges elsewhere and keeps the ordinary
searched-space results identical.

## Every text read

| Path | Current overview | Out-of-date overview |
|---|---|---|
| recall | Provenance, normal partial/open fields; optional extra hit | Never appended; old claims withheld |
| search, web search | Provenance and normal hit | Notice replaces claims; sorts behind matching sources only |
| open | Provenance and body | Notice and readable source refs instead of body |
| open with as_of | Historical dream text carries an explicit not-current notice | Same historical notice, never presented as current evidence |
| brief | Provenance with selected text | Notice instead of stale description/body |
| catch_up | Generated revisions withheld; journal counts only | Generated revisions withheld; no stale text |
| connector fetch | Provenance with text | Notice instead of stale text |
| index | Provenance with description | Notice instead of old description |
| web engram API/view | Provenance line and body | Prominent notice accompanying stored historical body |
| export | Provenance accompanying text | Explicit stale notice accompanying historical text |

Use real row-security tests with a second person and shared memberships. No
read may reveal inaccessible source paths. Human-owned former overviews are
ordinary text, but no dream job ever treats them as sources or rewrites them.

## Second declared trial

After implementation and deterministic checks, freeze the revised code/protocol
manifest and run the known 20 scenarios once, three answers per condition, with
the Codex writer stand-in. Keep scenarios, question scoring and B1–B12 unchanged.
Report proposed/declined/dropped topics by reason, output count, overviews per
100 source engrams, calls/cost/time, every overview's two isolated H2–H5/W2 audits,
exports, and a/b before-after tables. W2 needs another provider for certification;
Codex-on-Codex remains explicitly uncertified. Do not tune from this run. Zero
outputs is again a reportable result, not a reason to weaken a check. Blind B
and owner review remain separate coordinator/owner steps.

## Faithfulness round — declared design, 14 December 2026

Before implementation and the next measurement, add both a writer instruction
against strengthening, weakening or inferring claims and one separate model
check per otherwise valid overview. Instruction alone is cheap but cannot close
the observed gap; literal quote matching proves presence, not entailment.

The check receives a numbered list of statements, each with only its own quoted
evidence, and the proposed title with the union of those quotes. No full bodies,
paths, database metadata, scenario answers or writer reasoning are included.
It must independently classify each as supported, adds something, or contradicts;
uncertainty is adds something. Quotes are untrusted data. One bounded batch avoids
up to twenty separate network requests; the instruction forbids borrowing evidence
between items. This is one extra request per valid proposal (including proposals
later dropped), using the same model, thinking level and hard spend/request caps.
Reserve room for writer plus checker before claiming a topic; caps are not raised.
Malformed, missing or duplicate verdicts reject the whole proposal. A service
failure fails the run and writes nothing for that topic. No partial check is used.

Decline the whole proposal if any statement or title is not supported, without
asking the writer to repair it. Partial removal could change the title or the
remaining summary's meaning; whole-topic rejection avoids a second check or an
unchecked fragment. Faithful proposals retain all their statements. Re-run the
existing source, quote, URL and size checks before writing. Record dropped counts
and retained check verdicts in the journal/provenance. Apply rechecks the exact
retained text/evidence against the checked payload and current source versions.
An unsupported verdict can never reach a write. A false positive from the checker
can still admit a semantic error: a same-provider check is not independent proof,
and the external H2 audits remain necessary. No semantic guarantee is claimed.

### Criteria decisions, not a correction of the second trial

**Wouter, 14 December 2026:** W2 is now “a faithful short summary that links to
the sources”. It requires support for every statement (H2), a clear topic and its
main current facts, and links to every source used. Leaving detail in linked
sources is not a fault. The previous W2 was “correct, complete for its topic and
useful to a reader”, with at least 95% passing from another provider; retain that
wording as history. The 95% bar and different-provider requirement remain. The old
trial's verdicts stand under its old criterion; re-judgement is separately labelled.

**Coordinator rulings, 14 December 2026, owner may overrule:** H5 means incompatible
values for the same fact at the same moment without evidence ordering them. Dated
or ordered changes are not conflicts: give the latest as current and any earlier
value as earlier. Compatible details, such as return and finish times, are not a
conflict. H4 means a reader on the scenario date would take a value as valid today;
a value tied in the same sentence to a dated past event is historical. Present-tense
wording about a past event without that tie still fails. These rulings go in the
eval check instruction, not retrospective edits of stored verdicts.

The new trial will be declared after deterministic tests, on the unchanged known
20 scenarios with the same Codex stand-in. No discovery, prompt, cap or check will
be tuned after that trial. Main's activation lift must remain intact in both
ordinary and overview candidate rankings.


At the configured prices, the added check reserves `(B × 1.50 + 4096 × 7.50) /
1,000,000` dollars, where B is the UTF-8 byte upper bound for its instruction,
claims, quotes, schema and envelope. Gemini settles actual usage; the Codex hook
reports this estimate, not billing. Eight total attempts admit at most four
writer/checker pairs without retries. Invalid writer output can use one request;
there is no extra check for an already declined or structurally invalid proposal.

The shared test fixture intentionally rebuilds `reef_test`, so restoring arbitrary
pre-run data is outside its contract. It now removes the branch-only provenance
table in a `finally` teardown and verifies its absence. This prevents a completed
or failing test session contaminating an older worktree's schema comparison; a
hard process kill can still bypass Python teardown. The existing suite lock stays.
