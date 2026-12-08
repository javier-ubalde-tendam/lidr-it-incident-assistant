"""`ResolutionService`: lectura relacional y escritura de resoluciones confirmadas (FR-033–FR-037).

Lectura (001): recuperación por ID de ticket, sin búsqueda semántica; estado explícito
(`found` / `no_resolutions` / `ticket_not_found`) y nunca contenido inventado; las confirmadas por
técnico van primero. El texto conserva los datos personales locales: antes de enviarlo a un
proveedor LLM deberá pasar por `DataProtector.anonymize_for_external`.

Escritura (002, Flujo D; data-model.md §5, §6.3): alta y corrección de la resolución
`technician_confirmed` del ticket. Cada operación es una transacción que bloquea el ticket
(`FOR UPDATE`), enmascara secretos en todos los campos, versiona (la anterior queda `superseded`)
y recalcula la elegibilidad del ticket sin cambiar su estado. Tras el commit se sincroniza el
índice del ticket, que solo contiene su descripción y resumen de origen (la resolución no se
indexa nunca, MVP-04): un fallo del proveedor deja la indexación `pending` sin perder la
resolución. Este módulo no depende de agentes, herramientas, orquestación ni LLM (SC-009).
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol, cast

from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models.resolutions import (
    CHANGE_REASON_MAX_LENGTH,
    ONE_CONFIRMED_INDEX,
    PROVENANCE_TECHNICIAN_CONFIRMED,
    VALIDATION_TECHNICIAN_CONFIRMED,
    TicketResolution,
    TicketResolutionVersion,
)
from incident_assistant.db.models.tickets import Ticket
from incident_assistant.db.models.users import User
from incident_assistant.db.session import StatementBudget, apply_statement_budget
from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.domain.fingerprints import fingerprint
from incident_assistant.embeddings.models import EmbeddingSyncOutcome
from incident_assistant.protection.protector import DataProtector
from incident_assistant.resolutions.views import (
    ConfirmedResolutionView,
    ConfirmedResolutionWrite,
    ConfirmedVersionView,
    IndexingResult,
    Provenance,
    ResolutionLookup,
    ResolutionVersionView,
    ResolutionView,
    ValidationStatus,
)
from incident_assistant.ticket_lookup import TicketLookup
from incident_assistant.tickets.views import UserRef

logger = logging.getLogger(__name__)

TEXT_MAX_LENGTH = 20_000
CODE_INDEXING_ERROR = "indexing_error"


class ResolutionNotFound(LookupError):
    """El ticket no tiene resolución confirmada por técnico."""


class ConfirmedResolutionExists(Exception):
    def __init__(self, resolution_id: int) -> None:
        super().__init__(resolution_id)
        self.resolution_id = resolution_id


class VersionConflict(Exception):
    def __init__(self, current_version_no: int) -> None:
        super().__init__(current_version_no)
        self.current_version_no = current_version_no


class InvalidResolution(ValueError):
    """Formulario inválido; `field` y `code` no contienen nunca valores recibidos."""

    def __init__(self, field: str, code: str) -> None:
        super().__init__(f"{field}:{code}")
        self.field = field
        self.code = code


@dataclass(frozen=True)
class ResolutionDraft:
    """Contenido redactado por el técnico (nunca texto generado por IA, FR-037)."""

    solution_text: str
    diagnosis: str | None = None
    steps_text: str | None = None
    references_text: str | None = None


class TicketEligibility(Protocol):
    def refresh_eligibility(
        self, ticket_id: int, policy: EligibilityPolicy, *, session: Session | None = None
    ) -> bool | None: ...


class TicketIndexer(Protocol):
    @property
    def enabled(self) -> bool: ...

    def sync_tickets(self, ticket_ids: list[int], *, job_id: None) -> EmbeddingSyncOutcome: ...


@dataclass(frozen=True)
class _Writers:
    eligibility: TicketEligibility
    policy: EligibilityPolicy
    indexer: TicketIndexer
    protector: DataProtector


class ResolutionService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        tickets: TicketLookup,
        *,
        eligibility: TicketEligibility | None = None,
        indexer: TicketIndexer | None = None,
        protector: DataProtector | None = None,
        policy: EligibilityPolicy | None = None,
    ) -> None:
        """Sin `eligibility` e `indexer` el servicio es de solo lectura (uso de 001)."""
        self._session_factory = session_factory
        self._tickets = tickets
        self._writers = (
            None
            if eligibility is None or indexer is None
            else _Writers(
                eligibility, policy or EligibilityPolicy(), indexer, protector or DataProtector()
            )
        )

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

    # --- Resolución confirmada por técnico (Flujo D) --------------------------------------------

    def get_confirmed(self, ticket_id: int) -> ConfirmedResolutionView:
        """Resolución confirmada del ticket con todas sus versiones (vigente primero)."""
        with self._session_factory() as session:
            if session.get(Ticket, ticket_id) is None:
                raise TicketNotFound(ticket_id)
            resolution = _confirmed_of(session, ticket_id)
            if resolution is None:
                raise ResolutionNotFound(ticket_id)
            return _confirmed_view(session, resolution)

    def register_confirmed(
        self, ticket_id: int, draft: ResolutionDraft, *, author: UserRef
    ) -> ConfirmedResolutionWrite:
        """Alta de la resolución confirmada (versión 1); el autor es el usuario autenticado."""
        writers = self._require_writers()
        values = self._validated(draft, writers.protector)
        now = datetime.now(UTC)
        try:
            with self._session_factory.begin() as session:
                _lock_ticket(session, ticket_id)
                existing = _confirmed_of(session, ticket_id)
                if existing is not None:
                    raise ConfirmedResolutionExists(existing.id)
                resolution = TicketResolution(
                    ticket_id=ticket_id,
                    provenance=PROVENANCE_TECHNICIAN_CONFIRMED,
                    validation_status=VALIDATION_TECHNICIAN_CONFIRMED,
                    confirmed_by_user_id=author.id,
                    confirmed_at=now,
                )
                session.add(resolution)
                session.flush()
                session.add(_new_version(resolution.id, 1, values, author, None))
                session.flush()
                eligible = self._refresh(session, ticket_id, writers)
                resolution_id = resolution.id
        except IntegrityError as error:
            # Doble envío concurrente: el índice único parcial garantiza una sola confirmada.
            if _constraint_of(error) != ONE_CONFIRMED_INDEX:
                raise
            winner = self._confirmed_id(ticket_id)
            if winner is None:
                raise
            raise ConfirmedResolutionExists(winner) from None
        return self._written(ticket_id, resolution_id, eligible, writers)

    def correct_confirmed(
        self,
        ticket_id: int,
        draft: ResolutionDraft,
        *,
        expected_version_no: int,
        change_reason: str | None,
        author: UserRef,
    ) -> ConfirmedResolutionWrite:
        """Corrección: crea la versión `expected_version_no + 1` y conserva la anterior."""
        writers = self._require_writers()
        values = self._validated(draft, writers.protector)
        reason = _validated_reason(change_reason, writers.protector)
        with self._session_factory.begin() as session:
            _lock_ticket(session, ticket_id)
            resolution = _confirmed_of(session, ticket_id, for_update=True)
            if resolution is None:
                raise ResolutionNotFound(ticket_id)
            current = session.execute(
                select(TicketResolutionVersion)
                .where(
                    TicketResolutionVersion.resolution_id == resolution.id,
                    TicketResolutionVersion.is_current,
                )
                .with_for_update()
            ).scalar_one()
            if current.version_no != expected_version_no:
                raise VersionConflict(current.version_no)
            session.execute(
                update(TicketResolutionVersion)
                .where(TicketResolutionVersion.id == current.id)
                .values(is_current=False, superseded_at=datetime.now(UTC))
            )
            session.flush()
            session.add(_new_version(resolution.id, current.version_no + 1, values, author, reason))
            session.flush()
            eligible = self._refresh(session, ticket_id, writers)
            resolution_id = resolution.id
        return self._written(ticket_id, resolution_id, eligible, writers)

    def _require_writers(self) -> _Writers:
        if self._writers is None:
            raise RuntimeError("ResolutionService construido sin dependencias de escritura")
        return self._writers

    @staticmethod
    def _validated(draft: ResolutionDraft, protector: DataProtector) -> ResolutionDraft:
        solution = _masked_text("solution_text", draft.solution_text, protector)
        if solution is None:
            raise InvalidResolution("solution_text", "required")
        return ResolutionDraft(
            solution_text=solution,
            diagnosis=_masked_text("diagnosis", draft.diagnosis, protector),
            steps_text=_masked_text("steps_text", draft.steps_text, protector),
            references_text=_masked_text("references_text", draft.references_text, protector),
        )

    @staticmethod
    def _refresh(session: Session, ticket_id: int, writers: _Writers) -> bool:
        eligible = writers.eligibility.refresh_eligibility(
            ticket_id, writers.policy, session=session
        )
        if eligible is None:  # pragma: no cover — el ticket está bloqueado en esta transacción
            raise TicketNotFound(ticket_id)
        return eligible

    def _confirmed_id(self, ticket_id: int) -> int | None:
        with self._session_factory() as session:
            resolution = _confirmed_of(session, ticket_id)
            return None if resolution is None else resolution.id

    def _written(
        self, ticket_id: int, resolution_id: int, eligible: bool, writers: _Writers
    ) -> ConfirmedResolutionWrite:
        indexing = _sync_index(writers.indexer, ticket_id, eligible)
        with self._session_factory() as session:
            resolution = session.get(TicketResolution, resolution_id)
            assert resolution is not None
            view = _confirmed_view(session, resolution)
        return ConfirmedResolutionWrite(view, indexing)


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
        steps_text=version.steps_text,
        references_text=version.references_text,
        created_by_user_id=version.created_by_user_id,
        change_reason=version.change_reason,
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
        steps_text=version.steps_text,
        references_text=version.references_text,
        created_by_user_id=version.created_by_user_id,
        change_reason=version.change_reason,
    )


# --- Escritura: funciones auxiliares -----------------------------------------------------------


def _masked_text(field: str, value: str | None, protector: DataProtector) -> str | None:
    """Recorta, enmascara secretos y valida el límite; el texto vacío es `None`."""
    text = (value or "").strip()
    if len(text) > TEXT_MAX_LENGTH:
        raise InvalidResolution(field, "too_long")
    if not text:
        return None
    masked = protector.mask_secrets(text).text
    if len(masked) > TEXT_MAX_LENGTH:
        raise InvalidResolution(field, "too_long")
    return masked


def _validated_reason(value: str | None, protector: DataProtector) -> str:
    text = (value or "").strip()
    if not text:
        raise InvalidResolution("change_reason", "required")
    if len(text) > CHANGE_REASON_MAX_LENGTH:
        raise InvalidResolution("change_reason", "too_long")
    masked = protector.mask_secrets(text).text
    if len(masked) > CHANGE_REASON_MAX_LENGTH:
        raise InvalidResolution("change_reason", "too_long")
    return masked


def confirmed_content_hash(values: ResolutionDraft) -> str:
    """`content_hash` de una versión técnica; cubre también pasos y referencias (data-model §3.2).

    Las importadas conservan su huella de 001 (sin estos campos), que no se recalcula.
    """
    return fingerprint(
        {
            "solution": values.solution_text,
            "diagnosis": values.diagnosis,
            "steps": values.steps_text,
            "references": values.references_text,
        }
    )


def _new_version(
    resolution_id: int,
    version_no: int,
    values: ResolutionDraft,
    author: UserRef,
    change_reason: str | None,
) -> TicketResolutionVersion:
    return TicketResolutionVersion(
        resolution_id=resolution_id,
        version_no=version_no,
        solution_text=values.solution_text,
        diagnosis=values.diagnosis,
        steps_text=values.steps_text,
        references_text=values.references_text,
        content_hash=confirmed_content_hash(values),
        is_current=True,
        created_by_user_id=author.id,
        change_reason=change_reason,
    )


def _lock_ticket(session: Session, ticket_id: int) -> None:
    locked = session.execute(
        select(Ticket.id).where(Ticket.id == ticket_id).with_for_update()
    ).scalar_one_or_none()
    if locked is None:
        raise TicketNotFound(ticket_id)


def _confirmed_of(
    session: Session, ticket_id: int, *, for_update: bool = False
) -> TicketResolution | None:
    statement = select(TicketResolution).where(
        TicketResolution.ticket_id == ticket_id,
        TicketResolution.provenance == PROVENANCE_TECHNICIAN_CONFIRMED,
    )
    if for_update:
        statement = statement.with_for_update()
    return session.execute(statement).scalar_one_or_none()


def _confirmed_view(session: Session, resolution: TicketResolution) -> ConfirmedResolutionView:
    versions = list(
        session.execute(
            select(TicketResolutionVersion)
            .where(TicketResolutionVersion.resolution_id == resolution.id)
            .order_by(TicketResolutionVersion.version_no.desc())
        ).scalars()
    )
    user_ids = {v.created_by_user_id for v in versions if v.created_by_user_id is not None}
    assert resolution.confirmed_by_user_id is not None and resolution.confirmed_at is not None
    user_ids.add(resolution.confirmed_by_user_id)
    users = {
        row.id: UserRef(row.id, row.display_name)
        for row in session.execute(select(User.id, User.display_name).where(User.id.in_(user_ids)))
    }
    current = next(v for v in versions if v.is_current)
    return ConfirmedResolutionView(
        resolution_id=resolution.id,
        ticket_id=resolution.ticket_id,
        provenance="technician_confirmed",
        validation_status="technician_confirmed",
        current_version_no=current.version_no,
        confirmed_by=users[resolution.confirmed_by_user_id],
        confirmed_at=resolution.confirmed_at,
        versions=[
            ConfirmedVersionView(
                version_no=v.version_no,
                is_current=v.is_current,
                solution_text=v.solution_text,
                diagnosis=v.diagnosis,
                steps_text=v.steps_text,
                references_text=v.references_text,
                change_reason=v.change_reason,
                created_by=users.get(v.created_by_user_id)
                if v.created_by_user_id is not None
                else None,
                created_at=v.created_at,
                superseded_at=v.superseded_at,
            )
            for v in versions
        ],
    )


def _sync_index(indexer: TicketIndexer, ticket_id: int, eligible: bool) -> IndexingResult:
    """Indexación selectiva del ticket tras el commit; nunca deshace la resolución (FR-036)."""
    if not indexer.enabled:
        return IndexingResult("disabled", eligible)
    try:
        outcome = indexer.sync_tickets([ticket_id], job_id=None)
    except Exception as error:  # la resolución ya está persistida: queda pendiente
        logger.warning(
            "Indexación de resolución confirmada pendiente",
            extra={"ticket_id": ticket_id, "error_type": type(error).__name__},
        )
        return IndexingResult("pending", eligible, CODE_INDEXING_ERROR)
    if not outcome.enabled:
        return IndexingResult("disabled", eligible)
    if outcome.halted_code is not None or outcome.failures:
        code = outcome.halted_code or outcome.failures[0].code
        return IndexingResult("pending", eligible, code)
    if outcome.units_indexed > 0:
        return IndexingResult("indexed", eligible)
    return IndexingResult("unchanged", eligible)


def _constraint_of(error: IntegrityError) -> str | None:
    diagnostics = getattr(error.orig, "diag", None)
    return cast(str | None, getattr(diagnostics, "constraint_name", None))
