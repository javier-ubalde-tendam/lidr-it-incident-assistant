"""Arnés compartido de pruebas unitarias del `ToolExecutor` y del `AgentRunner` (T019, T021).

Ensambla el executor real con servicios de lectura sustituidos, un `EvidenceRegistry` real, un
destino de auditoría en memoria y un reloj simulado. Solo para pruebas unitarias.
"""

import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from incident_assistant.llm.base import ToolCallRequest
from incident_assistant.orchestration.audit import ToolCallTrace
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.evidence_registry import EvidenceRegistry
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.protection.protector import DataProtector
from incident_assistant.tools.contracts import build_tool_specs
from incident_assistant.tools.executor import ToolExecutor, ToolResultEnvelope
from incident_assistant.tools.implementations import ToolImplementations
from tests.support.fake_tool_services import (
    FakeCatalog,
    FakeResolutions,
    FakeRetrieval,
    FakeTickets,
)

ANALYZED = 100
RESULT_MAX_CHARS = 6000


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass
class RecordingAudit:
    records: list[tuple[int, uuid.UUID, str, ToolCallTrace]] = field(default_factory=list)
    error: Exception | None = None

    def record_tool_call(
        self, analysis_id: int, execution_token: uuid.UUID, agent: str, trace: ToolCallTrace
    ) -> None:
        if self.error is not None:
            raise self.error
        self.records.append((analysis_id, execution_token, agent, trace))

    @property
    def traces(self) -> list[ToolCallTrace]:
        return [record[3] for record in self.records]


@dataclass
class Harness:
    tickets: FakeTickets = field(default_factory=FakeTickets)
    catalog: FakeCatalog = field(default_factory=FakeCatalog)
    retrieval: FakeRetrieval = field(default_factory=FakeRetrieval)
    resolutions: FakeResolutions = field(default_factory=FakeResolutions)
    audit: RecordingAudit = field(default_factory=RecordingAudit)
    clock: Clock = field(default_factory=Clock)

    def __post_init__(self) -> None:
        self.token = uuid.uuid4()
        self.registry = EvidenceRegistry(ANALYZED)
        self.run = AnalysisRun(
            analysis_id=7,
            ticket_id=ANALYZED,
            execution_token=self.token,
            registry=self.registry,
            audit=self.audit,
        )
        self.run.start_stage("triage", max_tool_calls=4)
        self.run.start_stage("investigator", max_tool_calls=8)
        self.deadline = Deadline.start(120, clock=self.clock).stage(45)
        self.executor = ToolExecutor(
            implementations=ToolImplementations(
                tickets=self.tickets,  # type: ignore[arg-type]
                catalog=self.catalog,  # type: ignore[arg-type]
                retrieval=self.retrieval,  # type: ignore[arg-type]
                resolutions=self.resolutions,  # type: ignore[arg-type]
                protector=DataProtector(),
                default_top_k=5,
            ),
            specs=build_tool_specs(agent_search_max_top_k=10),
            protector=DataProtector(),
            result_max_chars=RESULT_MAX_CHARS,
            db_timeout_seconds=5.0,
            embedding_timeout_seconds=10.0,
        )

    def call(
        self,
        name: str,
        arguments: dict[str, Any] | str | None = None,
        *,
        agent: str = "triage",
        call_id: str = "call-1",
    ) -> ToolResultEnvelope:
        raw = arguments if isinstance(arguments, str) else json.dumps(arguments or {})
        return self.executor.execute(
            agent, ToolCallRequest(call_id, name, raw), self.run, self.deadline
        )

    def search(self, *, agent: str = "triage", top_k: int = 5) -> ToolResultEnvelope:
        return self.call(
            "search_similar_tickets",
            {"query_source": "analyzed_ticket", "query_text": None, "top_k": top_k},
            agent=agent,
        )

    def resolutions_of(self, ticket_id: int, *, agent: str = "investigator") -> ToolResultEnvelope:
        return self.call("get_ticket_resolutions", {"ticket_id": ticket_id}, agent=agent)
