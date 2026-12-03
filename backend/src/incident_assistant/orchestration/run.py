"""Estado en memoria de una ejecución de análisis compartido por los agentes y el `ToolExecutor`.

Agrupa lo que identifica la ejecución (análisis, ticket analizado y `execution_token`), el
`EvidenceRegistry` y el destino de auditoría, y lleva los contadores de llamadas por etapa:
`calls` cuenta **toda** invocación (aceptada o rechazada) y `executed` solo las ejecutadas (FR-013).
La persistencia del análisis y de las etapas corresponde al orquestador (T026).
"""

import uuid
from dataclasses import dataclass, field

from incident_assistant.orchestration.audit import AuditSink
from incident_assistant.orchestration.evidence_registry import EvidenceRegistry


@dataclass
class StageCounters:
    max_tool_calls: int
    calls: int = 0
    executed: int = 0


@dataclass
class AnalysisRun:
    analysis_id: int
    ticket_id: int
    execution_token: uuid.UUID
    registry: EvidenceRegistry
    audit: AuditSink
    _stages: dict[str, StageCounters] = field(default_factory=dict)

    def start_stage(self, agent: str, *, max_tool_calls: int) -> StageCounters:
        """Inicia (o reinicia) los contadores de la etapa del agente."""
        counters = StageCounters(max_tool_calls=max_tool_calls)
        self._stages[agent] = counters
        return counters

    def stage(self, agent: str) -> StageCounters:
        try:
            return self._stages[agent]
        except KeyError:
            raise RuntimeError("La etapa no se ha iniciado.") from None
