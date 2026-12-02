"""Interfaz de los adaptadores de dataset.

Un adaptador lee los ficheros de origen (solo lectura) y devuelve tickets ya expresados en el
modelo canónico de la feature 001 (`schema_version` 1.0). No accede a base de datos ni a proveedores
de IA; la selección, los límites, la escritura de lotes y los informes son comunes.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass
class TicketCandidate:
    """Ticket canónico (dict con los campos del esquema de lote) y su metadato de proceso."""

    external_id: str
    ticket: dict[str, Any]
    # Clave de estratificación para la selección reproducible con `--limit`.
    stratum: tuple[str, ...] = ()
    # Identificadores estables de origen enlazables desde resoluciones revisadas.
    source_refs: frozenset[str] = frozenset()
    counters: Counter[str] = field(default_factory=Counter)


@dataclass
class Extraction:
    """Resultado de aplicar un adaptador a un directorio de origen."""

    tickets_read: int
    candidates: list[TicketCandidate]
    exclusions: Counter[str]
    # Estadísticas del origen completo (no del subconjunto seleccionado).
    source_stats: dict[str, Any]


class DatasetAdapter(Protocol):
    name: str
    dataset_name: str
    source_system: str
    transform_version: str
    # Ficheros de origen que el adaptador lee, relativos al directorio de entrada.
    source_files: tuple[str, ...]
    # Campo canónico -> cómo se obtiene cuando no es una copia directa del origen.
    field_derivations: dict[str, str]

    def extract(self, input_dir: Path) -> Extraction: ...
