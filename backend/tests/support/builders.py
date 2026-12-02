"""Builders de datos para tests: lotes JSON/CSV equivalentes, tickets en cada estado, PII y
secretos **ficticios**, siembra de resoluciones confirmadas y tabla sintética de decisiones."""

import csv
import hashlib
import io
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from incident_assistant.db.models.resolutions import (
    PROVENANCE_IMPORTED,
    PROVENANCE_TECHNICIAN_CONFIRMED,
    VALIDATION_NOT_VALIDATED,
    VALIDATION_TECHNICIAN_CONFIRMED,
    TicketResolution,
    TicketResolutionVersion,
)
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.db.models.users import User

DEFAULT_SOURCE_SYSTEM = "servicenow-demo"
SEED_PASSWORD_HASH = "scrypt$131072$8$1$c2FsdC1wcnVlYmFz$aGFzaC1maWN0aWNpby1kZS1wcnVlYmFz"

# Estado de origen → estado normalizado esperado (research R-08).
SOURCE_STATUSES: dict[str, str] = {
    "New": "new",
    "In Progress": "in_progress",
    "On Hold": "on_hold",
    "Resolved": "resolved",
    "Closed": "closed",
    "Canceled": "canceled",
}

# Todos los valores son inventados (dominios y cuentas reservados o de ejemplo público).
FICTITIOUS_SECRETS: dict[str, str] = {
    "password": "contraseña: Hunter2-ficticia-0001",
    "api_key": "api_key=sk-ficticia-0000000000000000000000",
    "bearer": "Authorization: Bearer ficticio.token.0000000000000000",
    "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmaWN0aWNpbyJ9.ZmljdGljaW8tc2lnbmF0dXJl",
    "private_key": (
        "-----BEGIN PRIVATE KEY-----\n"
        "RklDVElDSU8tMDAwMC1OTy1FUy1VTkEtQ0xBVkU=\n"
        "-----END PRIVATE KEY-----"
    ),
    "connection_string": "postgresql://usuario:clave-ficticia@host.invalid:5432/base",
}
FICTITIOUS_PII: dict[str, str] = {
    "email": "ana.prueba@example.invalid",
    "phone": "+34 600 000 000",
    "national_id": "12345678Z",
    "iban": "ES91 2100 0418 4502 0005 1332",
    "card": "4111 1111 1111 1111",
}
# Fragmentos de FICTITIOUS_SECRETS que no deben persistirse, mostrarse ni registrarse nunca.
FICTITIOUS_SECRET_VALUES: tuple[str, ...] = (
    "Hunter2-ficticia-0001",
    "sk-ficticia-0000000000000000000000",
    "ficticio.token.0000000000000000",
    FICTITIOUS_SECRETS["jwt"],
    "RklDVElDSU8tMDAwMC1OTy1FUy1VTkEtQ0xBVkU=",
    "usuario:clave-ficticia",
)


def ticket_with_sensitive_data(external_id: str = "INC9000001") -> dict[str, Any]:
    secrets = "\n".join(FICTITIOUS_SECRETS.values())
    pii = " ".join(FICTITIOUS_PII.values())
    return build_ticket(
        external_id,
        description=f"El usuario no accede. Datos aportados: {pii}\nCredenciales: {secrets}",
    )


def build_history_entry(
    external_id: str | None = "J-1",
    *,
    content: str = "Se solicita captura del error.",
    **fields: Any,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "external_id": external_id,
        "entry_at": "2025-03-01T08:20:00Z",
        "author": "Agente SD",
        "entry_type": "comment",
        "content": content,
    }
    return entry | fields


def build_resolution(
    external_id: str | None = "RES-1", *, solution: str = "Reiniciar el servicio.", **fields: Any
) -> dict[str, Any]:
    resolution: dict[str, Any] = {
        "external_id": external_id,
        "solution": solution,
        "diagnosis": "Servicio bloqueado",
        "notes": None,
        "resolved_at": "2025-03-02T09:00:00Z",
        "resolved_by": "Service Desk L2",
        "source_validation_status": "approved",
    }
    return resolution | fields


