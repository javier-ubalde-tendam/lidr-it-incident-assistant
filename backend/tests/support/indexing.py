"""Consultas y utilidades de los tests de indexación (bloque E2); todo el contenido es ficticio."""

import json
from typing import Any

from sqlalchemy import Engine, select

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.kb_query import main
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.embeddings.providers.base import (
    EmbeddingProviderRejected,
    EmbeddingProviderUnavailable,
)
from tests.support.builders import seed_confirmed_resolution
from tests.support.importing import rows, scalar

UNAVAILABLE = EmbeddingProviderUnavailable("indisponible")
REJECTED = EmbeddingProviderRejected("rechazado")

LONG_PARAGRAPH = (
    "El usuario informa de que el cliente de correo se cierra de forma inesperada al abrir "
    "adjuntos grandes y el equipo de soporte reinicia el servicio sin resultado. "
)


def long_text(paragraphs: int = 30, label: str = "A") -> str:
    """Texto largo (varios fragmentos) con párrafos distinguibles por `label`."""
    return "\n\n".join(f"{label}{number:02d}. {LONG_PARAGRAPH}" for number in range(paragraphs))


def documents(engine: Engine) -> list[dict[str, Any]]:
    return rows(
        engine,
        "SELECT t.external_id, d.unit_type, d.status, d.chunk_count, d.source_text_hash, "
        "d.embedding_model, d.chunker_version, d.last_error_code "
        "FROM index_documents d JOIN tickets t ON t.id = d.ticket_id "
        "ORDER BY t.external_id, d.unit_type",
    )


def chunks(engine: Engine) -> list[dict[str, Any]]:
    return rows(
        engine,
        "SELECT c.id, t.external_id, c.unit_type, c.chunk_no, c.content, c.embedding_model "
        "FROM index_chunks c JOIN tickets t ON t.id = c.ticket_id "
        "ORDER BY t.external_id, c.unit_type, c.chunk_no",
    )


def chunk_ids(engine: Engine, external_id: str, unit_type: str | None = None) -> list[int]:
    return [
        row["id"]
        for row in chunks(engine)
        if row["external_id"] == external_id and unit_type in (None, row["unit_type"])
    ]


def document_status(engine: Engine, external_id: str, unit_type: str = "description") -> str | None:
    for row in documents(engine):
        if row["external_id"] == external_id and row["unit_type"] == unit_type:
            return str(row["status"])
    return None


def indexed_external_ids(engine: Engine) -> set[str]:
    return {row["external_id"] for row in chunks(engine)}


def ticket_row(engine: Engine, external_id: str) -> dict[str, Any]:
    return rows(
        engine,
        "SELECT id, is_search_eligible, eligibility_changed_at, description, summary "
        "FROM tickets WHERE external_id = :external_id",
        external_id=external_id,
    )[0]


def ticket_count(engine: Engine) -> int:
    return int(scalar(engine, "SELECT count(*) FROM tickets"))


def confirm_resolution(deps: AppDependencies, external_id: str) -> int:
    """Siembra una resolución confirmada por técnico (solo existe como dato de test)."""
    with deps.session_factory.begin() as session:
        ticket = session.execute(
            select(Ticket).where(Ticket.external_id == external_id)
        ).scalar_one()
        seed_confirmed_resolution(session, ticket)
        return int(ticket.id)


def stats_json(deps: AppDependencies, capsys: Any) -> dict[str, Any]:
    capsys.readouterr()
    assert main(["index-stats", "--output", "json"], deps) == 0
    return json.loads(capsys.readouterr().out)  # type: ignore[no-any-return]
