"""Repositorio del índice: `index_documents` e `index_chunks` (data-model.md §2.5–§2.6; FR-030).

Todas las operaciones reciben la sesión del llamador, de modo que la invalidación de la aplicación
del lote comparte transacción con la actualización del ticket y la sustitución de los chunks de una
unidad (borrado + inserción + estado `indexed`) es atómica. No contiene lógica de decisión: eso es
de `planning.py`.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, delete, distinct, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from incident_assistant.db.models.index import (
    INDEX_DOCUMENT_STATUSES,
    INDEX_UNIT_TYPES,
    IndexChunk,
    IndexDocument,
)
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.embeddings.models import IndexStats, StoredUnit, UnitAction, UnitPlan
from incident_assistant.embeddings.units import UNIT_DESCRIPTION, UNIT_SUMMARY, text_hash

DOCUMENT_IDENTITY_CONSTRAINT = "uq_index_documents_ticket_id_unit_type"
STATUS_PENDING = "pending"
STATUS_INDEXED = "indexed"
STATUS_FAILED = "failed"
STATUS_EMPTY = "empty"


@dataclass(frozen=True)
class TicketText:
    id: int
    source_key: str
    description: str
    summary: str | None
    eligible: bool


class IndexRepository:
    # --- Lectura -----------------------------------------------------------------------------

    def load_tickets(self, session: Session, ticket_ids: Collection[int]) -> list[TicketText]:
        statement = (
            select(
                Ticket.id,
                Ticket.source_system,
                Ticket.external_id,
                Ticket.description,
                Ticket.summary,
                Ticket.is_search_eligible,
            )
            .where(Ticket.id.in_(list(ticket_ids)))
            .order_by(Ticket.id)
        )
        return [
            TicketText(row.id, f"{row.source_system}:{row.external_id}", *row[3:])
            for row in session.execute(statement)
        ]

    def load_units(
        self, session: Session, ticket_ids: Collection[int]
    ) -> dict[int, dict[str, StoredUnit]]:
        statement = select(IndexDocument).where(IndexDocument.ticket_id.in_(list(ticket_ids)))
        units: dict[int, dict[str, StoredUnit]] = {}
        for document in session.execute(statement).scalars():
            units.setdefault(document.ticket_id, {})[document.unit_type] = StoredUnit(
                source_text_hash=document.source_text_hash,
                status=document.status,
                embedding_model=document.embedding_model,
                chunker_version=document.chunker_version,
            )
        return units

    def pending_ticket_ids(
        self,
        session: Session,
        *,
        model_id: str | None,
        chunker_version: str | None,
        after_id: int = 0,
        limit: int,
        exclude_failed_in_job: uuid.UUID | None = None,
    ) -> list[int]:
        """Tickets elegibles con alguna unidad por generar, en orden de id (paginación por id)."""
        statement = (
            select(Ticket.id)
            .where(*_needs_indexing(model_id, chunker_version), Ticket.id > after_id)
            .order_by(Ticket.id)
            .limit(limit)
        )
        if exclude_failed_in_job is not None:
            statement = statement.where(
                ~_document_exists(
                    IndexDocument.status == STATUS_FAILED,
                    IndexDocument.last_job_id == exclude_failed_in_job,
                )
            )
        return list(session.execute(statement).scalars())

    def count_pending_tickets(
        self, session: Session, *, model_id: str | None, chunker_version: str | None
    ) -> int:
        statement = (
            select(func.count())
            .select_from(Ticket)
            .where(*_needs_indexing(model_id, chunker_version))
        )
        return int(session.execute(statement).scalar_one())

    def stats(self, session: Session) -> IndexStats:
        def grouped(column: Any, *, join_ticket: bool = False) -> dict[Any, int]:
            statement = select(column, func.count()).select_from(IndexChunk)
            if join_ticket:
                statement = statement.join(Ticket, Ticket.id == IndexChunk.ticket_id)
            return {key: int(total) for key, total in session.execute(statement.group_by(column))}

        by_type = grouped(IndexChunk.unit_type)
        by_eligibility = grouped(Ticket.is_search_eligible, join_ticket=True)
        by_model = grouped(IndexChunk.embedding_model)
        by_status = {
            status: int(total)
            for status, total in session.execute(
                select(IndexDocument.status, func.count()).group_by(IndexDocument.status)
            )
        }
        never_eligible = session.execute(
            select(func.count(distinct(IndexChunk.ticket_id)))
            .select_from(IndexChunk)
            .join(Ticket, Ticket.id == IndexChunk.ticket_id)
            .where(Ticket.is_search_eligible.is_(False), Ticket.eligibility_changed_at.is_(None))
        ).scalar_one()
        return IndexStats(
            chunks_by_unit_type={unit: by_type.get(unit, 0) for unit in INDEX_UNIT_TYPES},
            chunks_by_eligibility={
                "eligible": by_eligibility.get(True, 0),
                "not_eligible": by_eligibility.get(False, 0),
            },
            units_by_status={
                status: by_status.get(status, 0) for status in INDEX_DOCUMENT_STATUSES
            },
            chunks_by_embedding_model=dict(sorted(by_model.items())),
            never_eligible_tickets_with_chunks=int(never_eligible),
        )

    # --- Escritura (dentro de la transacción del llamador) ---------------------------------------

    def stage_unit(
        self, session: Session, ticket_id: int, unit: UnitPlan, *, create_missing: bool = True
    ) -> bool:
        """Aplica las acciones que nunca llaman al proveedor; `True` si cambió el índice.

        `EMBED`/`INVALIDATE`: si el texto cambió, borra los chunks y deja la unidad `pending` con la
        huella nueva. `MARK_EMPTY`: borra los chunks y deja la unidad `empty`. Las unidades que aún
        no existen solo se crean con `create_missing` (la indexación, no la aplicación del lote:
        esta solo invalida lo ya indexado). El resto de acciones no escriben.
        """
        previous = unit.previous
        if previous is None and not create_missing:
            return False
        if unit.action in (UnitAction.EMBED, UnitAction.INVALIDATE):
            if previous is not None and previous.source_text_hash == unit.source_text_hash:
                return False
            self._reset_unit(
                session,
                ticket_id,
                unit,
                has_chunks=previous is not None,
                status=STATUS_PENDING,
                source_text_hash=unit.source_text_hash,
            )
            return True
        if unit.action is UnitAction.MARK_EMPTY:
            self._reset_unit(
                session,
                ticket_id,
                unit,
                has_chunks=previous is not None,
                status=STATUS_EMPTY,
                source_text_hash=None,
            )
            return True
        return False

    def _reset_unit(
        self,
        session: Session,
        ticket_id: int,
        unit: UnitPlan,
        *,
        has_chunks: bool,
        status: str,
        source_text_hash: str | None,
    ) -> None:
        if has_chunks:
            self._delete_chunks(session, ticket_id, unit.unit_type)
        self._upsert_document(
            session,
            ticket_id,
            unit.unit_type,
            status=status,
            source_text_hash=source_text_hash,
            embedding_model=None,
            chunker_version=None,
            chunk_count=0,
            indexed_at=None,
            last_error_code=None,
        )

    def replace_unit(
        self,
        session: Session,
        *,
        ticket_id: int,
        unit_type: str,
        source_text_hash: str,
        chunks: Sequence[str],
        vectors: Sequence[Sequence[float]],
        model_id: str,
        chunker_version: str,
        job_id: uuid.UUID | None,
    ) -> int:
        """Sustitución atómica de la unidad: chunks antiguos fuera, nuevos dentro y `indexed`."""
        document_id = self._upsert_document(
            session,
            ticket_id,
            unit_type,
            status=STATUS_INDEXED,
            source_text_hash=source_text_hash,
            embedding_model=model_id,
            chunker_version=chunker_version,
            chunk_count=len(chunks),
            last_attempt_at=func.now(),
            indexed_at=func.now(),
            last_error_code=None,
            last_job_id=job_id,
        )
        session.execute(delete(IndexChunk).where(IndexChunk.document_id == document_id))
        session.execute(
            insert(IndexChunk),
            [
                {
                    "document_id": document_id,
                    "ticket_id": ticket_id,
                    "unit_type": unit_type,
                    "chunk_no": number,
                    "content": content,
                    "content_hash": text_hash(content),
                    "embedding": list(vector),
                    "embedding_model": model_id,
                    "created_by_job_id": job_id,
                }
                for number, (content, vector) in enumerate(zip(chunks, vectors, strict=True))
            ],
        )
        return len(chunks)

    def mark_failed(
        self,
        session: Session,
        *,
        ticket_id: int,
        unit_type: str,
        source_text_hash: str | None,
        code: str,
        job_id: uuid.UUID | None,
    ) -> None:
        self._upsert_document(
            session,
            ticket_id,
            unit_type,
            status=STATUS_FAILED,
            source_text_hash=source_text_hash,
            last_attempt_at=func.now(),
            last_error_code=code,
            last_job_id=job_id,
        )

    # --- Interno -----------------------------------------------------------------------------

    @staticmethod
    def _delete_chunks(session: Session, ticket_id: int, unit_type: str) -> None:
        session.execute(
            delete(IndexChunk).where(
                IndexChunk.ticket_id == ticket_id, IndexChunk.unit_type == unit_type
            )
        )

    @staticmethod
    def _upsert_document(session: Session, ticket_id: int, unit_type: str, **values: Any) -> int:
        insertion = insert(IndexDocument).values(ticket_id=ticket_id, unit_type=unit_type, **values)
        upsert = insertion.on_conflict_do_update(
            constraint=DOCUMENT_IDENTITY_CONSTRAINT,
            set_={**values, "updated_at": func.now()},
        ).returning(IndexDocument.id)
        return int(session.execute(upsert).scalar_one())


def _document_exists(*conditions: Any) -> Any:
    return exists().where(IndexDocument.ticket_id == Ticket.id, *conditions)


def _needs_indexing(model_id: str | None, chunker_version: str | None) -> list[Any]:
    """Condiciones de un ticket elegible con alguna unidad por generar o regenerar."""
    needs: list[Any] = [
        ~_document_exists(IndexDocument.unit_type == UNIT_DESCRIPTION),
        and_(
            Ticket.summary.is_not(None),
            func.btrim(Ticket.summary) != "",
            ~_document_exists(IndexDocument.unit_type == UNIT_SUMMARY),
        ),
        _document_exists(IndexDocument.status.in_((STATUS_PENDING, STATUS_FAILED))),
    ]
    if model_id is not None:
        needs.append(
            _document_exists(
                IndexDocument.status == STATUS_INDEXED,
                or_(
                    IndexDocument.embedding_model.is_distinct_from(model_id),
                    IndexDocument.chunker_version.is_distinct_from(chunker_version),
                ),
            )
        )
    return [Ticket.is_search_eligible, or_(*needs)]