def build_ticket(
    external_id: str = "INC0000001",
    *,
    status: str = "Resolved",
    history: list[dict[str, Any]] | None = None,
    resolutions: list[dict[str, Any]] | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Ticket en la forma del lote JSON (batch-file-format.md)."""
    ticket: dict[str, Any] = {
        "external_id": external_id,
        "short_description": f"Incidencia {external_id}",
        "description": f"Descripción detallada de la incidencia {external_id}.",
        "summary": None,
        "status": status,
        "category": "Software",
        "priority": "3 - Moderate",
        "assignment_group": "Service Desk L2",
        "opened_at": "2025-03-01 08:15:00",
        "resolved_at": None,
        "closed_at": None,
        "history": history if history is not None else [],
        "resolutions": resolutions if resolutions is not None else [],
    }
    return ticket | fields


def tickets_in_every_status(prefix: str = "INC") -> list[dict[str, Any]]:
    """Un ticket por estado normalizado; «reabierto» es `in_progress` tras haber estado resuelto."""
    return [
        build_ticket(f"{prefix}{index:07d}", status=source_status)
        for index, source_status in enumerate(SOURCE_STATUSES, start=1)
    ]


@dataclass(frozen=True)
class EligibilityCase:
    normalized_status: str
    has_confirmed_resolution: bool
    ticket: dict[str, Any]


def eligibility_cases() -> list[EligibilityCase]:
    """Cada estado con y sin resolución confirmada por técnico (FR-024)."""
    cases = []
    for source_status, normalized in SOURCE_STATUSES.items():
        for confirmed in (False, True):
            suffix = "confirmed" if confirmed else "plain"
            ticket = build_ticket(f"ELIG-{normalized}-{suffix}", status=source_status)
            cases.append(EligibilityCase(normalized, confirmed, ticket))
    return cases


def json_batch(
    tickets: list[dict[str, Any]], source_system: str | None = DEFAULT_SOURCE_SYSTEM
) -> dict[str, Any]:
    batch: dict[str, Any] = {"schema_version": "1.0"}
    if source_system is not None:
        batch["source_system"] = source_system
    batch["tickets"] = tickets
    return batch


TICKET_COLUMNS = (
    "source_system",
    "external_id",
    "short_description",
    "description",
    "summary",
    "status",
    "category",
    "priority",
    "assignment_group",
    "opened_at",
    "resolved_at",
    "closed_at",
)
HISTORY_COLUMNS = (
    "source_system",
    "ticket_external_id",
    "external_id",
    "entry_at",
    "author",
    "entry_type",
    "content",
)
RESOLUTION_COLUMNS = (
    "source_system",
    "ticket_external_id",
    "external_id",
    "solution",
    "diagnosis",
    "notes",
    "resolved_at",
    "resolved_by",
    "source_validation_status",
)


@dataclass(frozen=True)
class CsvBatch:
    tickets: str
    history: str
    resolutions: str

    def write(self, directory: Path) -> tuple[Path, Path, Path]:
        paths = (
            directory / "tickets.csv",
            directory / "history.csv",
            directory / "resolutions.csv",
        )
        for path, content in zip(
            paths, (self.tickets, self.history, self.resolutions), strict=True
        ):
            path.write_text(content, encoding="utf-8", newline="")
        return paths


def _csv(columns: tuple[str, ...], rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {column: "" if row.get(column) is None else row[column] for column in columns}
        )
    return buffer.getvalue()


def csv_batch(
    tickets: list[dict[str, Any]], source_system: str | None = DEFAULT_SOURCE_SYSTEM
) -> CsvBatch:
    """Lote CSV lógicamente equivalente al `json_batch` de los mismos tickets."""
    ticket_rows, history_rows, resolution_rows = [], [], []
    for ticket in tickets:
        ticket_rows.append({"source_system": source_system} | ticket)
        for entry in ticket.get("history", []):
            history_rows.append(
                {"source_system": source_system, "ticket_external_id": ticket["external_id"]}
                | entry
            )
        for resolution in ticket.get("resolutions", []):
            resolution_rows.append(
                {"source_system": source_system, "ticket_external_id": ticket["external_id"]}
                | resolution
            )
    return CsvBatch(
        tickets=_csv(TICKET_COLUMNS, ticket_rows),
        history=_csv(HISTORY_COLUMNS, history_rows),
        resolutions=_csv(RESOLUTION_COLUMNS, resolution_rows),
    )


# --- Siembra en la BD de pruebas -------------------------------------------------------------


def _fingerprint(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def seed_ticket(
    session: Session,
    external_id: str = "INC0000001",
    *,
    source_system: str = DEFAULT_SOURCE_SYSTEM,
    status: str = "resolved",
    **fields: Any,
) -> Ticket:
    values: dict[str, Any] = {
        "source_system": source_system,
        "external_id": external_id,
        "short_description": f"Incidencia {external_id}",
        "description": f"Descripción detallada de la incidencia {external_id}.",
        "source_status": status,
        "status": status,
        "source_fingerprint": _fingerprint(source_system, external_id),
    }
    ticket = Ticket(**(values | fields))
    session.add(ticket)
    session.flush()
    return ticket


def seed_user(
    session: Session, username: str = "tecnico.demo", *, display_name: str = "Técnico de pruebas"
) -> User:
    """Usuario activo con un *hash* ficticio (la autenticación real llega en T007)."""
    user = User(username=username, display_name=display_name, password_hash=SEED_PASSWORD_HASH)
    session.add(user)
    session.flush()
    return user


def ensure_user(session: Session, user_id: int) -> User:
    """Crea o reutiliza el usuario con ese id, para fijar `confirmed_by_user_id` conocido."""
    existing = session.get(User, user_id)
    if existing is not None:
        return existing
    session.execute(
        text(
            "INSERT INTO users (id, username, display_name, password_hash) "
            "OVERRIDING SYSTEM VALUE VALUES (:id, :username, :display_name, :password_hash)"
        ),
        {
            "id": user_id,
            "username": f"tecnico.{user_id}",
            "display_name": f"Técnico {user_id}",
            "password_hash": SEED_PASSWORD_HASH,
        },
    )
    session.execute(
        text("SELECT setval(pg_get_serial_sequence('users', 'id'), (SELECT max(id) FROM users))")
    )
    return session.get_one(User, user_id)


def seed_imported_resolution(
    session: Session,
    ticket: Ticket,
    *,
    external_id: str | None = "RES-1",
    source_ordinal: int | None = None,
    solution_text: str = "Reiniciar el servicio.",
) -> TicketResolution:
    resolution = TicketResolution(
        ticket_id=ticket.id,
        provenance=PROVENANCE_IMPORTED,
        validation_status=VALIDATION_NOT_VALIDATED,
        source_system=ticket.source_system,
        external_id=external_id,
        source_ordinal=source_ordinal,
    )
    session.add(resolution)
    session.flush()
    _add_current_version(session, resolution, solution_text)
    return resolution


def seed_confirmed_resolution(
    session: Session,
    ticket: Ticket,
    *,
    solution_text: str = "Solución confirmada por el técnico.",
    confirmed_by_user_id: int = 1,
) -> TicketResolution:
    """Resolución `technician_confirmed`: en esta feature solo existe como dato de prueba."""
    ensure_user(session, confirmed_by_user_id)
    resolution = TicketResolution(
        ticket_id=ticket.id,
        provenance=PROVENANCE_TECHNICIAN_CONFIRMED,
        validation_status=VALIDATION_TECHNICIAN_CONFIRMED,
        confirmed_by_user_id=confirmed_by_user_id,
        confirmed_at=datetime.now(UTC),
    )
    session.add(resolution)
    session.flush()
    _add_current_version(session, resolution, solution_text)
    return resolution


def _add_current_version(
    session: Session, resolution: TicketResolution, solution_text: str
) -> TicketResolutionVersion:
    version = TicketResolutionVersion(
        resolution_id=resolution.id,
        version_no=1,
        solution_text=solution_text,
        content_hash=_fingerprint(solution_text),
        is_current=True,
    )
    session.add(version)
    session.flush()
    return version


@contextmanager
def synthetic_decisions_table(engine: Engine) -> Iterator[str]:
    """Tabla sintética de «decisiones humanas» con FK a `tickets`, solo en la BD de test (P-07)."""
    name = "synthetic_decisions"
    with engine.begin() as connection:
        connection.execute(
            text(
                f"CREATE TABLE {name} ("
                "id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, "
                "ticket_id BIGINT NOT NULL REFERENCES tickets (id) ON DELETE RESTRICT, "
                "decision TEXT NOT NULL, "
                "decided_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
        )
    try:
        yield name
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"DROP TABLE IF EXISTS {name}"))


def insert_decision(session: Session, ticket_id: int, decision: str = "approved") -> None:
    session.execute(
        text(
            "INSERT INTO synthetic_decisions (ticket_id, decision) VALUES (:ticket_id, :decision)"
        ),
        {"ticket_id": ticket_id, "decision": decision},
    )
