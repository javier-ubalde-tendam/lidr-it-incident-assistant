"""`RetrievalService`: el presupuesto de la consulta llega a cada sentencia SQL (T018; R-05).

Sesión sustituida (prueba unitaria): se comprueba qué sentencias se ejecutan y en qué orden. El
`statement_timeout` real sobre PostgreSQL está cubierto por `test_statement_timeout.py` (T017).
"""

import pytest

from incident_assistant.db.session import StatementBudgetExhausted
from incident_assistant.protection.protector import DataProtector
from incident_assistant.retrieval.models import SearchRequest
from incident_assistant.retrieval.service import RetrievalService
from tests.support.fake_retrieval_session import FakeSession, RecordingEmbeddingProvider

pytestmark = pytest.mark.req("002:FR-043", "002:R-05", "002:R-07")

FakeProvider = RecordingEmbeddingProvider


def service(log: list[str], provider: FakeProvider) -> RetrievalService:
    return RetrievalService(
        session_factory=lambda: FakeSession(log),  # type: ignore[arg-type, return-value]
        provider=provider,  # type: ignore[arg-type]
        protector=DataProtector(),
        default_top_k=5,
        max_top_k=11,
        min_similarity=None,
        excerpt_chars=300,
    )


def test_a_text_search_applies_the_budget_before_its_only_query() -> None:
    log: list[str] = []

    def budget() -> float:
        return 1.5

    service(log, FakeProvider()).search(SearchRequest(text="vpn", top_k=3), statement_budget=budget)

    assert log == ["SET LOCAL statement_timeout = 1500", "query"]


def test_a_ticket_search_applies_the_budget_to_both_of_its_queries() -> None:
    log: list[str] = []
    remaining = iter([2.0, 0.5])

    service(log, FakeProvider()).search(
        SearchRequest(ticket_id=9, top_k=3), statement_budget=lambda: next(remaining)
    )

    assert log == [
        "SET LOCAL statement_timeout = 2000",
        "query",
        "SET LOCAL statement_timeout = 500",
        "query",
    ]


def test_without_a_budget_no_timeout_is_set_and_001_behaviour_is_unchanged() -> None:
    log: list[str] = []

    service(log, FakeProvider()).search(SearchRequest(text="vpn", top_k=3))

    assert log == ["query"]


def test_an_exhausted_budget_prevents_the_query_from_starting() -> None:
    log: list[str] = []

    with pytest.raises(StatementBudgetExhausted):
        service(log, FakeProvider()).search(
            SearchRequest(text="vpn", top_k=3), statement_budget=lambda: 0.0
        )

    assert log == []
