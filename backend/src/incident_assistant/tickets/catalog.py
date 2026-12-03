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
from incident_assistant.db.session import StatementBudget, apply_statement_budget
from incident_assistant.protection.protector import DataProtector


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
    # Valores retirados por contener secretos o datos personales (`without_sensitive_values`).
    withheld_values: int = 0


def without_sensitive_values(catalog: Catalog, protector: DataProtector | None = None) -> Catalog:
    """Catálogo que puede transmitirse al proveedor de lenguaje (FR-027, R-11).

    Un valor que `DataProtector.anonymize_for_external` modificaría (secreto o dato personal) se
    **retira** de las tres dimensiones: ni se transmite ni se sustituye por su versión enmascarada,
    que haría la etiqueta ambigua o inexistente. No hay alias: el agente propondrá `null` para esa
    dimensión si no queda un valor válido. `sha256` se recalcula con los valores que se usan. Es
    idempotente y devuelve el mismo objeto si no hay nada que retirar, de modo que contexto,
    `get_catalog`, esquema de salida y validación ven siempre el mismo catálogo.
    """
    shield = protector or DataProtector()

    def kept(entries: list[CatalogEntry]) -> list[CatalogEntry]:
        return [e for e in entries if shield.anonymize_for_external(e.value).text == e.value]

    categories, priorities, teams = (
        kept(catalog.categories),
        kept(catalog.priorities),
        kept(catalog.teams),
    )
    withheld = sum(map(len, (catalog.categories, catalog.priorities, catalog.teams))) - sum(
        map(len, (categories, priorities, teams))
    )
    if withheld == 0:
        return catalog
    return Catalog(
        categories,
        priorities,
        teams,
        _fingerprint(categories, priorities, teams),
        catalog.withheld_values + withheld,
    )


class CatalogService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def current(self, *, statement_budget: StatementBudget | None = None) -> Catalog:
        """Catálogo vigente; `statement_budget` (solo agentes) acota sus consultas SQL."""
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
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
