"""Métricas de recuperación: Recall@K, Precision@K, MRR y autorrecuperación (T049; T135 de 001).

Reglas (contracts/evaluation.md §2, research R-20):

- Por consulta, sobre los K primeros resultados en el orden devuelto por `RetrievalService`:
  Recall@K = |relevantes ∩ top-K| / |relevantes|; Precision@K = |relevantes ∩ top-K| / K (se divide
  por K aunque haya menos resultados); RR = 1/rango del primer relevante en top-K (0 si no hay).
- Agregado: media de los valores por consulta (*macro*); `numerator` es la suma de los valores y
  `denominator` el número de consultas evaluables.
- Consultas **sin referencia relevante** (relevancia insuficiente): Recall y RR no están definidos;
  se excluyen con el motivo `no_relevant_reference` y se publica cuántos resultados devolvieron.
- Búsquedas **fallidas** cuentan como 0 en la métrica de extremo a extremo; además se publica la
  métrica condicionada a búsquedas correctas, con el fallo como exclusión justificada.
- Autorrecuperación (invariante 0): consultas cuyo resultado contiene su propio ticket o cualquier
  ticket de consulta `EVAL-Q-*` (nunca elegibles).

Sin denominador la métrica es `not_measurable` (`value = None`), nunca un 0 verificado.
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

QUERY_PREFIX = "EVAL-Q-"
DECIMALS = 4


@dataclass(frozen=True)
class Metric:
    value: float | None
    numerator: float
    denominator: int
    excluded: dict[str, int] = field(default_factory=dict)
    limitation: str | None = None

    @property
    def status(self) -> str:
        return "measured" if self.value is not None else "not_measurable"

    def to_dict(self) -> dict[str, Any]:
        numerator: float | int = self.numerator
        if isinstance(numerator, float) and numerator.is_integer():
            numerator = int(numerator)
        elif isinstance(numerator, float):
            numerator = round(numerator, DECIMALS)
        return {
            "value": None if self.value is None else round(self.value, DECIMALS),
            "numerator": numerator,
            "denominator": self.denominator,
            "excluded": dict(sorted(self.excluded.items())),
            "status": self.status,
            "limitation": self.limitation,
        }


def ratio(
    numerator: float,
    denominator: int,
    excluded: Mapping[str, int] | None = None,
    *,
    limitation: str | None = None,
) -> Metric:
    if denominator <= 0:
        return Metric(
            None,
            numerator,
            0,
            dict(excluded or {}),
            limitation or "sin casos evaluables: la métrica no se ha podido medir",
        )
    return Metric(numerator / denominator, numerator, denominator, dict(excluded or {}), limitation)


@dataclass(frozen=True)
class RetrievalQuery:
    case_id: str
    query_external_id: str
    relevant: frozenset[str]
    retrieved: tuple[str, ...]  # identificadores externos en el orden devuelto
    status: str = "results"  # results | no_results | failed
    error_code: str | None = None

    @property
    def failed(self) -> bool:
        return self.status == "failed"


def _hits(query: RetrievalQuery, k: int) -> int:
    return sum(1 for item in query.retrieved[:k] if item in query.relevant)


def recall_at_k(query: RetrievalQuery, k: int) -> float | None:
    if not query.relevant:
        return None
    return _hits(query, k) / len(query.relevant)


def precision_at_k(query: RetrievalQuery, k: int) -> float:
    return _hits(query, k) / k


def reciprocal_rank(query: RetrievalQuery, k: int) -> float | None:
    if not query.relevant:
        return None
    for rank, item in enumerate(query.retrieved[:k], start=1):
        if item in query.relevant:
            return 1 / rank
    return 0.0


def self_retrieval_count(queries: Sequence[RetrievalQuery]) -> int:
    return sum(
        1
        for query in queries
        if query.query_external_id in query.retrieved
        or any(item.startswith(QUERY_PREFIX) for item in query.retrieved)
    )


Scorer = Callable[[RetrievalQuery, int], float | None]


def _mean(
    queries: Sequence[RetrievalQuery], k: int, scorer: Scorer, *, conditional: bool
) -> Metric:
    excluded: Counter[str] = Counter()
    values: list[float] = []
    for query in queries:
        if not query.relevant:
            excluded["no_relevant_reference"] += 1
        elif query.failed and conditional:
            excluded["search_failed"] += 1
        else:
            score = 0.0 if query.failed else scorer(query, k)
            values.append(score or 0.0)
    return ratio(sum(values), len(values), excluded)


def aggregate(queries: Sequence[RetrievalQuery], k: int) -> dict[str, Any]:
    """Métricas agregadas con numerador, denominador y exclusiones por motivo (sin umbrales)."""
    scorers: dict[str, Scorer] = {
        "recall_at_k": recall_at_k,
        "precision_at_k": precision_at_k,
        "mrr": reciprocal_rank,
    }
    self_hits = self_retrieval_count(queries)
    without_reference = [query for query in queries if not query.relevant]
    return {
        "k": k,
        **{name: _mean(queries, k, s, conditional=False).to_dict() for name, s in scorers.items()},
        "conditional_on_successful_search": {
            name: _mean(queries, k, s, conditional=True).to_dict() for name, s in scorers.items()
        },
        "self_retrieval": {"value": self_hits, "invariant": 0, "holds": self_hits == 0},
        "counts": {
            "queries": len(queries),
            "with_relevant_reference": sum(1 for query in queries if query.relevant),
            "search_failed": sum(1 for query in queries if query.failed),
            "no_results": sum(1 for query in queries if query.status == "no_results"),
        },
        "without_relevant_reference": {
            "queries": len(without_reference),
            "results_returned": sum(len(query.retrieved[:k]) for query in without_reference),
        },
    }


def per_query(queries: Sequence[RetrievalQuery], k: int) -> list[dict[str, Any]]:
    """Detalle por consulta (solo identificadores y valores, sin textos)."""

    def rounded(value: float | None) -> float | None:
        return None if value is None else round(value, DECIMALS)

    return [
        {
            "case_id": query.case_id,
            "query_external_id": query.query_external_id,
            "status": query.status,
            "error_code": query.error_code,
            "relevant": sorted(query.relevant),
            "retrieved": list(query.retrieved[:k]),
            "recall_at_k": rounded(recall_at_k(query, k)),
            "precision_at_k": rounded(precision_at_k(query, k)),
            "reciprocal_rank": rounded(reciprocal_rank(query, k)),
        }
        for query in queries
    ]
