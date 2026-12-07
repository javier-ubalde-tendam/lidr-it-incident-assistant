"""Cableado de las dependencias de agentes (T021; sin adelantar el orquestador de T026).

Las factorías son perezosas: inicializar las dependencias no construye clientes ni exige claves ni
abre conexiones externas. Las herramientas de agentes usan su propio `RetrievalService` con el
proveedor de embeddings de agentes (distinto del de importación).
"""

from typing import Any

import openai
import pytest

from incident_assistant.agents.runner import AgentRunner
from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.embeddings.providers.lazy import LazyEmbeddingProvider
from incident_assistant.llm.factory import LazyLLMProvider
from incident_assistant.retrieval.service import RetrievalService
from incident_assistant.tools.contracts import TOOL_MATRIX

pytestmark = pytest.mark.req("002:FR-044", "002:FR-043", "MVP-12", "002:R-05", "002:R-19")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def deps_for(**values: Any) -> Any:
    return build_dependencies(Settings(database_url=DATABASE_URL, **values))  # type: ignore[call-arg]


@pytest.fixture
def no_external_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cualquier construcción de un cliente de OpenAI durante el cableado haría fallar la prueba."""

    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("El cableado no debe construir clientes de OpenAI")

    monkeypatch.setattr(openai.OpenAI, "__init__", forbidden)


def test_the_agent_dependencies_are_wired_lazily_without_any_external_call(
    no_external_clients: None,
) -> None:
    deps = deps_for(openai_api_key="sk-no-real")

    try:
        assert isinstance(deps.llm_provider, LazyLLMProvider)
        assert deps.llm_provider.instantiated is False
        assert isinstance(deps.agent_runner, AgentRunner)
        assert isinstance(deps.agent_retrieval_service, RetrievalService)
        assert [d.name for d in deps.tool_executor.definitions(TOOL_MATRIX["triage"])] == [
            "get_catalog",
            "get_ticket",
            "get_ticket_history",
            "search_similar_tickets",
        ]
    finally:
        deps.close()


def test_the_agent_tools_have_their_own_retrieval_service_and_embedding_provider() -> None:
    deps = deps_for(openai_api_key="sk-no-real")

    try:
        agent, importer = deps.agent_retrieval_service, deps.retrieval_service
        assert agent is not importer
        # Proveedores perezosos distintos: el de agentes no comparte instancia con el de importación
        assert isinstance(agent._provider, LazyEmbeddingProvider)
        assert isinstance(importer._provider, LazyEmbeddingProvider)
        assert agent._provider is not importer._provider
        assert agent._provider.instantiated is False
    finally:
        deps.close()


def test_without_a_language_provider_there_is_no_runner_but_the_tools_remain() -> None:
    deps = deps_for(llm_provider="none")

    try:
        assert deps.llm_provider is None
        assert deps.agent_runner is None
        assert deps.tool_executor is not None
    finally:
        deps.close()


def test_with_embeddings_disabled_the_agent_search_has_no_provider() -> None:
    deps = deps_for(embedding_provider="none")

    try:
        assert deps.agent_retrieval_service._provider is None
    finally:
        deps.close()


def test_an_injected_embedding_provider_replaces_both_for_tests() -> None:
    marker: Any = object()
    deps = build_dependencies(
        Settings(database_url=DATABASE_URL, embedding_provider="none"),  # type: ignore[call-arg]
        embedding_provider=marker,
    )

    try:
        assert deps.agent_retrieval_service._provider is marker
        assert deps.retrieval_service._provider is marker
    finally:
        deps.close()


def test_the_default_top_k_of_the_tool_never_exceeds_the_agent_maximum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # El valor por defecto se deriva de SEARCH_MAX_TOP_K: un AGENT_SEARCH_MAX_TOP_K propagado
    # por Compose desde `.env` no debe alterar esta comprobación.
    monkeypatch.delenv("AGENT_SEARCH_MAX_TOP_K", raising=False)
    deps = deps_for(search_default_top_k=3, search_max_top_k=3)

    try:
        assert deps.settings.agent_search_max_top_k == 2
        assert deps.tool_executor._implementations._default_top_k == 2
    finally:
        deps.close()


def test_the_agent_configuration_comes_from_the_ia_settings_of_i2a() -> None:
    deps = deps_for(
        tool_result_max_chars=1234,
        tool_db_timeout_seconds=2,
        agent_embedding_timeout_seconds=3,
        llm_max_attempts=3,
    )

    try:
        executor, runner = deps.tool_executor, deps.agent_runner
        assert executor._result_max_chars == 1234
        assert executor._db_timeout_seconds == 2
        assert executor._embedding_timeout_seconds == 3
        assert runner._llm_max_attempts == 3
    finally:
        deps.close()
