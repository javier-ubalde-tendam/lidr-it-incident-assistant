"""Repositorio de resoluciones importadas y sus versiones (data-model.md §2.3–§2.4).

Solo escribe filas `provenance = 'imported'`. Nunca actualiza ni borra las confirmadas por técnico
(FR-014, FR-022, FR-023): la lectura `has_technician_confirmed` es de solo lectura y toda
modificación de versiones se restringe por SQL a resoluciones importadas.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection

from sqlalchemy import exists, func, insert, select, update
from sqlalchemy.orm import Session

from incident_assistant.db.models.resolutions import (
    PROVENANCE_IMPORTED,
    PROVENANCE_TECHNICIAN_CONFIRMED,
    VALIDATION_NOT_VALIDATED,
    TicketResolution,
    TicketResolutionVersion,
)
from incident_assistant.ingestion.planner import StoredResolution
from incident_assistant.ingestion.validation import ValidatedResolution


class ProtectedResolutionError(Exception):
    """Intento de modificar una resolución que no es importada; la importación nunca lo hace."""


class ResolutionRepository:
    def has_technician_confirmed(self, session: Session, ticket_id: int) -> bool:
        statement = select(
            exists().where(
                TicketResolution.ticket_id == ticket_id,
                TicketResolution.provenance == PROVENANCE_TECHNICIAN_CONFIRMED,
            )
        )
        return bool(session.execute(statement).scalar())

    def load_imported_for_tickets(
        self, session: Session, ticket_ids: Collection[int]
    ) -> dict[int, tuple[StoredResolution, ...]]:
        resolutions: dict[int, list[StoredResolution]] = defaultdict(list)
        statement = (
            select(
                TicketResolution.id,
                TicketResolution.ticket_id,
                TicketResolution.external_id,
                TicketResolution.source_ordinal,
                TicketResolutionVersion.version_no,
                TicketResolutionVersion.content_hash,
            )
            .join(
                TicketResolutionVersion,
                (TicketResolutionVersion.resolution_id == TicketResolution.id)
                & TicketResolutionVersion.is_current,
            )
            .where(
                TicketResolution.ticket_id.in_(ticket_ids),
                TicketResolution.provenance == PROVENANCE_IMPORTED,
            )
            .order_by(TicketResolution.id)
        )
        for row in session.execute(statement):
            resolutions[row.ticket_id].append(
                StoredResolution(
                    id=row.id,
                    external_id=row.external_id,
                    source_ordinal=row.source_ordinal,
                    current_version_no=row.version_no,
                    current_content_hash=row.content_hash,
                )
            )
        return {ticket_id: tuple(items) for ticket_id, items in resolutions.items()}

    def create(
        self,
        session: Session,
        ticket_id: int,
        source_system: str,
        resolution: ValidatedResolution,
        job_id: uuid.UUID,
    ) -> int:
        resolution_id = session.execute(
            insert(TicketResolution)
            .values(
                ticket_id=ticket_id,
                provenance=PROVENANCE_IMPORTED,
                validation_status=VALIDATION_NOT_VALIDATED,
                source_system=source_system,
                external_id=resolution.external_id,
                source_ordinal=resolution.source_ordinal,
                created_by_job_id=job_id,
            )
            .returning(TicketResolution.id)
        ).scalar_one()
        self._insert_version(session, resolution_id, 1, resolution, job_id)
        return int(resolution_id)

    def add_version(
        self,
        session: Session,
        resolution_id: int,
        version_no: int,
        resolution: ValidatedResolution,
        job_id: uuid.UUID,
    ) -> None:
        """La versión vigente pasa a histórica y la nueva ocupa su lugar (FR-014b)."""
        superseded = session.execute(
            update(TicketResolutionVersion)
            .where(
                TicketResolutionVersion.resolution_id == resolution_id,
                TicketResolutionVersion.is_current,
                TicketResolutionVersion.resolution_id.in_(
                    select(TicketResolution.id).where(
                        TicketResolution.id == resolution_id,
                        TicketResolution.provenance == PROVENANCE_IMPORTED,
                    )
                ),
            )
            .values(is_current=False, superseded_at=func.now(), superseded_by_job_id=job_id)
        )
        if superseded.rowcount != 1:  # type: ignore[attr-defined]
            raise ProtectedResolutionError
        self._insert_version(session, resolution_id, version_no, resolution, job_id)

    def _insert_version(
        self,
        session: Session,
        resolution_id: int,
        version_no: int,
        resolution: ValidatedResolution,
        job_id: uuid.UUID,
    ) -> None:
        session.execute(
            insert(TicketResolutionVersion).values(
                resolution_id=resolution_id,
                version_no=version_no,
                solution_text=resolution.solution_text,
                diagnosis=resolution.diagnosis,
                notes=resolution.notes,
                resolved_at_source=resolution.resolved_at_source,
                resolved_by_source=resolution.resolved_by_source,
                source_validation_status=resolution.source_validation_status,
                content_hash=resolution.content_hash,
                is_current=True,
                created_by_job_id=job_id,
            )
        )
