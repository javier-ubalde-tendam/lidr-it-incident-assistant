"""Selección reproducible de tickets con `--limit`."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Sequence

from adapters.base import TicketCandidate


def _rank(seed: int, value: str) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode()).hexdigest()


def order_by_external_id(candidates: Sequence[TicketCandidate]) -> list[TicketCandidate]:
    return sorted(
        candidates,
        key=lambda c: (c.external_id.isdecimal() is False, len(c.external_id), c.external_id),
    )


def select_candidates(
    candidates: Sequence[TicketCandidate], limit: int | None, seed: int
) -> list[TicketCandidate]:
    """Elige hasta `limit` tickets repartiendo por estratos (round-robin) para cubrir variedad.

    El orden dentro de cada estrato depende solo de `seed` y del `external_id`, no del orden de
    entrada, y el resultado se devuelve ordenado por `external_id`.
    """
    if limit is None or limit >= len(candidates):
        return order_by_external_id(candidates)
    strata: dict[tuple[str, ...], list[TicketCandidate]] = defaultdict(list)
    for candidate in candidates:
        strata[candidate.stratum].append(candidate)
    queues = {
        key: sorted(members, key=lambda c: _rank(seed, c.external_id))
        for key, members in strata.items()
    }
    turn_order = sorted(queues, key=lambda key: (-len(queues[key]), _rank(seed, "|".join(key))))
    chosen: list[TicketCandidate] = []
    position = 0
    while len(chosen) < limit:
        for key in turn_order:
            if position < len(queues[key]) and len(chosen) < limit:
                chosen.append(queues[key][position])
        position += 1
    return order_by_external_id(chosen)
