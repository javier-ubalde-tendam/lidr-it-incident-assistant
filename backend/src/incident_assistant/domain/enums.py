"""Enumeraciones del dominio (data-model.md: `tickets.status`)."""

from enum import StrEnum


class TicketStatus(StrEnum):
    """Conjunto cerrado de estados normalizados; coincide con `CHECK status_valid` de `tickets`."""

    NEW = "new"
    IN_PROGRESS = "in_progress"
    ON_HOLD = "on_hold"
    RESOLVED = "resolved"
    CLOSED = "closed"
    CANCELED = "canceled"
