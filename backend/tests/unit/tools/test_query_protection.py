"""`query_text` y el texto del ticket se protegen antes del proveedor de embeddings de agentes.

Se ejecuta la cadena real `ToolImplementations` → `RetrievalService` con una sesión sustituida y un
proveedor de embeddings que registra el texto exacto que recibiría el servicio externo (prueba
unitaria, sin red). La protección ocurre antes de la llamada externa, no solo antes de persistir
trazas.
"""

import pytest

from incident_assistant.protection.protector import DataProtector
from incident_assistant.retrieval.service import RetrievalService
from incident_assistant.tools.contracts import SearchSimilarTicketsArgs
from incident_assistant.tools.implementations import ToolContext, ToolImplementations
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRET_VALUES, FICTITIOUS_SECRETS
from tests.support.fake_retrieval_session import FakeSession, RecordingEmbeddingProvider
from tests.support.fake_tool_services import FakeCatalog, FakeTickets

pytestmark = pytest.mark.req("002:FR-027", "SC-010", "002:R-07", "002:R-11", "AC-06")

SENSITIVE = (
    f"Fallo con {FICTITIOUS_PII['email']} {FICTITIOUS_PII['phone']} {FICTITIOUS_PII['iban']} "
    + " ".join(FICTITIOUS_SECRETS.values())
)


def assert_protected(text: str) -> None:
    for value in (*FICTITIOUS_SECRET_VALUES, *FICTITIOUS_PII.values()):
        assert value not in text
    assert "[SECRET:" in text


def rig(description: str = "Texto") -> tuple[ToolImplementations, RecordingEmbeddingProvider]:
    provider = RecordingEmbeddingProvider()
    protector = DataProtector()
    retrieval = RetrievalService(
        session_factory=lambda: FakeSession([], description),  # type: ignore[arg-type, return-value]
        provider=provider,  # type: ignore[arg-type]
        protector=protector,
        default_top_k=5,
        max_top_k=11,
        min_similarity=None,
        excerpt_chars=300,
    )
    implementations = ToolImplementations(
        tickets=FakeTickets(),  # type: ignore[arg-type]
        catalog=FakeCatalog(),  # type: ignore[arg-type]
        retrieval=retrieval,
        protector=protector,
        default_top_k=5,
    )
    return implementations, provider


def context() -> ToolContext:
    return ToolContext(agent="triage", analyzed_ticket_id=100, statement_budget=lambda: 2.0)


def test_the_model_generated_query_text_is_protected_before_the_embedding_call() -> None:
    implementations, provider = rig()

    implementations.run(
        "search_similar_tickets",
        SearchSimilarTicketsArgs(query_source="text", query_text=SENSITIVE, top_k=3),
        context(),
    )

    (sent,) = provider.texts
    assert_protected(sent)
    assert "[EMAIL]" in sent and "[PHONE]" in sent and "[IBAN]" in sent


def test_the_analyzed_ticket_text_is_protected_before_the_embedding_call() -> None:
    implementations, provider = rig(description=SENSITIVE)

    implementations.run(
        "search_similar_tickets",
        SearchSimilarTicketsArgs(query_source="analyzed_ticket", top_k=3),
        context(),
    )

    (sent,) = provider.texts
    assert_protected(sent)


def test_a_query_without_sensitive_data_reaches_the_provider_unchanged() -> None:
    implementations, provider = rig()

    implementations.run(
        "search_similar_tickets",
        SearchSimilarTicketsArgs(query_source="text", query_text="la VPN no conecta", top_k=3),
        context(),
    )

    assert provider.texts == ["la VPN no conecta"]
