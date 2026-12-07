"""Vistas de solo lectura de la consulta de tickets (api-rest.md §4; FR-005, FR-006)."""

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from incident_assistant.approvals.views import DecisionView


@dataclass(frozen=True)
class TicketListItem:
    id: int
    source_key: str
    external_id: str
    short_description: str
    status: str
    priority: str | None
    category: str | None
    assignment_group: str | None
    opened_at: datetime | None
    has_analysis: bool


@dataclass(frozen=True)
class TicketPage:
    items: list[TicketListItem]
    page: int
    page_size: int
    total: int


@dataclass(frozen=True)
class TicketRecord:
    id: int
    source_key: str
    external_id: str
    short_description: str
    description: str
    summary: str | None
    source_status: str
    status: str
    category: str | None
    priority: str | None
    assignment_group: str | None
    opened_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    is_search_eligible: bool
    data_protection_applied: bool


@dataclass(frozen=True)
class HistoryEntry:
    entry_type: str | None
    author: str | None
    entry_at: datetime
    content: str


@dataclass(frozen=True)
class UserRef:
    id: int
    display_name: str


@dataclass(frozen=True)
class TicketSnapshot:
    """Ticket analizado para el contexto y las herramientas de los agentes (D-12).

    No tiene `category`, `priority` ni `assignment_group`: las etiquetas actuales del ticket no
    llegan nunca a un agente, y la consulta que lo construye tampoco las lee.
    """

    id: int
    source_key: str
    short_description: str
    description: str
    summary: str | None
    status: str
    opened_at: datetime | None


@dataclass(frozen=True)
class HistoricalLabels:
    """Asignación histórica normalizada (`btrim`; vacío ⇒ `None`) de un ticket antecedente."""

    ticket_id: int
    status: str
    category: str | None
    priority: str | None
    assignment_group: str | None


@dataclass(frozen=True)
class HistoricalTicket:
    """Ticket antecedente completo, con su asignación histórica normalizada."""

    id: int
    source_key: str
    short_description: str
    description: str
    summary: str | None
    status: str
    category: str | None
    priority: str | None
    assignment_group: str | None
    opened_at: datetime | None
    resolved_at: datetime | None


@dataclass(frozen=True)
class HistoryPage:
    """Últimas entradas del historial (más recientes primero) y el total existente."""

    entries: list[HistoryEntry]
    total: int


@dataclass(frozen=True)
class ResolutionSummary:
    resolution_id: int
    provenance: Literal["imported", "technician_confirmed"]
    validation_status: Literal["not_validated_by_technician", "technician_confirmed"]
    version_no: int
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    confirmed_by: UserRef | None
    confirmed_at: datetime | None


@dataclass(frozen=True)
class LatestAnalysis:
    """Resumen del análisis más reciente del ticket (api-rest §4)."""

    id: int
    status: str
    requested_at: datetime
    triage_status: str
    investigation_status: str
    evidence_situation: str | None
    ticket_changed_since_analysis: bool
    changed_parts: list[str]


@dataclass(frozen=True)
class TicketDetail:
    ticket: TicketRecord
    history: list[HistoryEntry]
    history_truncated: bool
    resolutions: list[ResolutionSummary]
    latest_analysis: LatestAnalysis | None = None
    latest_decision: DecisionView | None = None
