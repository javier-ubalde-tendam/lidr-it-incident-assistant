"""`AnalysisDetail`: vista de dominio del resultado de un análisis (T026; contrato §6).

Es lo que devuelve `AnalysisOrchestrator.analyze`: estado global y por etapa, los resultados
**validados** del Triage y del Investigador, las fuentes entregadas con su procedencia (sin
perderla:
`provenance`, `validation_status`, `source_validation_status` y el origen derivado) y las métricas.
La API (T028) lo proyecta a sus esquemas; aquí no hay nada de transporte ni de persistencia.
"""

import json
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

from incident_assistant.resolutions.views import ResolutionOrigin


@dataclass(frozen=True)
class StageDetail:
    status: str  # pending | running | completed | limit_reached | failed | skipped
    reason: str | None = None
    iterations: int = 0
    tool_calls: int = 0
    repair_attempts: int = 0
    model_returned: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: Decimal | None = None


@dataclass(frozen=True)
class SourceDetail:
    source_kind: str  # precedent | resolution
    ticket_id: int
    delivered_to: tuple[str, ...]
    delivered_truncated: bool
    cited: bool
    relevance: str | None = None  # solo antecedentes
    # Solo resoluciones: versión exacta y procedencia tal como se entregó y se verificó.
    resolution_id: int | None = None
    version_no: int | None = None
    provenance: str | None = None
    validation_status: str | None = None
    source_validation_status: str | None = None
    origin: ResolutionOrigin | None = None
    # Solo antecedentes
    similarity: float | None = None
    matched_unit_type: str | None = None
    excerpt: str | None = None
    historical_team: str | None = None
    historical_category: str | None = None
    historical_priority: str | None = None


@dataclass(frozen=True)
class AnalysisDetail:
    analysis_id: int
    ticket_id: int
    status: str  # completed | partially_completed | limit_reached | failed
    status_reason: str | None
    ticket_fingerprint: str
    history_fingerprint: str
    catalog_sha256: str | None
    triage: StageDetail
    triage_result: dict[str, Any] | None
    has_valid_team_proposal: bool
    investigation: StageDetail
    investigation_result: dict[str, Any] | None
    evidence_situation: str | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal | None
    duration_ms: int
    sources: list[SourceDetail] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Representación JSON (decimales como texto, tuplas como listas) para fijarla en tests."""
        encoded: dict[str, Any] = json.loads(json.dumps(asdict(self), default=_encode))
        return encoded


def _encode(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Valor no serializable: {type(value).__name__}")
