"""Datos humanos sintéticos y su estado, para comprobar que la importación no los toca (FR-022).

Las resoluciones `technician_confirmed` y las decisiones solo existen aquí como datos de prueba:
las tablas reales de decisiones y análisis pertenecen a features posteriores (data-model.md §5).
"""

from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from incident_assistant.db.models.tickets import Ticket
from tests.support.builders import insert_decision, seed_confirmed_resolution
from tests.support.importing import rows

CONFIRMED_TEXT = "Solución definitiva redactada por el técnico"


def confirmed_text(external_id: str) -> str:
    return f"{CONFIRMED_TEXT} {external_id}"


def seed_human_data(engine: Engine) -> None:
    """Resolución confirmada y decisión humana para cada ticket almacenado."""
    with Session(engine) as session:
        for number, ticket in enumerate(session.query(Ticket).order_by(Ticket.id), start=1):
            seed_confirmed_resolution(
                session,
                ticket,
                solution_text=confirmed_text(ticket.external_id),
                confirmed_by_user_id=number,
            )
            insert_decision(session, ticket.id, decision=f"decisión sobre {ticket.external_id}")
        session.commit()


def human_state(engine: Engine) -> dict[str, list[dict[str, Any]]]:
    return {
        "confirmed": rows(
            engine,
            "SELECT * FROM ticket_resolutions WHERE provenance = 'technician_confirmed' "
            "ORDER BY id",
        ),
        "confirmed_versions": rows(
            engine,
            "SELECT v.* FROM ticket_resolution_versions v JOIN ticket_resolutions r "
            "ON r.id = v.resolution_id WHERE r.provenance = 'technician_confirmed' ORDER BY v.id",
        ),
        "decisions": rows(engine, "SELECT * FROM synthetic_decisions ORDER BY id"),
    }
