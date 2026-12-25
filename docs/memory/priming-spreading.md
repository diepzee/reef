# Priming, spreading and the recall path

**Status:** built 30 November 2026 (RUG-25, PR #206), **off by default**.
Measured with no gain; kept in the code, switched off (RUG-38, decided
1 December 2026). Each person may opt in through Memory settings. RUG-38
is frozen with the rest of the redesign.

A third lift, from the reader's own **activation**, was added on
14 December 2026 (RUG-155). It is **off by default** and **not measured**.
Only a server variable switches it on; there is no choice per account.

## What it would do for a person

- **Priming:** in a follow-up question ("and when does it end?"), engrams
  that earlier searches of the same conversation returned get a small
  lift.
- **Spreading:** engrams linked from good matches get a small lift.
- **Activation:** engrams, files and artifacts the person opened or wrote
  often and recently get a small lift in their own searches.
- **Recall path:** an engram that rose says why (`why`: its place by
  match, whether it was primed, whether the person's own use helped
  (`used_before`), and up to three linked neighbours that passed it
  weight).

## How it works

- After the merge, the reranker and the file spread, `search._lift_order`
  takes the first `lifting.CANDIDATES` (50) matches and reorders the
  engrams among them with `lifting.lift`. With activation off, files keep
  their slots. With it on, files take part like engrams (RUG-216). Nothing
  new enters.
- **Priming weight** (`lifting.primed_weights`): the best
  `PRIMED_PER_SEARCH` (3) engrams of each earlier search in the session,
  over the last `PRIMING_MINUTES` (60), read from the search log
  (`searchlog.earlier_results`). The newest search gives 0.5, halving for
  each older one; at most `PRIMED_ENGRAMS` (10) engrams. Live priming
  therefore needs `REEF_SEARCH_LOG` on.
- **Spreading weight** (`lifting.linked_weights`): from the first
  `SPREAD_SOURCES` (20) places, half the weight passes along readable
  links for two rounds (`links.neighbourhood`, at most 2,000 link rows).
  Replaced engrams pass and receive nothing.
- **Activation share** (`usage.current_activations`,
  `lifting.used_share`): with `REEF_SEARCH_ACTIVATION` on, one query
  inside the stage's savepoint computes the reader's activation of the
  candidate engrams and files from `engram_access`, at search time. It uses the same
  SQL and settings as the `refresh_activation` job (see
  [usage-and-logs.md](usage-and-logs.md)), not the stored snapshot in
  `engram_heat`, so a use counts at once and an old use has faded. The
  share is the logistic function `1 / (1 + exp(-activation))`. That equals
  `s / (1 + s)`, where `s` is the sum of faded uses: one use an hour ago
  gives 0.5, one use a day ago 0.17, a month ago 0.04. An engram the
  reader never used has share 0. Row security leaves only the reader's own
  usage rows, also in a shared space.
- **The bound:** score = `(1 / place) × (1 + priming_lift × share) ×
  (1 + spreading_lift × share) × (1 + activation_lift × share)`, each
  share at most 1. So a result with one full lift moves from place `p` to
  about `p / (1 + lift)`: at 0.3, place 6 passes place 5 and place 5
  passes place 4, and places 1 to 3 never change. The factors multiply:
  with all three switches on and three full shares, the factor is
  1.3³ ≈ 2.2. An engram that does not match cannot enter on links or use
  alone.
- **Artifacts** come back as a list of their own (`artifacts.search_artifacts`).
  There the same share and bound multiply the word score, among the best 50
  matches. An artifact that holds every word asked still comes before one
  that does not.
- A question with a quoted phrase or exclusion is never lifted. A failure
  in the stage keeps the match order (savepoint).
- `brief` is never primed and never lifted by activation: it records what
  it returns as use, so neither may choose what it returns.
- Nothing is stored; priming is not use. Appearing in results is not use
  either, so the activation lift does not feed itself through `recall`.
  Opening an engram is use.

## Switches and limits

| Variable | Default | What it does |
|---|---|---|
| `REEF_SEARCH_PRIMING` | off | Default for priming; each account can override it |
| `REEF_SEARCH_SPREADING` | off | Default for spreading; each account can override it |
| `REEF_SEARCH_PRIMING_LIFT` | 0.3 | Largest lift from priming |
| `REEF_SEARCH_SPREADING_LIFT` | 0.3 | Largest lift from links |
| `REEF_SEARCH_ACTIVATION` | off | Switches the activation lift on for everyone; no choice per account |
| `REEF_SEARCH_ACTIVATION_LIFT` | 0.3 | Largest lift from the reader's own use |

Before priming goes on for everyone, the runbook asks for a sentence on
the privacy page. The per-account opt-in (PR #211) already added one.

## Decisions

| Date | Decision | Who | Why |
|---|---|---|---|
| 17 Nov 2026 | Priming and spreading each ship behind a switch; on for everyone only after a measured gate | Wouter | Weak evidence for spreading |
| 28 Nov 2026 | Priming feeds on the session's earlier results, not on use | Wouter | Assistants answer from `recall` and rarely open engrams, so there was no use to prime from |
| 28 Nov 2026 | No activation bonus and no "associated" list in `open` yet | Builder's call, in the design | No usage data to rank by or test on |
| 1 Dec 2026 | Both stay in the code, switched off, not removed | Wouter (RUG-38) | No gain, but the test set was too small to call them useless |
| 14 Dec 2026 | Activation used as a small bounded lift, switched on by server variable, without a measured gate | Wouter (RUG-155) | He wants recency and frequency of use to count a little; the measurement waits for more usage data |

## Measurements

Eval world, production test account, 30 November 2026, three repeats per
setting ([report](../eval/2026-11-30-priming-spreading-world.md)). The gate
asked for at least two more answers in the first five on the mechanism's
own set, with no losses elsewhere.

| Setting | All @5 (284) | Follow-up second turns @5 (26) | Linked cards @5 (8) |
|---|---:|---:|---:|
| Both off | 244 | 16 | 3 |
| Priming 0.3 / 0.5 / 1.0 | 244 / 244 / 244 | 16 / 16 / 16 | 3 / 3 / 3 |
| Spreading 0.3 / 0.5 / 1.0 | 244 / 245 / 243 | 16 / 16 / 16 | 3 / 3 / 3 |

**Gate missed.** A diagnostic showed the stages ran and changed order.
But of the ten missed follow-up answers, seven started below place ten and
one was outside the pool; of five missed linked cards, three started below
place ten. A bounded lift cannot bring those into the first five.

Later, lowering `rrf_k` to 10 raised linked cards from 3 to 6 of 8
without any lift (see [search.md](search.md)): the merge, not the lack of
spreading, was the main cause.

## Known limits and open work

- **The activation lift is not measured.** No eval set holds usage, so
  nothing shows whether it helps or harms. The measurement waits for more
  usage data (RUG-155).
- The sets are small: 8 linked questions and 26 follow-up turns, from one
  made-up household.
- Associations (RUG-29), which spreading would also follow, were never
  built and are frozen.

## Where docs and code disagree

- [`memory-engine.md`](../specs/memory-engine.md) section 3.2 proposes a
  personalised PageRank (ten rounds, damping 0.5). The code passes weight
  for two rounds over links, at half weight each round.
- The runbook says the switches "stay off for this build". Since PR #211
  they are account defaults, not global switches; a person can opt in.

## Links

- Spec: [`2026-11-28-priming-spreading-design.md`](../specs/2026-11-28-priming-spreading-design.md).
- Report: [`docs/eval/2026-11-30-priming-spreading-world.md`](../eval/2026-11-30-priming-spreading-world.md).
- PRs: #206, #210, #211. Tickets: RUG-25, RUG-32, RUG-38, RUG-155.
