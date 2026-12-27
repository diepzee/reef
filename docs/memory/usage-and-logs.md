# Usage records, the search log and the call log

**Status:** all three live. Usage log since 18 November 2026 (PR #127);
search log on since 19 November 2026 (PR #133, privacy page #139); call
log on since 23 November 2026 (PRs #151, #154).

## What it does for a person

Home shows a person their own use (RUG-222): what they use most, and which
conversations opened or changed what. The records also measure Reef and let use
shape ranking. Since 14 December 2026 search can give a small lift
to engrams a person used often and recently, and since RUG-216 to files and
artifacts too. It is off by default and on in production (RUG-155). Each person can download their own rows, and
deleting the account deletes them. Nobody else, operators included, reads
another person's rows.

## How it works

### The usage log and activation (`src/reef/usage.py`)

- **`engram_access`:** one row each time a person, or an assistant for
  them, **opens or writes** an engram, a file or an artifact (RUG-216).
  Exactly one of `engram_id`, `attachment_id` and `artifact_id` is set.
  Appearing in search results or the index is not use and records nothing.
- **For a file** that is: storing it, opening it through an assistant, and
  opening or downloading it in the app. Its thumbnail, the preview panel
  and a picture shown inside an engram do not count, nor does a file drop.
- **For an artifact:** opening it, and saving, correcting or restoring a
  version. An old version read with `as_of` does not count, and neither does
  a view through a share by somebody outside the space.
- **Weights** (`usage.WEIGHTS`): a read, write or web edit counts 1; a
  correction and a `remember` count 3 (PR #193).
- Each row carries a digest of the conversation (`current_session_id`): the
  app's own chat id where it sends one, otherwise the connection's session.
- Each row names the assistant (`client`), where Reef knows it. Rows from before
  28 December 2026 do not.
- **Conversations on Home** (`home.group`): one app chat id is one conversation,
  however long the pauses. Uses with only a connection's label belong together
  when the same assistant leaves less than 30 minutes between them, or when they
  share that label. Use on the website is not a conversation.
- **How often on Home:** uses of one thing less than 30 minutes apart count as one
  time, because an assistant opens a long file piece by piece.
- **`engram_heat`:** activation per person and engram, the ACT-R
  base-level formula `ln(Σ weight × age^-0.5)` over the
  `REEF_USAGE_WINDOW` (50) most recent uses. The `refresh_activation` job
  recomputes it `REEF_USAGE_REFRESH_DELAY_SECONDS` (300 s) after a use.
- **Files and artifacts have no row in `engram_heat`.** Their activation is
  computed from the log when a search needs it. Dreaming does not count them.
- **Search can rank by activation; nothing ranks by the stored
  snapshot.** With `REEF_SEARCH_ACTIVATION` on (off by default, not
  measured), `recall` and `search` give a small bounded lift from the
  reader's own activation. `usage.current_activations` computes it at
  search time from `engram_access`, with the same SQL and settings as the
  job. See [priming-spreading.md](priming-spreading.md). `engram_heat` is
  still not used for ranking: only the data download holds it. The
  budgeted index counts plain uses in the last 90 days, not activation
  (`indexbudget.rank_main_engrams`).

### The search log (`src/reef/searchlog.py`)

- **`search_log`:** query text, ids of the engrams returned in order,
  session label, time. Not snippets, text or files.
- **Off by default** (`REEF_SEARCH_LOG`); on in production since
  19 November 2026, after the privacy page said so.
- **90 days** (`rls.SEARCH_LOG_DAYS`). The worker calls
  `reef_purge_search_log()` about once an hour (`worker.purge_old_logs`).
- **A miss:** a search followed, in the same session within an hour, by
  opening an engram it did not return.
- Priming reads it (`searchlog.earlier_results`); dreaming counts
  search/read pairs from it (`dreams._pairs`).

### The call log (`src/reef/calllog.py`)

- **`call_log`:** one row per tool call: method, the assistant's `reason`
  cut to 200 characters, caller kind, duration, item count, outcome. No
  arguments, text or results. Refused calls get a row too
  (`retired_tool`, `invalid_arguments`).
- **Off by default** (`REEF_CALL_LOG`); on in production since
  23 November 2026. 90 days, purged hourly, separately from the search log.

### Totals across people, never rows

Two database functions are the only way to look across people:

- `reef_search_log_totals(p_days)`: searches and searches with a miss
  (`just search-totals`).
- `reef_call_log_totals(p_days)`: calls and calls without a reason, per
  method and outcome (`just call-totals`).

Both count whole UTC days, 7 to 89 days back, leave flagged test accounts
out, and return no person, query, session or time. Run them inside
`reef-app` so they use the app's role (runbook, "The call log").

## Switches and limits

| Variable | Default | Production |
|---|---|---|
| `REEF_SEARCH_LOG` | off | on |
| `REEF_CALL_LOG` | off | on |
| `REEF_USAGE_DECAY` | 0.5 | |
| `REEF_USAGE_WINDOW` | 50 | |
| `REEF_USAGE_MIN_AGE_HOURS` | 1/60 | |
| `REEF_USAGE_REFRESH_DELAY_SECONDS` | 300 | |
| `REEF_SEARCH_ACTIVATION` | off | on |
| `REEF_SEARCH_ACTIVATION_LIFT` | 0.3 | |

Retention (90 days) is a constant in `rls.py`, not a setting: changing it
would weaken a promise on the privacy page.

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 17 Nov 2026 | Usage and activation are private per person, also in shared spaces | Wouter | Reading habits are not other members' business |
| 18 Nov 2026 | Searches are logged for everyone, 90 days, private; only totals across people | Wouter | Measure search on real questions |
| 26 Nov 2026 | A correction counts three times, like "remember this" | Wouter | Both are explicit signals |
| 25 Dec 2026 | Files and artifacts count and fade like engrams; dormancy waits for 90 days of log | Wouter (RUG-216) | A file opened every week should not lose to an engram beside it |
| 28 Nov 2026 | Only opening and writing count as use, strictly | Wouter | Showing is not using |

## Measurements

Production held 2 usage rows from one person between 18 and 28 November
2026, against 91 logged searches ([`memory-engine.md`](../specs/memory-engine.md)
section 2.5). The cause: `recall` answers with passages, so an assistant
rarely opens an engram, and only opening and writing count.

## Known limits and open work

- **Too little use to learn from.** Everything that would rank by use
  (activation bonus, associations, dormancy, the per-dream search check)
  depends on data that barely exists. That is part of why the redesign is
  frozen (see [engine-redesign.md](engine-redesign.md)).
- **A web edit counts once.** The design gave a person's own edit twice an
  assistant's weight (RUG-96).
- **No daily cap on what counts as use.** Planned, not built; it matters
  once `REEF_SEARCH_ACTIVATION` is switched on.
- No episodes or session records: there is no table for sessions (RUG-24,
  frozen).

## Links

- Spec: [`memory-engine.md`](../specs/memory-engine.md) sections 2.5, 2.6, 3.6.
- Runbook: "The search log", "The call log (RUG-40)".
- PRs: #127, #133, #139, #151, #154, #187, #190, #193, #194. Tickets:
  RUG-23, RUG-34, RUG-45, RUG-85, RUG-89.
