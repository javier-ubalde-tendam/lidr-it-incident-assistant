"""`ResolutionService`: recuperación relacional de resoluciones por ID de ticket (FR-036, FR-037).

Solo lectura y sin búsqueda semántica: la resolución no se indexa nunca (MVP-04). Devuelve estado
explícito (`found` / `no_resolutions` / `ticket_not_found`) y nunca contenido inventado. Las
confirmadas por técnico van primero. El texto conserva los datos personales locales: antes de
enviarlo a un proveedor LLM deberá pasar por `DataProtector.anonymize_for_external`.
"""

from typing import Literal, cast

from sqlalchemy import case, select
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models.resolutions import (
    PROVENANCE_TECHNICIAN_CONFIRMED,
    TicketResolution,
    TicketResolutionVersion,
)
from incident_assistant.db.session import StatementBudget, apply_statement_budget
from incident_assistant.resolutions.views import (
    Provenance,
    ResolutionLookup,
    ResolutionVersionView,
    ResolutionView,
    ValidationStatus,
)
from incident_assistant.ticket_lookup import TicketLookup


class ResolutionService:
    def __init__(self, session_factory: sessionmaker[Session], tickets: TicketLookup) -> None:
        self._session_factory = session_factory
        self._tickets = tickets

    def get_ticket_resolutions(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> ResolutionLookup:
        """Resoluciones vigentes del ticket; `statement_budget` acota la consulta (agentes)."""
        ticket = self._tickets.by_id(ticket_id)
        if ticket is None:
            return ResolutionLookup("ticket_not_found", None, None, [])
        statement = (
            select(TicketResolution, TicketResolutionVersion)
            .join(
                TicketResolutionVersion,
                (TicketResolutionVersion.resolution_id == TicketResolution.id)
                & TicketResolutionVersion.is_current,
            )
            .where(TicketResolution.ticket_id == ticket.ticket_id)
            .order_by(
                case((TicketResolution.provenance == PROVENANCE_TECHNICIAN_CONFIRMED, 0), else_=1),
                TicketResolution.confirmed_at.desc().nulls_last(),
                TicketResolution.external_id.asc().nulls_last(),
                TicketResolution.source_ordinal.asc().nulls_last(),
                TicketResolution.id,
            )
        )
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            views = [
                _view(resolution, version) for resolution, version in session.execute(statement)
            ]
        status: Literal["found", "no_resolutions"] = "found" if views else "no_resolutions"
        return ResolutionLookup(status, ticket.ticket_id, ticket.source_key, views)

    def get_resolution_history(self, resolution_id: int) -> list[ResolutionVersionView]:
        """Todas las versiones (la vigente incluida), de la más antigua a la actual."""
        statement = (
            select(TicketResolutionVersion)
            .where(TicketResolutionVersion.resolution_id == resolution_id)
            .order_by(TicketResolutionVersion.version_no)
        )
        with self._session_factory() as session:
            return [_version_view(row) for row in session.execute(statement).scalars()]

    def get_resolution_version(
        self,
        resolution_id: int,
        version_no: int,
        *,
        statement_budget: StatementBudget | None = None,
    ) -> ResolutionVersionView | None:
        """Versión exacta (vigente o histórica) de una resolución; `None` si no existe.

        Es la que se muestra para una cita aunque la vigente haya cambiado (FR-021, FR-023). La
        procedencia y el estado de validación de la resolución se leen de `ResolutionView`
        (`get_ticket_resolutions`); `source_validation_status` acompaña a cada versión.
        """
        statement = select(TicketResolutionVersion).where(
            TicketResolutionVersion.resolution_id == resolution_id,
            TicketResolutionVersion.version_no == version_no,
        )
        with self._session_factory() as session:
            apply_statement_budget(session, statement_budget)
            version = session.execute(statement).scalar_one_or_none()
            return None if version is None else _version_view(version)


def _view(resolution: TicketResolution, version: TicketResolutionVersion) -> ResolutionView:
    return ResolutionView(
        resolution_id=resolution.id,
        provenance=cast(Provenance, resolution.provenance),
        validation_status=cast(ValidationStatus, resolution.validation_status),
        solution_text=version.solution_text,
        diagnosis=version.diagnosis,
        notes=version.notes,
        version_no=version.version_no,
        source_system=resolution.source_system,
        external_id=resolution.external_id,
        source_ordinal=resolution.source_ordinal,
        source_validation_status=version.source_validation_status,
        resolved_at_source=version.resolved_at_source,
        resolved_by_source=version.resolved_by_source,
        ingestion_job_id=version.created_by_job_id,
        confirmed_by_user_id=resolution.confirmed_by_user_id,
        confirmed_at=resolution.confirmed_at,
        version_id=version.id,
    )


def _version_view(version: TicketResolutionVersion) -> ResolutionVersionView:
    return ResolutionVersionView(
        resolution_id=version.resolution_id,
        version_no=version.version_no,
        is_current=version.is_current,
        solution_text=version.solution_text,
        diagnosis=version.diagnosis,
        notes=version.notes,
        source_validation_status=version.source_validation_status,
        resolved_at_source=version.resolved_at_source,
        resolved_by_source=version.resolved_by_source,
        created_at=version.created_at,
        created_by_job_id=version.created_by_job_id,
        superseded_at=version.superseded_at,
        superseded_by_job_id=version.superseded_by_job_id,
        version_id=version.id,
    )
