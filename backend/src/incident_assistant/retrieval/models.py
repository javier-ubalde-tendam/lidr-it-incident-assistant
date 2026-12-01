"""Modelos de la búsqueda de antecedentes (service-interfaces.md §6; FR-033–FR-035, FR-037).

`SearchResponse` añade `top_k` y `min_similarity` efectivos (tras aplicar la configuración) para
que los consumidores informen de los parámetros realmente usados.
"""

from dataclasses import dataclass
from typing import Literal


class InvalidSearchRequest(ValueError):
    """Petición de búsqueda inválida (consulta ambigua o vacía, `top_k` o umbral fuera de rango)."""


@dataclass(frozen=True)
class SearchRequest:
    text: str | None = None
    ticket_id: int | None = None  # exactamente uno de text / ticket_id
    top_k: int | None = None  # None ⇒ SEARCH_DEFAULT_TOP_K; 1..SEARCH_MAX_TOP_K
    min_similarity: float | None = None  # None ⇒ SEARCH_MIN_SIMILARITY (desactivado por defecto)


@dataclass(frozen=True)
class SimilarTicket:
    ticket_id: int
    source_key: str  # "source_system:external_id"
    similarity: float  # 1 - distancia coseno, 4 decimales
    matched_unit_type: Literal["description", "summary"]
    chunk_no: int
    excerpt: str  # del texto protegido, ≤ SEARCH_EXCERPT_CHARS


@dataclass(frozen=True)
class SearchResponse:
    status: Literal["results", "no_results"]
    results: list[SimilarTicket]
    embedding_model: str
    query_ticket_id: int | None
    top_k: int
    min_similarity: float | None
