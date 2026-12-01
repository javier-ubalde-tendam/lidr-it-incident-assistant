"""Normalización de estados de origen (research R-08; FR-016).

`tickets.source_status` conserva el valor original y `tickets.status` el normalizado
(data-model.md).
"""

import re
import unicodedata

from incident_assistant.domain.enums import TicketStatus

UNKNOWN_STATUS_CODE = "unknown_status"

_SOURCE_VALUES: dict[TicketStatus, tuple[str, ...]] = {
    TicketStatus.NEW: ("new", "nuevo", "1"),
    TicketStatus.IN_PROGRESS: (
        "in progress",
        "in_progress",
        "en curso",
        "active",
        "activo",
        "assigned",
        "asignado",
        "work in progress",
        "2",
    ),
    TicketStatus.ON_HOLD: (
        "on hold",
        "on_hold",
        "en espera",
        "pending",
        "pendiente",
        "awaiting",
        "3",
    ),
    TicketStatus.RESOLVED: ("resolved", "resuelto", "6"),
    TicketStatus.CLOSED: ("closed", "cerrado", "closed complete", "7"),
    TicketStatus.CANCELED: ("canceled", "cancelled", "cancelado", "closed incomplete", "8"),
}

_WHITESPACE = re.compile(r"\s+")


class UnknownStatusError(ValueError):
    """Estado de origen no reconocido. El mensaje no incluye el valor recibido (FR-020)."""

    code = UNKNOWN_STATUS_CODE

    def __init__(self) -> None:
        super().__init__("estado de origen no reconocido")


def _comparable(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _WHITESPACE.sub(" ", without_accents.casefold()).strip()


_STATUS_BY_SOURCE_VALUE: dict[str, TicketStatus] = {
    _comparable(source): status for status, sources in _SOURCE_VALUES.items() for source in sources
}


def normalize_status(source_status: str) -> TicketStatus:
    """Devuelve el estado normalizado o lanza `UnknownStatusError` (`unknown_status`)."""
    try:
        return _STATUS_BY_SOURCE_VALUE[_comparable(source_status)]
    except KeyError:
        raise UnknownStatusError from None
