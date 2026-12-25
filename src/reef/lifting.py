"""Lift matching engrams and files using this session, readable links and the reader's use.

All inputs are plain values. Nothing is read or stored here.
"""

import math
from dataclasses import dataclass
from uuid import UUID

#: Best engrams kept from each earlier search.
PRIMED_PER_SEARCH = 3
#: Most distinct engrams that can carry session weight.
PRIMED_ENGRAMS = 10
#: How long an earlier search can count in this session.
PRIMING_MINUTES = 60
#: Candidate positions that can start spreading; files use a position too.
SPREAD_SOURCES = 20
#: Most matches the stage can lift; later results keep their order.
CANDIDATES = 50
#: Weight from the newest search, also the reference for a full primed share.
NEWEST_WEIGHT = 0.5
#: Fraction passed each round, also the reference for a full linked share.
PASSED_ON = 0.5
#: Most direct senders named in a recall note.
LINKED_FROM = 3


def primed_weights(earlier: list[list[UUID]]) -> dict[UUID, float]:
    """Count earlier results, halving weight for each older search.

    :param earlier: searches newest first, each with its best engrams first
    :returns: weight for at most ten distinct engrams
    """
    weights: dict[UUID, float] = {}
    weight = NEWEST_WEIGHT
    for ids in earlier:
        for engram_id in dict.fromkeys(ids[:PRIMED_PER_SEARCH]):
            if engram_id in weights or len(weights) < PRIMED_ENGRAMS:
                weights[engram_id] = weights.get(engram_id, 0.0) + weight
        weight *= 0.5
    return weights


def linked_weights(
    sources: dict[UUID, float],
    neighbours: dict[UUID, list[UUID]],
    closed: set[UUID],
) -> tuple[dict[UUID, float], dict[UUID, dict[UUID, float]]]:
    """Pass half the weight along links twice, naming each direct sender.

    :param sources: starting weight for each source
    :param neighbours: readable neighbours in both directions
    :param closed: replaced engrams, which receive and pass nothing
    :returns: received weights and their contributions by direct sender
    """
    origins: dict[UUID, dict[UUID, float]] = {}
    for source, weight in sources.items():
        if source in closed:
            continue
        current = {source: weight}
        for _ in range(2):
            following: dict[UUID, float] = {}
            for sender, amount in current.items():
                targets = list(
                    dict.fromkeys(
                        target
                        for target in neighbours.get(sender, [])
                        if target not in closed
                    )
                )
                if not targets:
                    continue
                share = amount * PASSED_ON / len(targets)
                for target in targets:
                    if target == source:
                        continue
                    following[target] = following.get(target, 0.0) + share
                    by_source = origins.setdefault(target, {})
                    by_source[sender] = by_source.get(sender, 0.0) + share
            current = following
    return {target: sum(parts.values()) for target, parts in origins.items()}, origins


def used_share(activation: float) -> float:
    """Map an activation to a share between 0 and 1.

    The logistic function ``1 / (1 + exp(-activation))``. It is fixed, so it
    needs nothing but the engram's own activation, and it rises with it.
    Activation is the logarithm of a sum of faded uses, so the share equals
    ``sum / (1 + sum)``: one use an hour ago gives a half.

    :param activation: the reader's activation of one engram, see :mod:`reef.usage`
    :returns: the share of the largest lift
    """
    return 1 / (1 + math.exp(-activation))


@dataclass(frozen=True)
class Why:
    """The match place and the sources of weight for an engram that rose."""

    place_by_match: int
    primed: bool
    linked_from: tuple[UUID, ...]
    used_before: bool = False


def lift(
    candidates: list[tuple[str, UUID]],
    primed: dict[UUID, float],
    linked: dict[UUID, float],
    origins: dict[UUID, dict[UUID, float]],
    *,
    priming_lift: float,
    spreading_lift: float,
    activation: dict[UUID, float] | None = None,
    activation_lift: float = 0.0,
) -> tuple[list[tuple[str, UUID]], dict[UUID, Why]]:
    """Sort engrams by a bounded lift, and files too when use counts.

    Without ``activation`` every file keeps its slot: neither earlier results
    nor links say anything about a file. With it, a file competes like an engram.

    :param candidates: matching rows, best first
    :param primed: weight from earlier searches
    :param linked: weight received along links
    :param origins: contributions by the direct sender
    :param priming_lift: maximum factor added by priming
    :param spreading_lift: maximum factor added by spreading
    :param activation: the reader's activation of what they have used, or None
        when use does not count
    :param activation_lift: maximum factor added by the reader's own use
    :returns: the new order and notes only for engrams and files that rose
    """
    moving = {"page"} if activation is None else {"page", "file"}
    kinds = {row_id: kind for kind, row_id in candidates}
    places = {
        row_id: place
        for place, (kind, row_id) in enumerate(candidates, 1)
        if kind in moving
    }
    used = {row_id: used_share(value) for row_id, value in (activation or {}).items()}

    def score(row_id: UUID) -> float:
        """Return a candidate's score from its place and its three shares.

        :param row_id: the engram or file
        :returns: the score used for a stable sort
        """
        primed_share = min(1.0, primed.get(row_id, 0.0) / NEWEST_WEIGHT)
        linked_share = min(1.0, linked.get(row_id, 0.0) / PASSED_ON)
        return (
            (1 / places[row_id])
            * (1 + priming_lift * primed_share)
            * (1 + spreading_lift * linked_share)
            * (1 + activation_lift * used.get(row_id, 0.0))
        )

    ordered = iter(sorted(places, key=score, reverse=True))
    ranking = [
        (kinds[row_id := next(ordered)], row_id) if kind in moving else (kind, slot)
        for kind, slot in candidates
    ]
    notes: dict[UUID, Why] = {}
    for place, (kind, row_id) in enumerate(ranking, 1):
        if kind not in moving or place >= places[row_id]:
            continue
        if not (primed.get(row_id, 0.0) or linked.get(row_id, 0.0) or row_id in used):
            continue
        parts = origins.get(row_id, {})
        notes[row_id] = Why(
            place_by_match=places[row_id],
            primed=primed.get(row_id, 0.0) > 0,
            linked_from=tuple(sorted(parts, key=parts.get, reverse=True)[:LINKED_FROM]),
            used_before=row_id in used,
        )
    return ranking, notes
