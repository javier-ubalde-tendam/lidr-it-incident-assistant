"""Política de elegibilidad para la indexación RAG (FR-024; regla aprobada en Clarify)."""

from incident_assistant.domain.enums import TicketStatus

_FINISHED_STATUSES = frozenset({TicketStatus.RESOLVED, TicketStatus.CLOSED})


class EligibilityPolicy:
    """Un ticket es antecedente elegible si (resuelto|cerrado ∧ descripción no vacía) o tiene una
    resolución confirmada por técnico. `canceled` nunca lo es por la vía del estado; disponer de una
    resolución importada no es requisito."""

    def is_eligible(
        self,
        *,
        status: TicketStatus,
        description: str,
        has_technician_confirmed_resolution: bool,
    ) -> bool:
        finished_with_description = status in _FINISHED_STATUSES and bool(description.strip())
        return finished_with_description or has_technician_confirmed_resolution
