"""Trazas de auditoría de las herramientas y las fuentes de un análisis (data-model.md §2.5–§2.6).

`AuditSink` es el puerto que usa el `ToolExecutor`; `AuditRepository` lo implementa sobre
PostgreSQL (R-18).
Toda escritura se condiciona a que la ejecución siga siendo la propietaria del análisis
(`execution_token` igual y `status = 'running'`, data-model §6.1): una ejecución antigua no puede
escribir tras un `interrupted` ni sobre un análisis terminado. Cada escritura es una transacción
corta (sin abrirla durante llamadas a proveedores).

Contenido de las trazas (FR-029): solo nombres de herramienta del catálogo fijo, códigos de error de
catálogo cerrado, argumentos **validados y saneados** (enteros, booleanos y enumeraciones; los
textos como `{"chars": n}`), recuentos y estados funcionales; nunca el texto de los resultados.
La creación del análisis y de las etapas (`agent_runs`) corresponde a `AnalysisRepository` (T026).

Las fuentes (`analysis_sources`) son los antecedentes y las **versiones exactas** de resolución
entregados al modelo; el ticket analizado nunca puede ser fuente. La procedencia sintética
(`source_validation_status`) se conserva en la versión a la que apunta `resolution_version_id`.
"""

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    Numeric,
    String,
    literal,
    literal_column,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models import AgentRun, Analysis, AnalysisSource, ToolCall
from incident_assistant.orchestration.evidence_registry import PrecedentSource, ResolutionSource

JSON = JSONB(none_as_null=True)


class StaleExecution(Exception):
    """La ejecución ya no es la propietaria de un análisis `running` (o la etapa no existe)."""

    analysis_id: int | None = None  # lo fija el orquestador: el análisis que se perdió

    def __init__(self) -> None:
        super().__init__("La ejecución ya no es propietaria del análisis.")


@dataclass(frozen=True)
class ToolCallTrace:
    seq: int
    tool_name: str  # nombre del catálogo o `unknown`: nunca un nombre arbitrario del modelo
    outcome: str
    error_code: str | None
    arguments: dict[str, Any] | None  # solo validados y saneados; `None` en rechazos previos
    result_status: str | None
    result_count: int | None
    cache_hit: bool
    embedding_requests: int
    started_at: datetime
    duration_ms: int


class AuditSink(Protocol):
    def record_tool_call(
        self, analysis_id: int, execution_token: uuid.UUID, agent: str, trace: ToolCallTrace
    ) -> None: ...


@dataclass(frozen=True)
class SourceOutcome:
    """Resultado de la validación sobre las fuentes: juicio por antecedente y fuentes citadas."""

    relevance: Mapping[int, str]  # ticket_id → `relevant` | `not_relevant`
    cited_ticket_ids: frozenset[int]
    cited_resolution_version_ids: frozenset[int]


class AuditRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record_tool_call(
        self, analysis_id: int, execution_token: uuid.UUID, agent: str, trace: ToolCallTrace
    ) -> None:
        """Inserta la traza en la etapa del agente; `StaleExecution` si la guarda no se cumple."""
        owned_stage = (
            select(
                AgentRun.id,
                literal(trace.seq, Integer),
                literal(trace.tool_name, String),
                literal(trace.outcome, String),
                literal(trace.error_code, String),
                literal(trace.arguments, JSON),
                literal(trace.result_status, String),
                literal(trace.result_count, Integer),
                literal(trace.cache_hit, Boolean),
                literal(trace.embedding_requests, Integer),
                literal(trace.started_at, DateTime(timezone=True)),
                literal(trace.duration_ms, Integer),
            )
            .join(Analysis, Analysis.id == AgentRun.analysis_id)
            .where(*owner_conditions(analysis_id, execution_token), AgentRun.agent == agent)
        )
        statement = postgresql_insert(ToolCall).from_select(
            [
                ToolCall.agent_run_id,
                ToolCall.seq,
                ToolCall.tool_name,
                ToolCall.outcome,
                ToolCall.error_code,
                ToolCall.arguments,
                ToolCall.result_status,
                ToolCall.result_count,
                ToolCall.cache_hit,
                ToolCall.embedding_requests,
                ToolCall.started_at,
                ToolCall.duration_ms,
            ],
            owned_stage,
        )
        with self._session_factory.begin() as session:
            if written_rows(session, statement) != 1:
                raise StaleExecution

    def record_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[PrecedentSource]
    ) -> None:
        """Alta o actualización de los antecedentes entregados (una fila por ticket y análisis).

        Si el antecedente ya consta (entregado antes a otro agente) se fusionan los agentes y se
        conserva el indicador de truncado. Solo se registra lo entregado al modelo; el ticket
        analizado no puede ser fuente (`ValueError`).
        """
        with self._session_factory.begin() as session:
            analyzed = _analyzed_ticket(session, analysis_id, execution_token)
            _reject_analyzed(analyzed, (s.ticket_id for s in sources))
            for source in sources:
                if written_rows(session, self._upsert(analysis_id, execution_token, source)) != 1:
                    raise StaleExecution

    def record_resolution_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[ResolutionSource]
    ) -> None:
        """Alta o actualización de las versiones de resolución entregadas (una fila por versión).

        Conserva la versión exacta, la procedencia y el estado de validación recuperados; fusiona
        los agentes receptores si ya constaba. El ticket analizado no puede ser fuente.
        """
        with self._session_factory.begin() as session:
            analyzed = _analyzed_ticket(session, analysis_id, execution_token)
            _reject_analyzed(analyzed, (s.ticket_id for s in sources))
            for source in sources:
                statement = self._upsert_resolution(analysis_id, execution_token, source)
                if written_rows(session, statement) != 1:
                    raise StaleExecution

    def apply_validation_outcome(
        self, analysis_id: int, execution_token: uuid.UUID, outcome: SourceOutcome
    ) -> None:
        """Marca el juicio de relevancia de cada antecedente y las fuentes citadas."""
        with self._session_factory.begin() as session:
            _analyzed_ticket(session, analysis_id, execution_token)
            for ticket_id, relevance in outcome.relevance.items():
                session.execute(
                    update(AnalysisSource)
                    .where(
                        AnalysisSource.analysis_id == analysis_id,
                        AnalysisSource.source_kind == "precedent",
                        AnalysisSource.ticket_id == ticket_id,
                    )
                    .values(relevance=relevance)
                )
            if outcome.cited_ticket_ids:
                session.execute(
                    update(AnalysisSource)
                    .where(
                        AnalysisSource.analysis_id == analysis_id,
                        AnalysisSource.source_kind == "precedent",
                        AnalysisSource.ticket_id.in_(outcome.cited_ticket_ids),
                    )
                    .values(cited=True)
                )
            if outcome.cited_resolution_version_ids:
                session.execute(
                    update(AnalysisSource)
                    .where(
                        AnalysisSource.analysis_id == analysis_id,
                        AnalysisSource.source_kind == "resolution",
                        AnalysisSource.resolution_version_id.in_(
                            outcome.cited_resolution_version_ids
                        ),
                    )
                    .values(cited=True)
                )

    @staticmethod
    def _upsert_resolution(
        analysis_id: int, execution_token: uuid.UUID, source: ResolutionSource
    ) -> Any:
        owned_analysis = select(
            Analysis.id,
            literal("resolution", String),
            literal(source.ticket_id, BigInteger),
            literal(source.resolution_id, BigInteger),
            literal(source.resolution_version_id, BigInteger),
            literal(source.version_no, Integer),
            literal(source.provenance, String),
            literal(source.validation_status, String),
            literal(list(source.delivered_to), ARRAY(String)),
            literal(source.delivered_truncated, Boolean),
            literal(False, Boolean),
        ).where(*owner_conditions(analysis_id, execution_token))
        insert = postgresql_insert(AnalysisSource).from_select(
            [
                AnalysisSource.analysis_id,
                AnalysisSource.source_kind,
                AnalysisSource.ticket_id,
                AnalysisSource.resolution_id,
                AnalysisSource.resolution_version_id,
                AnalysisSource.version_no,
                AnalysisSource.provenance,
                AnalysisSource.validation_status,
                AnalysisSource.delivered_to,
                AnalysisSource.delivered_truncated,
                AnalysisSource.cited,
            ],
            owned_analysis,
        )
        return insert.on_conflict_do_update(
            index_elements=[AnalysisSource.analysis_id, AnalysisSource.resolution_version_id],
            index_where=text("source_kind = 'resolution'"),
            set_=_merge_deliveries(),
        )

    @staticmethod
    def _upsert(analysis_id: int, execution_token: uuid.UUID, source: PrecedentSource) -> Any:
        owned_analysis = select(
            Analysis.id,
            literal("precedent", String),
            literal(source.ticket_id, BigInteger),
            literal(list(source.delivered_to), ARRAY(String)),
            literal(source.delivered_truncated, Boolean),
            literal(False, Boolean),
            literal(source.similarity, Numeric(5, 4)),
            literal(source.matched_unit_type, String),
            literal(source.excerpt, String),
            literal(source.historical_team, String),
            literal(source.historical_category, String),
            literal(source.historical_priority, String),
        ).where(*owner_conditions(analysis_id, execution_token))
        insert = postgresql_insert(AnalysisSource).from_select(
            [
                AnalysisSource.analysis_id,
                AnalysisSource.source_kind,
                AnalysisSource.ticket_id,
                AnalysisSource.delivered_to,
                AnalysisSource.delivered_truncated,
                AnalysisSource.cited,
                AnalysisSource.similarity,
                AnalysisSource.matched_unit_type,
                AnalysisSource.excerpt,
                AnalysisSource.historical_team,
                AnalysisSource.historical_category,
                AnalysisSource.historical_priority,
            ],
            owned_analysis,
        )
        return insert.on_conflict_do_update(
            index_elements=[AnalysisSource.analysis_id, AnalysisSource.ticket_id],
            index_where=text("source_kind = 'precedent'"),
            set_=_merge_deliveries(),
        )


