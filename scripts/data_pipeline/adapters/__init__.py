"""Registro explícito de adaptadores: un adaptador nuevo se añade aquí y nada más."""

from __future__ import annotations

from collections.abc import Callable

from adapters.base import DatasetAdapter
from adapters.mendeley import MendeleyAdapter

ADAPTERS: dict[str, Callable[[], DatasetAdapter]] = {
    "mendeley": MendeleyAdapter,
}


def get_adapter(name: str) -> DatasetAdapter:
    try:
        factory = ADAPTERS[name]
    except KeyError:
        available = ", ".join(sorted(ADAPTERS))
        raise ValueError(f"adaptador desconocido: {name} (disponibles: {available})") from None
    return factory()
