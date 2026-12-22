# Representative document pilot — declared before replay

14 December 2026, RUG-156. Stop after one small pilot, approximately fourteen
documents. No dream, production access, blind material or large generation.
Keep the first two pilots unchanged. Use a fresh fictional principal in
`reef_dream_b` or `reef_dream_c`; no account or database is reset.

## The person and the documents

Nora and Mats, with Liv and Bo, remain the invented household in Dauwdam.
The earlier January–March 2024 events are history. In April–June Nora prepares
work on the cellar, takes responsibility for the neighbourhood reading room,
and hands the Lumen pilot to colleagues. These activities produce documents
before they produce isolated reminders: a work specification, a handover with
worked acceptance cases, household agreements, seasonal plans and running
activity records. A document has a reader, a decision to support and unresolved
questions. A list item must describe a distinct choice, check or observation.

The first versions are newly authored fictional material. Do not copy the
owner's content, expand prose to reach a character count, repeat an archive,
or fill space with interchangeable cases. Existing dates and values keep
their earlier meaning; new decisions receive observation/effective dates.
Budgets, access arrangements and responsibilities may naturally return in
different sections. Record those occurrences explicitly for the later
subject-map test, without designing them around its implementation.

## Authorship is an experimental assumption

This is a **document-first, mixed-authoring arm**. Nora already keeps her own
working documents and imports their text through Reef's normal person write
path. This preserves the supplied document as a document, rather than asking
an assistant to turn it into a summary or file. The person chooses the initial
document names, links and tags as part of those authored documents. They are
not instructions to the assistant. This is a deliberate change from the
second pilot's assistant-only capture, not evidence that the owner's first
versions were person-written: their authorship is unknown.

Later person edits replay explicit changes to the authored text through the
same write path. A fixed subset of later sessions uses the existing real
Codex/Reef conversation runner: the person reports a changed decision or asks
for a correction, and the assistant chooses its tools and wording. It receives
only the real product protocol, its memory and that session's message. No
instruction names a desired length, filing pattern, heading structure or tag.
Report the two channels separately. This arm tests document shape and lifecycle;
it does not test whether an assistant spontaneously creates that shape.

## Frozen inputs and clocks

Before replay, freeze the initial Markdown, chronological edit events, ledger,
subject occurrences, assistant messages and their hashes. Every person edit
has a substantive reason and an exact old/new span; a mismatch stops replay.
No loop pads a document until it crosses a threshold. Some documents remain
untouched after import; two substantial dossiers are expected to become long
because they contain different work packages or acceptance cases, not because
the assistant is asked for more words.

Use full simulated timestamps. Short editing sessions contain several small
changes minutes apart; later sessions revisit a decision after days or weeks.
Within an assistant session, retain the actual sequence and use the declared
session timestamp for writes. Report zero-time gaps as a simulation artifact,
not evidence of a human's real editing speed. Preserve the actual person and
assistant channel on revisions, and all before/after text in receipts.

Writes, history, links and embeddings use product code. Completed steps resume
only against matching input hashes and a matching current snapshot. Never
repeat an ambiguous assistant turn automatically. Service failure stops the
pilot; ordinary tool refusals remain findings. The fictional session clock
does not replace Codex's host date, a known limitation from pilot two.

## Measurement and reading

Measure the observed shape, not success against numerical targets: counts,
length quantiles, revisions, links, tags, paths, files, logs, inboxes, creation
weeks and engrams per session. Add first-version lengths; first/final length
ratios; later signed length changes and absolute magnitudes; positive/negative/
zero counts; inter-revision gaps; first-to-last edit spans; versions for bodies
above/below 6,000; and `##`, `###`, list-item and bold-span counts in long bodies.
Report definitions and denominators, including the automatic persona stub
separately. Do not silently drop deletions, zero changes or outliers.

The ledger distinguishes imported person assertions, later changes, plans and
outcomes, and lists source headings and literal spans. The subject map records
multiple occurrences within one document as well as across documents. It is
an authored label set, not output of the future RUG-157 algorithm. Verify its
quotes against the actual written versions; assistant paraphrases require
explicit review. No model judge or search-based label tuning.

After replay, read three long documents in full: the two largest and a third
chosen by alphabetical path among remaining long documents. Judge whether
they support practical decisions and read like kept working documents or
generated bulk. Record weaknesses; do not rewrite them after seeing the
measurements. Export Markdown and a readable README, update PR #301, then stop.

## Frozen pilot scope

The material is `representative/pilot.json`, fourteen initial Markdown documents
and two files of distinct dated additions. The replay has 56 chronological
events: 14 person imports, 34 person edits/additions and eight assistant sessions.
Assistant sessions come last, on 24–28 June, so their wording cannot break a
later exact person replacement. This simplifies replay and understates mixed
authorship within a single editing burst. The supplied documents are imported
as engrams, not uploaded as attachments; there are no new files in this arm.
That deliberately leaves the production file-heavy shape unrepresented.

The development ledger audits 20 selected changing/practical claims and six
questions. It is not an exhaustive fact ledger for every sentence in these
documents. The subject map is likewise a labelled sample, with several
occurrences per topic and explicit headings. Preserve historical bindings when
a correction removes an old literal span. Review the actor's current text
before binding paraphrases; missing facts are separate from retrieval misses.
Use the existing deterministic measures without an answerer or judge. Retrieval
is measured at 3 July, after the dated summer hours and July responsibilities
take effect; older-dated questions still use their own labelled validity date.

Each completed tool call saves a versioned snapshot, allowing several edits at
the same simulated timestamp to retain their actual version order. Compare
these observations with product revisions, including the writer channel. A
pending step without a receipt stops; neither person nor assistant writes are
automatically repeated across that ambiguous boundary.
