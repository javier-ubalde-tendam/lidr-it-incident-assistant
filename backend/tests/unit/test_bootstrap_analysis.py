"""Cableado del análisis (T026): repositorio, validación de evidencias y orquestador.

Perezoso como el de agentes: no construye clientes de OpenAI ni abre conexiones. Sin proveedor de
lenguaje no hay orquestador (la API responderá `503 llm_not_configured`, T028). El repositorio
caduca un `running` pasado el plazo global más el margen (R-05) y la validación del Investigador
y la herramienta de resoluciones usan el mismo `ResolutionService`.
"""

from typing import Any

import openai
import pytest

from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.orchestration.orchestrator import AnalysisOrchestrator
from incident_assistant.orchestration.repository import AnalysisRepository

pytestmark = pytest.mark.req("002:FR-008", "002:FR-012", "002:R-05", "MVP-12")

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"


def deps_for(**values: Any) -> Any:
    return build_dependencies(Settings(database_url=DATABASE_URL, **values))  # type: ignore[call-arg]


@pytest.fixture
def no_external_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_: object, **__: object) -> None:
        raise AssertionError("El cableado no debe construir clientes de OpenAI")

    monkeypatch.setattr(openai.OpenAI, "__init__", forbidden)


def test_the_orchestrator_is_wired_with_the_shared_services_and_no_external_call(
    no_external_clients: None,
) -> None:
    deps = deps_for(openai_api_key="sk-no-real")

    try:
        orchestrator = deps.analysis_orchestrator
        assert isinstance(orchestrator, AnalysisOrchestrator)
        assert orchestrator._store is deps.analysis_repository
        assert orchestrator._audit is deps.audit_repository
        assert orchestrator._runner is deps.agent_runner
        assert orchestrator._validation is deps.validation_service
        assert orchestrator._context is deps.context_service
        assert deps.llm_provider.instantiated is False
    finally:
        deps.close()


def test_the_investigation_validation_and_the_resolutions_tool_use_the_resolution_service() -> None:
    deps = deps_for()

    try:
        assert deps.validation_service._investigation._resolutions is deps.resolution_service
        assert deps.tool_executor._implementations._resolutions is deps.resolution_service
    finally:
        deps.close()


def test_without_a_language_provider_there_is_no_orchestrator() -> None:
    deps = deps_for(llm_provider="none")

    try:
        assert deps.analysis_orchestrator is None
        assert isinstance(deps.analysis_repository, AnalysisRepository)
    finally:
        deps.close()


def test_a_running_analysis_goes_stale_after_the_global_deadline_plus_the_grace_margin() -> None:
    deps = deps_for(analysis_timeout_seconds=100, analysis_stale_grace_seconds=20)

    try:
        assert deps.analysis_repository._stale_after_seconds == 120
    finally:
        deps.close()


def test_the_orchestrator_captures_the_configuration_of_each_agent() -> None:
    deps = deps_for(openai_api_key="sk-no-real", investigator_llm_model="otro-modelo")

    try:
        snapshot = deps.analysis_orchestrator._config_snapshot
        assert snapshot["investigator"]["model"] == "otro-modelo"
        assert snapshot["triage"]["model"] == "gpt-6-luna"
        assert snapshot["embedding_model"] == "openai:text-embedding-3-small@1536"
    finally:
        deps.close()
