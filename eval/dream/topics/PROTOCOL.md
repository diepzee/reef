# Topics fiction — frozen method

RUG-163 step 2a, 15 December 2026. This is an approved local experiment.
It builds the memory of one invented person, **Senne Vermeer**, in the invented
town of **Veldhaven**. No real personal data enters this experiment.

## Script before memory

Seed **16320261215** fixes a chronological schedule of 900 conversations from
1 January 2025 through 30 June 2026. Thirty subjects have 24 conversations each;
180 conversations (20%) concern unrelated one-off matters. Subjects recur
throughout the period, with people and places shared across some subjects.
House renovation becomes separate kitchen and damp-remediation work; a club
repair programme and a school cycling initiative later share an event and budget.
The subject dossiers explain these changes independently of memory storage.

`topics_script.py` asks `gpt-6-astra` to draft each complete dossier and every
person message once. Those drafting calls have no tools or memory access. They
are data preparation, not assistant memory sessions. The fixed seed controls
the schedule, not model sampling. Exact reproduction uses the frozen output,
not a claim that model calls are deterministic. Failed or invalid drafts stop;
there are no silent retries or replacements. The reviewer reads messages from
the beginning, middle and end of all subjects and a spread of one-offs, records
observations and sample ids, then freezes script and protocol hashes.
Independent dossier ranges may be drafted concurrently. Each new request first
claims its output path; a second process refuses an unfinished claim instead of
drafting those messages again. This does not create helper agents or give the
drafting model tools. Memory conversations remain sequential.
The school cycling dossier is drafted after the club dossier, using its completed
timeline as a continuity source for their shared event and cash balance. Its
messages add the school's perspective and do not copy the club's text.
The energy and neighbourhood-meal dossiers likewise receive the completed house
and choir timelines for shared building work and venue facts. On 15 December,
the coordinator approved factual corrections before the freeze, with originals
retained and every change logged with its reason. Dates, subject ids and limits
stay fixed. This permission does not cover intended changes within a subject,
easier filing, or any changes after freezing. The report counts corrected messages.

Every message starts with its simulated ISO date and asks to remember practical
information. Dutch is the main language; selected work conversations use English.
No message asks for a length, filing scheme, folders, headings, tags, links,
splitting or merging. The assistant sees only the current person message and
the existing memory. Dossiers, truth labels, future messages and target counts
are withheld. Subject evolution describes changes in life, not storage advice.
If the assistant keeps thirty long engrams, that is an observed outcome.

## Isolation and assistant

The only allowed database is `reef_topics_fiction_163` on loopback port 5433,
using the ordinary `reef` application role. Bind `DATABASE_URL` before any
`reef` import, reject other connection or migration overrides, verify the live
database name and role, and migrate this existing empty database. Never connect
to the default `reef` database or any private export. All text, raw model output,
truth records, checkpoints and logs stay in
`~/.reef-eval-private/topics-fiction/2026-12-15/` outside git.

Use the existing conversation runner and `gpt-6-astra`, with product MCP tools
only. Disable shell, filesystem, web, apps, plugins and additional agents.
Memory sessions run sequentially to make causality unambiguous. Product writes,
optimistic version checks, embedding and retrieval remain in use. Local services
only; no Gemini, dream, production, Linear, private queries or private imports.
Disable telemetry and search logging. Allow the same local embedding budget of
100,000 pieces per day as RUG-156. Reject missing vectors and query fallback.

## Stops fixed before the first memory session

Stop at **300 live authored engrams**, **900 completed sessions** or **four hours
of generation**, whichever comes first. The automatic persona is counted
separately. A serialized product-call guard refuses creations above 300.
Generation time includes session startup, model calls, tools and between-session
work during each active run; preparation, script drafting, manual pauses and
final measurements are excluded. Resume consumes all previously recorded active
time. Give each conversation only the remaining time; terminate its process
group at the deadline. An interrupted session remains pending, never replayed.

At 300 completed sessions, then every 50, use the last 100 sessions' net creation
rate and mean session duration to project the remaining count. Stop if that rate
is non-positive or cannot reach 300 within the remaining session or time budget.
This futility stop does not permit changes to the script, model or filing advice.
On any limit, ambiguity, integrity failure or service failure, preserve what
happened and ask the coordinator before further generation. Do not retry writes.

## Truth and measurements

Each scripted session has a stable subject id or `none`. Record every actual
product-call mutation by stable engram id, old/new ref and version, session and
subject. Record deletions too. Changed revision bodies retain the same provenance.
The truth map is the union of subjects whose sessions created or changed each
engram; it is not inferred from search, vectors, titles or final prose. Movement
does not lose identity. A remembered fact that the assistant omits has no write
edge. A no-op call has no new edge. Bootstrap persona has no scripted subject.
Moves and deletions count as changes in this causal map; the before/after record
distinguishes them from content revisions. Deleted engrams are excluded from live
counts, while their history remains in the truth map.

Save public assistant calls, per-session receipts and full checkpoints every
50 completed sessions and at a stop. A pending session blocks automatic resume.
Verify recorded revision bodies against product revision history before reporting.

Report completed and interrupted sessions, active generation hours, live authored
engrams and automatic personas. For all 30 predefined subjects, report the count
of live engrams they wrote, including zero, and its min/median/p75/p90/max and
frequency distribution. Report the fraction of live engrams with two or more
recurring subjects, and separately with two or more truth labels including
`none`. Report both any-one-off and exclusively-one-off shares, since these
overlap other subjects. These are provenance observations, not semantic purity.

Report direct folder sizes by space/path (with root explicit), distinct tags,
and the calls and JSON characters required to enumerate the whole memory via
the actual product `load_index`, recursively expanding every returned folder.
Include the first response's operating protocol and all expansions in the total;
also give the total without the first protocol. Verify listed refs cover live
authored refs, and report persona visibility separately. Save every index response.
Read a spread of live engrams and state whether notes are useful, repetitive,
overlarge or unexpectedly combined. All numbers are observations of this run.

## Validation and delivery

Run only `just test-py` from this worktree. The new pure tests use `--noconftest`
so the shared test schema cannot connect to another database. Integration evidence
comes from the actual isolated run, not a second database. Stage named files,
never `uv.lock`. Publish protocol, generator, runner changes and the dated report
in a new draft PR; do not merge. No text-bearing artifact is committed.
