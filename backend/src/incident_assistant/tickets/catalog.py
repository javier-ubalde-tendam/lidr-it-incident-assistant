"""`CatalogService`: catálogo de categorías, prioridades y equipos derivado de los tickets.

Se recalcula en cada consulta (refleja las importaciones posteriores sin pasos manuales). Solo se
recortan los espacios exteriores (`btrim`); vacíos y nulos se excluyen y las variantes de escritura
no se fusionan (research R-12, D-06; FR-018). La misma normalización se usa en los filtros de
consulta.
"""

import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session, sessionmaker

from incident_assistant.db.models.tickets import Ticket


@dataclass(frozen=True)
class CatalogEntry:
    value: str
    ticket_count: int


@dataclass(frozen=True)
class Catalog:
    categories: list[CatalogEntry]
    priorities: list[CatalogEntry]
    teams: list[CatalogEntry]
    sha256: str


class CatalogService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def current(self) -> Catalog:
        with self._session_factory() as session:
            categories = _entries(session, Ticket.category)
            priorities = _entries(session, Ticket.priority)
            teams = _entries(session, Ticket.assignment_group)
        return Catalog(categories, priorities, teams, _fingerprint(categories, priorities, teams))


def _entries(session: Session, column: InstrumentedAttribute[str | None]) -> list[CatalogEntry]:
    trimmed = func.btrim(column)
    statement = (
        select(trimmed.label("value"), func.count().label("ticket_count"))
        .where(trimmed != "")
        .group_by(trimmed)
    )
    entries = [CatalogEntry(row.value, row.ticket_count) for row in session.execute(statement)]
    return sorted(entries, key=lambda entry: entry.value)


def _fingerprint(
    categories: list[CatalogEntry], priorities: list[CatalogEntry], teams: list[CatalogEntry]
) -> str:
    """Huella del conjunto de valores válidos: no cambia si solo varían los recuentos."""
    canonical = json.dumps(
        {
            "categories": [entry.value for entry in categories],
            "priorities": [entry.value for entry in priorities],
            "teams": [entry.value for entry in teams],
        },
        separators=(",", ":"),
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
