"""Métricas de recuperación (T049; compartidas con T135 de 001; evaluation.md §2–§3).

Valores calculados a mano sobre listas fijas: sin BD ni proveedores. No son evidencia de calidad.
"""

import math

import pytest
from evals.retrieval.metrics import (
    RetrievalQuery,
    aggregate,
    precision_at_k,
    ratio,
    recall_at_k,
    reciprocal_rank,
    self_retrieval_count,
)

pytestmark = pytest.mark.req("FR-045", "RA-05", "RA-03")


def q(
    case_id: str,
    relevant: set[str],
    retrieved: list[str],
    *,
    status: str = "results",
    query: str = "EVAL-Q-001",
) -> RetrievalQuery:
    return RetrievalQuery(
        case_id=case_id,
        query_external_id=query,
        relevant=frozenset(relevant),
        retrieved=tuple(retrieved),
        status=status,
    )


def test_recall_precision_and_reciprocal_rank_at_k() -> None:
    query = q("a", {"H1", "H2"}, ["H9", "H2", "H8", "H1", "H7"])

    assert recall_at_k(query, 1) == 0.0
    assert recall_at_k(query, 2) == 0.5
    assert recall_at_k(query, 5) == 1.0
    assert precision_at_k(query, 5) == pytest.approx(2 / 5)
    assert precision_at_k(query, 2) == pytest.approx(1 / 2)
    assert reciprocal_rank(query, 5) == pytest.approx(1 / 2)
    assert reciprocal_rank(query, 1) == 0.0


def test_precision_divides_by_k_even_with_fewer_results() -> None:
    query = q("a", {"H1"}, ["H1"])

    assert precision_at_k(query, 5) == pytest.approx(1 / 5)
    assert recall_at_k(query, 5) == 1.0


def test_queries_without_relevant_reference_have_undefined_recall() -> None:
    query = q("irr", set(), ["H1", "H2"])

    assert recall_at_k(query, 5) is None
    assert reciprocal_rank(query, 5) is None


def test_self_retrieval_counts_the_query_or_any_query_ticket_in_results() -> None:
    queries = [
        q("a", {"H1"}, ["H1", "EVAL-Q-001"], query="EVAL-Q-001"),
        q("b", {"H1"}, ["EVAL-Q-007"], query="EVAL-Q-002"),
        q("c", {"H1"}, ["H1"], query="EVAL-Q-003"),
    ]

    assert self_retrieval_count(queries) == 2


def test_aggregate_publishes_numerators_denominators_and_exclusions() -> None:
    queries = [
        q("a", {"H1", "H2"}, ["H1", "H3", "H2", "H4", "H5"]),  # R=1, P=2/5, RR=1
        q("b", {"H6"}, ["H7", "H6", "H8", "H9", "H10"]),  # R=1, P=1/5, RR=1/2
        q("c", {"H11"}, [], status="failed"),  # fallo: cuenta como 0 de extremo a extremo
        q("irr", set(), ["H1", "H2", "H3", "H4", "H5"]),  # sin referencia: excluida
    ]

    report = aggregate(queries, 5)

    recall = report["recall_at_k"]
    assert recall["denominator"] == 3
    assert recall["numerator"] == pytest.approx(2.0)
    assert recall["value"] == pytest.approx(2 / 3, abs=1e-4)
    assert recall["excluded"] == {"no_relevant_reference": 1}
    conditional = report["conditional_on_successful_search"]["recall_at_k"]
    assert conditional["denominator"] == 2
    assert conditional["value"] == pytest.approx(1.0)
    assert conditional["excluded"] == {"no_relevant_reference": 1, "search_failed": 1}
    assert report["precision_at_k"]["value"] == pytest.approx((2 / 5 + 1 / 5 + 0) / 3, abs=1e-4)
    assert report["mrr"]["value"] == pytest.approx((1 + 0.5 + 0) / 3, abs=1e-4)
    assert report["k"] == 5
    assert report["self_retrieval"] == {"value": 0, "invariant": 0, "holds": True}
    assert report["counts"] == {
        "queries": 4,
        "with_relevant_reference": 3,
        "search_failed": 1,
        "no_results": 0,
    }
    assert report["without_relevant_reference"]["results_returned"] == 5


def test_aggregate_with_no_evaluable_query_is_not_measurable_not_zero() -> None:
    report = aggregate([q("irr", set(), ["H1"])], 5)

    recall = report["recall_at_k"]
    assert recall["value"] is None
    assert recall["status"] == "not_measurable"
    assert recall["denominator"] == 0
    assert recall["limitation"]


def test_ratio_helper() -> None:
    measured = ratio(1, 4)
    empty = ratio(0, 0, limitation="sin casos")

    assert measured.value == 0.25 and measured.status == "measured"
    assert empty.value is None and empty.status == "not_measurable"
    assert empty.to_dict()["limitation"] == "sin casos"
    assert math.isclose(ratio(1, 3).to_dict()["value"], 0.3333, abs_tol=1e-4)
