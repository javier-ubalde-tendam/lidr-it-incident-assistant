"""Orquestador de análisis ensamblado con piezas reales y servicios y modelo simulados (T026, T027).

Todo es real salvo los límites de E/S: `FakeLLMProvider` guionizado, servicios de lectura
sustituidos (`FakeTickets`, `FakeCatalog`, `FakeRetrieval`, `FakeResolutions`) y el almacén en
memoria. Sin red ni base de datos; solo pruebas unitarias. No acredita el funcionamiento de los
agentes reales (FR-046, FR-047).
"""

from collections.abc import Iterable
from typing import Any

from incident_assistant.agents.runner import AgentRunner
from incident_assistant.config import Settings
from incident_assistant.orchestration.context import ContextService
from incident_assistant.orchestration.detail import AnalysisDetail
from incident_assistant.orchestration.orchestrator import AnalysisOrchestrator
from incident_assistant.orchestration.validation import ValidationService
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.catalog import CatalogEntry
from incident_assistant.tickets.views import UserRef
from incident_assistant.tools.contracts import build_tool_specs
from incident_assistant.tools.executor import ToolExecutor
from incident_assistant.tools.implementations import ToolImplementations
from tests.support.fake_llm_provider import FakeLLMProvider, Step
from tests.support.fake_tool_services import (
    FakeCatalog,
    FakeResolutions,
    FakeRetrieval,
    FakeTickets,
    resolution_view,
    similar,
)
from tests.support.memory_analysis_store import MemoryAnalysisStore
from tests.support.tool_harness import ANALYZED, Clock

DATABASE_URL = "postgresql+psycopg://u:p@localhost:5432/db"
USER = UserRef(id=1, display_name="Técnico de pruebas")


class OrchestratorRig:
    def __init__(
        self,
        script: Iterable[Step],
        *,
        teams: tuple[str, ...] = ("Network Support",),
        llm_max_attempts: int = 2,
        tickets: FakeTickets | None = None,
        **settings: Any,
    ) -> None:
        self.clock = Clock()
        self.tickets = tickets if tickets is not None else FakeTickets()
        self.catalog = FakeCatalog(
            priorities=[CatalogEntry("2 - High", 3)],
            teams=[CatalogEntry(team, 1) for team in teams],
        )
        self.retrieval = FakeRetrieval(results=[similar(11), similar(12)])
        self.resolutions = FakeResolutions(by_ticket={11: [resolution_view(5)]})
        self.store = MemoryAnalysisStore()
        self.provider = FakeLLMProvider(script, tick=self.clock.advance)
        self.settings = Settings(database_url=DATABASE_URL, **settings)  # type: ignore[call-arg]
        protector = DataProtector()
        executor = ToolExecutor(
            implementations=ToolImplementations(
                tickets=self.tickets,  # type: ignore[arg-type]
                catalog=self.catalog,  # type: ignore[arg-type]
                retrieval=self.retrieval,  # type: ignore[arg-type]
                resolutions=self.resolutions,  # type: ignore[arg-type]
                protector=protector,
                default_top_k=5,
            ),
            specs=build_tool_specs(agent_search_max_top_k=self.settings.agent_search_max_top_k),
            protector=protector,
            result_max_chars=self.settings.tool_result_max_chars,
            db_timeout_seconds=self.settings.tool_db_timeout_seconds,
            embedding_timeout_seconds=self.settings.agent_embedding_timeout_seconds,
        )
        runner = AgentRunner(
            self.provider,
            executor,
            protector=protector,
            llm_timeout_seconds=self.settings.llm_timeout_seconds,
            llm_max_attempts=llm_max_attempts,
            pricing={},
        )
        self.orchestrator = AnalysisOrchestrator(
            settings=self.settings,
            store=self.store,
            audit=self.store,
            tickets=self.tickets,  # type: ignore[arg-type]
            catalog=self.catalog,  # type: ignore[arg-type]
            context=ContextService(protector),
            runner=runner,
            validation=ValidationService(self.resolutions),  # type: ignore[arg-type]
            protector=protector,
            app_version="0.0.0-test",
            embedding_model="fake-embedding",
            monotonic=self.clock,
        )

    def analyze(self, ticket_id: int = ANALYZED) -> AnalysisDetail:
        return self.orchestrator.analyze(ticket_id, USER)
