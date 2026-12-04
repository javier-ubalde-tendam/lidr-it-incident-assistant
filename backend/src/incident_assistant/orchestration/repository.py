"""`AnalysisRepository`: ciclo de vida persistente de un análisis (T026; data-model §2.3, §6.1).

Cada método es **una transacción corta** (nunca abierta durante una llamada al LLM o a embeddings) y
toda escritura de la ejecución se condiciona a que siga siendo la propietaria: `UPDATE … WHERE id =
:id AND execution_token = :token AND status = 'running'`, con el `UPDATE` como guarda (bloquea la
fila hasta el `COMMIT`, de modo que la recuperación no puede cerrar el análisis a mitad de la
escritura). Sin filas afectadas ⇒ `StaleExecution`: ni se escribe nada ni se continúa.

- **Alta**: recupera antes los análisis caducados del ticket (misma transacción), captura la versión
  del ticket (`tickets.source_fingerprint`) y del historial (`history_fingerprint`) y la
  configuración por agente, e inserta el análisis `running`. Un único `running` por ticket lo impone
  el índice parcial único `uq_analyses_running_per_ticket`; el conflicto se traduce a
  `AnalysisInProgress` con el ID en curso.
- **Recuperación** (`recover_interrupted`): un `running` cuyo `requested_at` supera
  `ANALYSIS_TIMEOUT_SECONDS + ANALYSIS_STALE_GRACE_SECONDS` pasa a `failed`/`interrupted` junto con
  sus etapas `running`; lo ya validado (resultados de etapas `completed`) se conserva.
- **Cierre**: `finish_analysis` fija el estado global y los totales, y cierra como `failed` toda
  etapa que siguiera `running`, de modo que un análisis terminado nunca deja etapas en curso.

No modifica ningún dato original del ticket: solo escribe `analyses` y `agent_runs` (las trazas de
herramientas y las fuentes son de `AuditRepository`).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    ColumnElement,
    case,
    cast,
    func,
    literal_column,
    null,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models import AgentRun, Analysis, Ticket, TicketJournalEntry
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.domain.fingerprints import history_fingerprint
from incident_assistant.orchestration.audit import SourceOutcome, StaleExecution, owner_conditions

__all__ = [
    "AnalysisFinal",
    "AnalysisHandle",
    "AnalysisInProgress",
    "AnalysisRepository",
    "SourceOutcome",
    "StageRecord",
    "StageStart",
]

RUNNING_PER_TICKET_INDEX = "uq_analyses_running_per_ticket"
CREATE_ATTEMPTS = 3


class AnalysisInProgress(Exception):
    """Ya hay un análisis `running` del ticket (`analysis_id`); no se crea otro (FR-012)."""

    def __init__(self, analysis_id: int) -> None:
        super().__init__("Ya hay un análisis en curso para el ticket.")
        self.analysis_id = analysis_id


@dataclass(frozen=True)
class AnalysisHandle:
    """Identifica a la ejecución propietaria de un análisis y las versiones que analiza."""

    analysis_id: int
    execution_token: uuid.UUID
    requested_at: datetime
    ticket_fingerprint: str
    history_fingerprint: str


@dataclass(frozen=True)
class StageStart:
    agent: str
    model_requested: str
    reasoning_effort: str
    prompt_version: str
    limits: dict[str, Any]
    context_composition: list[dict[str, Any]]  # `{section, chars, items, truncated}`: sin texto
    started_at: datetime
    catalog_sha256: str | None = None  # huella del catálogo usado por el Triage


@dataclass(frozen=True)
class StageRecord:
    agent: str
    status: str  # completed | limit_reached | failed
    reason: str | None
    finished_at: datetime
    duration_ms: int
    iterations: int
    tool_calls_count: int
    repair_attempts: int
    model_returned: str | None
    llm_calls: list[dict[str, Any]]  # un elemento por intento, con códigos fijos
    validation_summary: dict[str, int] | None
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal | None
    result: dict[str, Any] | None = None  # resultado **validado** (solo si `completed`)
    has_valid_team_proposal: bool = False  # solo Triage
    evidence_situation: str | None = None  # solo Investigador


@dataclass(frozen=True)
class AnalysisFinal:
    status: str
    reason: str | None
    finished_at: datetime
    duration_ms: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal | None


def _json(value: dict[str, Any] | None) -> Any:
    """`None` es siempre SQL `NULL` (no el `null` JSON): así valen los `CHECK` de coherencia."""
    return value if value is not None else null()


def _stage_columns(agent: str, status: str, reason: str | None) -> dict[str, Any]:
    prefix = "triage" if agent == "triage" else "investigation"
    return {f"{prefix}_status": status, f"{prefix}_reason": reason}


class AnalysisRepository:
    def __init__(
        self, session_factory: sessionmaker[Session], *, stale_after_seconds: float
    ) -> None:
        """`stale_after_seconds` = `ANALYSIS_TIMEOUT_SECONDS + ANALYSIS_STALE_GRACE_SECONDS`."""
        self._session_factory = session_factory
        self._stale_after_seconds = float(stale_after_seconds)

    # --- Alta, recuperación y versiones ---------------------------------------------------------

    def create_analysis(
        self,
        ticket_id: int,
        requested_by_user_id: int,
        *,
        requested_at: datetime,
        config_snapshot: dict[str, Any],
    ) -> AnalysisHandle:
        """Alta del análisis `running`; `TicketNotFound` o `AnalysisInProgress` sin crear nada."""
        for _ in range(CREATE_ATTEMPTS):
            try:
                return self._create(ticket_id, requested_by_user_id, requested_at, config_snapshot)
            except IntegrityError as error:
                if not _is_running_conflict(error):
                    raise
                running = self._running_analysis(ticket_id)
                if running is not None:
                    raise AnalysisInProgress(running) from None
                # El análisis en curso terminó entre el conflicto y la consulta: se reintenta.
        raise AnalysisInProgress(self._running_analysis(ticket_id) or 0)

    def _create(
        self,
        ticket_id: int,
        requested_by_user_id: int,
        requested_at: datetime,
        config_snapshot: dict[str, Any],
    ) -> AnalysisHandle:
        token = uuid.uuid4()
        with self._session_factory.begin() as session:
            self._recover(session, ticket_id)
            ticket_fingerprint, history = self._versions(session, ticket_id)
            analysis = Analysis(
                ticket_id=ticket_id,
                requested_by_user_id=requested_by_user_id,
                status="running",
                requested_at=requested_at,
                execution_token=token,
                ticket_fingerprint=ticket_fingerprint,
                history_fingerprint=history,
                triage_status="pending",
                investigation_status="pending",
                config_snapshot=config_snapshot,
            )
            session.add(analysis)
            session.flush()
            return AnalysisHandle(analysis.id, token, requested_at, ticket_fingerprint, history)

    @staticmethod
    def _versions(session: Session, ticket_id: int) -> tuple[str, str]:
        """Versión de los campos de origen y del historial del ticket (FR-012)."""
        source_fingerprint = session.execute(
            select(Ticket.source_fingerprint).where(Ticket.id == ticket_id)
        ).scalar_one_or_none()
        if source_fingerprint is None:
            raise TicketNotFound(ticket_id)
        entries = session.execute(
            select(TicketJournalEntry.id, TicketJournalEntry.content_hash)
            .where(TicketJournalEntry.ticket_id == ticket_id)
            .order_by(TicketJournalEntry.id)
        ).all()
        return source_fingerprint, history_fingerprint(
            (row.id, row.content_hash) for row in entries
        )

    def _running_analysis(self, ticket_id: int) -> int | None:
        with self._session_factory() as session:
            return session.execute(
                select(Analysis.id).where(
                    Analysis.ticket_id == ticket_id, Analysis.status == "running"
                )
            ).scalar_one_or_none()

    def recover_interrupted(self, ticket_id: int | None = None) -> int:
        """Marca `failed`/`interrupted` los análisis `running` caducados (de un ticket o todos)."""
        with self._session_factory.begin() as session:
            return self._recover(session, ticket_id)

    def _recover(self, session: Session, ticket_id: int | None) -> int:
        stale: ColumnElement[Any] = literal_column(
            f"now() - make_interval(secs => {self._stale_after_seconds!r})"
        )
        conditions = [Analysis.status == "running", Analysis.requested_at < stale]
        if ticket_id is not None:
            conditions.append(Analysis.ticket_id == ticket_id)
        recovered = (
            session.execute(
                update(Analysis)
                .where(*conditions)
                .values(
                    status="failed",
                    status_reason="interrupted",
                    finished_at=func.now(),
                    duration_ms=cast(
                        func.extract("epoch", func.now() - Analysis.requested_at) * 1000, BigInteger
                    ),
                    triage_status=_close(Analysis.triage_status, "failed"),
                    triage_reason=case(
                        (Analysis.triage_status == "running", "interrupted"),
                        else_=Analysis.triage_reason,
                    ),
                    investigation_status=_close(Analysis.investigation_status, "failed"),
                    investigation_reason=case(
                        (Analysis.investigation_status == "running", "interrupted"),
                        else_=Analysis.investigation_reason,
                    ),
                )
                .returning(Analysis.id)
            )
            .scalars()
            .all()
        )
        if recovered:
            session.execute(
                update(AgentRun)
                .where(AgentRun.analysis_id.in_(recovered), AgentRun.status == "running")
                .values(status="failed", reason="interrupted", finished_at=func.now())
            )
        return len(recovered)

    # --- Etapas ---------------------------------------------------------------------------------

    def start_stage(self, handle: AnalysisHandle, start: StageStart) -> None:
        """Etapa `running`: fila de `agent_runs` y estado de la etapa en el análisis."""
        values = _stage_columns(start.agent, "running", None)
        if start.catalog_sha256 is not None:
            values["catalog_sha256"] = start.catalog_sha256
        with self._session_factory.begin() as session:
            self._claim(session, handle, values)
            session.add(
                AgentRun(
                    analysis_id=handle.analysis_id,
                    agent=start.agent,
                    status="running",
                    started_at=start.started_at,
                    iterations=0,
                    tool_calls_count=0,
                    repair_attempts=0,
                    model_requested=start.model_requested,
                    reasoning_effort=start.reasoning_effort,
                    prompt_version=start.prompt_version,
                    limits=start.limits,
                    context_composition=start.context_composition,
                    llm_calls=[],
                    input_tokens=0,
                    output_tokens=0,
                )
            )

    def finish_stage(self, handle: AnalysisHandle, record: StageRecord) -> None:
        """Cierra la etapa con su resultado validado y sus métricas, en una sola transacción."""
        values = _stage_columns(record.agent, record.status, record.reason)
        if record.agent == "triage":
            values["triage_result"] = _json(record.result)
            values["has_valid_team_proposal"] = record.has_valid_team_proposal
        else:
            values["investigation_result"] = _json(record.result)
            values["evidence_situation"] = record.evidence_situation
        with self._session_factory.begin() as session:
            self._claim(session, handle, values)
            closed = session.execute(
                update(AgentRun)
                .where(AgentRun.analysis_id == handle.analysis_id, AgentRun.agent == record.agent)
                .values(
                    status=record.status,
                    reason=record.reason,
                    finished_at=record.finished_at,
                    duration_ms=record.duration_ms,
                    iterations=record.iterations,
                    tool_calls_count=record.tool_calls_count,
                    repair_attempts=record.repair_attempts,
                    model_returned=record.model_returned,
                    llm_calls=record.llm_calls,
                    validation_summary=_json(record.validation_summary),
                    input_tokens=record.input_tokens,
                    output_tokens=record.output_tokens,
                    estimated_cost_usd=record.estimated_cost_usd,
                )
                .returning(AgentRun.id)
            ).all()
            if not closed:
                raise StaleExecution

    def mark_stage(
        self, handle: AnalysisHandle, agent: str, status: str, reason: str | None
    ) -> None:
        """Estado de una etapa que no llegó a ejecutarse (`skipped`, o `failed` antes de iniciar)"""
        with self._session_factory.begin() as session:
            self._claim(session, handle, _stage_columns(agent, status, reason))

    def finish_analysis(self, handle: AnalysisHandle, final: AnalysisFinal) -> None:
        """Estado global y totales; cierra como `failed` toda etapa que siguiera `running`."""
        values = {
            "status": final.status,
            "status_reason": final.reason,
            "finished_at": final.finished_at,
            "duration_ms": final.duration_ms,
            "input_tokens": final.input_tokens,
            "output_tokens": final.output_tokens,
            "estimated_cost_usd": final.estimated_cost_usd,
            "triage_status": _close(Analysis.triage_status, "failed"),
            "triage_reason": case(
                (Analysis.triage_status == "running", final.reason), else_=Analysis.triage_reason
            ),
            "investigation_status": _close(Analysis.investigation_status, "failed"),
            "investigation_reason": case(
                (Analysis.investigation_status == "running", final.reason),
                else_=Analysis.investigation_reason,
            ),
        }
        with self._session_factory.begin() as session:
            self._claim(session, handle, values)
            session.execute(
                update(AgentRun)
                .where(AgentRun.analysis_id == handle.analysis_id, AgentRun.status == "running")
                .values(status="failed", reason=final.reason, finished_at=final.finished_at)
            )

    # --- Guarda de propiedad --------------------------------------------------------------------

    @staticmethod
    def _claim(session: Session, handle: AnalysisHandle, values: dict[str, Any]) -> None:
        """`UPDATE` del análisis condicionado a `execution_token` y `status = 'running'`."""
        claimed = session.execute(
            update(Analysis)
            .where(*owner_conditions(handle.analysis_id, handle.execution_token))
            .values(**values)
            .returning(Analysis.id)
        ).all()
        if not claimed:
            raise StaleExecution


def _close(column: Any, closed_status: str) -> Any:
    """Una etapa `running` pasa a `closed_status`; las demás conservan su estado."""
    return case((column == "running", closed_status), else_=column)


def _is_running_conflict(error: IntegrityError) -> bool:
    diagnostics = getattr(error.orig, "diag", None)
    return getattr(diagnostics, "constraint_name", None) == RUNNING_PER_TICKET_INDEX
