# Gather dream — design before measurement

Status: draft for RUG-152, 14 December 2026. No candidate or prompt measurement
has run. The job stays off. The owner approved the renewal and recall choices below before code.

## Candidate method

Work within one owned, consenting space. Exclude every engram ever created by
gather, including ones subsequently edited by a person, to prevent recursive
summaries. Use exact Unicode-normalised title phrases (two to four words),
capitalised title tokens of at least four letters, and common resolved wiki-link
targets as topic anchors. An anchor must occur in at least three source engrams;
body occurrences use word boundaries, not substring matching. Apply the same
rules to Dutch and English. Do not use any evaluation item, path or phrase as a
rule. Coalesce identical source sets, preferring the longest anchor, then sort
stably. A model must still reject generic headings and look-alike topics.

Skip an exact coverage case when one source already contains all the others'
normalised bodies. The model additionally decides whether one source already
covers the topic semantically. Require one current author across the complete
candidate group, using the author of the current revision, as the product does;
skip and journal a count for multi-author groups, rather than partitioning one
ambiguous topic into conveniently single-author groups.

Fixed resource bounds: at most 32 candidate groups per dream, 3–10
sources per group, and 30,000 source-body characters per request. Supply whole
source bodies; refuse an oversized group rather than silently cutting evidence.
The existing request, action and monetary caps remain tighter limits wherever
they apply. H8 includes capped sweeps: an unchanged set of source ids/versions
does not drain a backlog on later dreams. A source addition, edit, removal or
loss of reachability permits a new sweep; failed batches release their claim.
This may leave capped topics untouched until source memory changes. These are engineering bounds, not targets on the known scenarios.

Limits: this misses subjects expressed only through paraphrases, common words
without title/link anchors, groups larger than the cap, and oversized sources.
A recurring anchor is only a candidate, not proof of identity or usefulness.
No embedding or model call is needed for candidate generation.

## Model and rendering

Through the existing Gemini client and spend reservation, first examine the
differences between sources: identities, project identifiers, place and edition,
dates, and conflicting values. Refuse look-alikes and already-covered topics.
The proposed output is structured statements with source references and literal
supporting quotes. Code verifies that source ids/quotes exist, every statement
has a same-space citation, and no replacement link is introduced. Render plain
language in the sources' language, with a wiki link on every statement. These
syntactic checks do not prove entailment: the eval's independent checkers must
measure that separately.

An older value is explicitly historical and dated. An undecided conflict stays
an undecided conflict. The production implementation never imports the Codex
stand-in; the eval supplies an adapter through the same model interface.

## Provenance and freshness

Storage: provenance JSON on the current engram and each revision,
containing the gather topic key, generation date, dream id, and exact source
ids/versions/revision ids. Saving ordinary human or assistant text clears the
current claim; historical provenance remains to prevent gather from taking that
engram back. This is data, not a title convention or a body-only disclaimer.

At read/search time, compare source versions and reachability under the caller's
row security, including same-space membership. Missing, moved or changed sources
make the overview stale immediately. Do not supply stale overview claims to an
assistant: return an explicit stale notice and readable source refs. The index
must not expose its old description as current. Search must put stale overviews
behind their sources. No write-time freshness cache is authoritative.

Initial creation uses the existing create primitive, journal and source links.
Undo must restore provenance as well as text/links; a human change makes the
ordinary version guard refuse overwriting it. The web change, if small, is a
provenance line and stale indication on the engram view.

## Approved choices

Renew only untouched dream-created overviews in place, keeping their path,
history, provenance and undo. Apply the same source checks as on creation in
place of the ordinary rewrite fact-loss guard. With fewer than three surviving
sources, leave the overview stale and count that in the journal; do not remove it.

Recall keeps the ordinary results exactly as without overviews. Append at most
one current overview, with a passage of at most 1,500 characters, only if ordinary
ranking would put it in the first five and its space is searched. Include its
provenance and the ordinary length, partial and open-call fields. Never append a
stale overview. The limit still counts ordinary results. Plain search and web
search rank overviews normally, except stale ones follow their own sources.

H7 therefore has a deterministic source-preservation check and an empirical
answer-quality check. Neither is replaced by the other.

## Evaluation and rollout

Keep B1–B12 unchanged. Evaluate the H and W criteria separately, reporting
unsupported or ambiguous cases rather than relaxing the criteria. For a Codex
writer stand-in, W2's different-provider requirement cannot be certified by a
Codex checker; report it as provisional, and support Gemini writing plus Codex
checks for the coordinator's final comparison. Two isolated checker calls must
agree for H2; the owner still reads five exported overviews for W3.

The existing per-job time switch establishes the pattern for a new gather
switch, also false by default. Keep the existing enable/outside-model switches,
space consent, scheduling delay, shared daily spend, journal and undo. No
production variable changes. Product and eval are separate pull requests.
