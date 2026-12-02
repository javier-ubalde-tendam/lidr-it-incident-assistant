"""Vistas de solo lectura de la consulta de tickets (api-rest.md §4; FR-005, FR-006)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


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
class TicketDetail:
    ticket: TicketRecord
    history: list[HistoryEntry]
    history_truncated: bool
    resolutions: list[ResolutionSummary]
    # Los análisis y las decisiones no existen hasta T028/T035: siempre `None` en el incremento 1.
    latest_analysis: None = None
    latest_decision: None = None
