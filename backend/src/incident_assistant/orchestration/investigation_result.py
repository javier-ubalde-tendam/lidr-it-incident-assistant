"""Resultado validado del Investigador que se persiste (`analyses.investigation_result`; FR-021).

Es la salida del modelo **después** de las reglas deterministas: solo con citas a contenido
entregado y coherentes con la base de datos. Las citas a resoluciones llevan la procedencia, el
estado de validación y `source_validation_status` que la aplicación verificó (nunca los que
el modelo
pudiera afirmar), más el origen derivado (`technician_confirmed`, `imported` o
`synthetic_unreviewed`), de modo que una resolución importada o sintética no puede presentarse como
confirmada por un técnico en ningún consumidor del resultado.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from incident_assistant.agents.investigator import PrecedentVerdict
from incident_assistant.resolutions.views import ResolutionOrigin

EvidenceSituation = Literal[
    "relevant_with_resolutions",
    "no_results",
    "insufficient_relevance",
    "relevant_without_resolutions",
    "search_failed",
]
EvidenceLevel = Literal["sufficient", "insufficient"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValidatedTicketCitation(_Strict):
    kind: Literal["ticket"]
    ticket_id: int


class ValidatedResolutionCitation(_Strict):
    kind: Literal["resolution"]
    ticket_id: int
    resolution_id: int
    version_no: int
    provenance: Literal["imported", "technician_confirmed"]
    validation_status: Literal["not_validated_by_technician", "technician_confirmed"]
    source_validation_status: str | None
    origin: ResolutionOrigin


ValidatedCitation = ValidatedTicketCitation | ValidatedResolutionCitation


class ValidatedCause(_Strict):
    description: str
    citations: list[ValidatedCitation] = Field(min_length=1)


class ValidatedStep(_Strict):
    description: str
    citations: list[ValidatedCitation] = Field(min_length=1)
    quoted_reference: str | None


class InvestigationResult(_Strict):
    evidence_situation: EvidenceSituation
    evidence_level: EvidenceLevel
    precedents: list[PrecedentVerdict]
    possible_causes: list[ValidatedCause]
    steps: list[ValidatedStep]
    insufficient_evidence_explanation: str | None