def _merge_deliveries() -> dict[str, Any]:
    """Fusiona los agentes receptores y conserva el indicador de truncado al repetirse la fuente."""
    return {
        "delivered_to": literal_column(
            "ARRAY(SELECT DISTINCT agent FROM unnest("
            "analysis_sources.delivered_to || excluded.delivered_to) AS agent "
            "ORDER BY agent)"
        ),
        "delivered_truncated": literal_column(
            "analysis_sources.delivered_truncated OR excluded.delivered_truncated"
        ),
    }


def _analyzed_ticket(session: Session, analysis_id: int, execution_token: uuid.UUID) -> int:
    """Ticket del análisis propiedad de la ejecución, bloqueando su fila hasta el final de la
    transacción (la recuperación no puede cerrarlo a mitad de la escritura); `StaleExecution` si
    la ejecución ya no es propietaria."""
    ticket_id = session.execute(
        select(Analysis.ticket_id)
        .where(*owner_conditions(analysis_id, execution_token))
        .with_for_update(read=True)
    ).scalar_one_or_none()
    if ticket_id is None:
        raise StaleExecution
    return ticket_id


def _reject_analyzed(analyzed_ticket_id: int, source_ticket_ids: Iterable[int]) -> None:
    if analyzed_ticket_id in set(source_ticket_ids):
        raise ValueError("El ticket analizado no puede ser fuente de su propio análisis.")


def owner_conditions(analysis_id: int, execution_token: uuid.UUID) -> tuple[Any, ...]:
    """Condiciones de propiedad: la ejecución es la dueña de un análisis `running` (§6.1)."""
    return (
        Analysis.id == analysis_id,
        Analysis.execution_token == execution_token,
        Analysis.status == "running",
    )


def written_rows(session: Session, statement: Any) -> int:
    """Filas escritas, contadas con `RETURNING` (el `rowcount` de INSERT … SELECT no es fiable)."""
    return len(session.execute(statement.returning(literal_column("1"))).all())
