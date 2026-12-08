"""Utilidades de los tests de resoluciones confirmadas (T040–T044); contenido ficticio.

Sin proveedores simulados (CO1): el proveedor «inalcanzable» es un cliente `OpenAI` real cuyo
`base_url` apunta a un puerto local cerrado (fallo de conexión real, sin reintentos ni llamadas a
OpenAI), y el estado de índice «ya indexado» se siembra por SQL como dato, no como proveedor.
"""

import socket
from typing import Any

from openai import OpenAI
from sqlalchemy import Engine, text

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.embeddings.chunker import Chunker
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
from incident_assistant.embeddings.units import build_unit_texts
from incident_assistant.protection.protector import DataProtector
from tests.support.importing import rows

SECRET = "password=Sup3rS3cretValue!"
SECRET_VALUE = "Sup3rS3cretValue"


def closed_port() -> int:
    """Puerto local libre en el momento de la consulta: conectar a él falla de inmediato."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def unreachable_embedding_provider() -> OpenAIEmbeddingProvider:
    """Proveedor de embeddings real contra un puerto cerrado (sin reintentos)."""
    client = OpenAI(
        api_key="sk-no-real", base_url=f"http://127.0.0.1:{closed_port()}/v1", max_retries=0
    )
    return OpenAIEmbeddingProvider(api_key="sk-no-real", client=client, max_retries=0)


def seed_index_state(deps: AppDependencies, ticket_id: int) -> None:
    """Marca como indexadas (por SQL) las unidades actuales del ticket con el modelo configurado.

    Los *hashes* se calculan con el mismo texto protegido que usa `EmbeddingService`, de modo que
    un ticket cuyo texto indexable no cambia no requiere ninguna llamada al proveedor.
    """
    settings = deps.settings
    chunker_version = Chunker(settings.chunk_max_chars, settings.chunk_overlap_chars).version
    with deps.engine.begin() as connection:
        ticket = connection.execute(
            text("SELECT description, summary FROM tickets WHERE id = :id"), {"id": ticket_id}
        ).one()
        for unit in build_unit_texts(
            DataProtector(), description=ticket.description, summary=ticket.summary
        ):
            if unit.text is None:
                continue
            connection.execute(
                text(
                    "INSERT INTO index_documents (ticket_id, unit_type, source_text_hash, status, "
                    "embedding_model, chunker_version, chunk_count, indexed_at) VALUES (:ticket, "
                    ":unit, :hash, 'indexed', :model, :chunker, 1, now()) "
                    "ON CONFLICT (ticket_id, unit_type) DO UPDATE SET "
                    "source_text_hash = EXCLUDED.source_text_hash, status = 'indexed', "
                    "embedding_model = EXCLUDED.embedding_model, "
                    "chunker_version = EXCLUDED.chunker_version, chunk_count = 1, "
                    "indexed_at = now(), last_error_code = NULL"
                ),
                {
                    "ticket": ticket_id,
                    "unit": unit.unit_type,
                    "hash": unit.source_text_hash,
                    "model": deps.embedding_service.model_id,
                    "chunker": chunker_version,
                },
            )


def index_documents(engine: Engine, ticket_id: int) -> list[dict[str, Any]]:
    return rows(
        engine,
        "SELECT unit_type, status, last_error_code FROM index_documents WHERE ticket_id = :id "
        "ORDER BY unit_type",
        id=ticket_id,
    )


def ticket_state(engine: Engine, ticket_id: int) -> dict[str, Any]:
    (row,) = rows(
        engine,
        "SELECT status, source_status, is_search_eligible, source_fingerprint, description, "
        "summary FROM tickets WHERE id = :id",
        id=ticket_id,
    )
    return row


def confirmed_rows(engine: Engine) -> list[dict[str, Any]]:
    """Resoluciones confirmadas y sus versiones, en orden estable (para comparar estados)."""
    return rows(
        engine,
        "SELECT r.id, r.ticket_id, r.provenance, r.validation_status, r.confirmed_by_user_id, "
        "r.confirmed_at, v.id AS version_id, v.version_no, v.is_current, v.solution_text, "
        "v.diagnosis, v.steps_text, v.references_text, v.change_reason, v.created_by_user_id, "
        "v.content_hash, v.created_at, v.superseded_at FROM ticket_resolutions r "
        "JOIN ticket_resolution_versions v ON v.resolution_id = r.id "
        "WHERE r.provenance = 'technician_confirmed' ORDER BY r.id, v.version_no",
    )
