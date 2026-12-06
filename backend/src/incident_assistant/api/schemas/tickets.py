"""Esquemas de la consulta de tickets (contracts/api-rest.md §4)."""

from typing import Literal

from incident_assistant.api.schemas.common import ApiModel, UtcDatetime


class TicketListItemOut(ApiModel):
    id: int
    source_key: str
    external_id: str
    short_description: str
    status: str
    priority: str | None
    category: str | None
    assignment_group: str | None
    opened_at: UtcDatetime | None
    has_analysis: bool


class TicketPageOut(ApiModel):
    items: list[TicketListItemOut]
    page: int
    page_size: int
    total: int


class TicketRecordOut(ApiModel):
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
    opened_at: UtcDatetime | None
    resolved_at: UtcDatetime | None
    closed_at: UtcDatetime | None
    is_search_eligible: bool
    data_protection_applied: bool


class HistoryEntryOut(ApiModel):
    entry_type: str | None
    author: str | None
    entry_at: UtcDatetime
    content: str


class UserRefOut(ApiModel):
    id: int
    display_name: str


class ResolutionOut(ApiModel):
    resolution_id: int
    provenance: Literal["imported", "technician_confirmed"]
    validation_status: Literal["not_validated_by_technician", "technician_confirmed"]
    version_no: int
    solution_text: str
    diagnosis: str | None
    steps_text: str | None
    references_text: str | None
    confirmed_by: UserRefOut | None
    confirmed_at: UtcDatetime | None


class LatestAnalysisOut(ApiModel):
    id: int
    status: str
    requested_at: UtcDatetime
    triage_status: str
    investigation_status: str
    evidence_situation: str | None
    ticket_changed_since_analysis: bool
    changed_parts: list[str]


class TicketDetailOut(ApiModel):
    ticket: TicketRecordOut
    history: list[HistoryEntryOut]
    history_truncated: bool
    resolutions: list[ResolutionOut]
    latest_analysis: LatestAnalysisOut | None = None
    # Las decisiones llegan en T035: siempre `null` en el incremento 2.
    latest_decision: None = None
