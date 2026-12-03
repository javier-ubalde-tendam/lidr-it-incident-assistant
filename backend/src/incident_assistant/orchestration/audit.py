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
La creación del análisis y de las etapas (`agent_runs`) corresponde al orquestador (T026).
"""

import uuid
from collections.abc import Sequence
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
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.db.models import AgentRun, Analysis, AnalysisSource, ToolCall
from incident_assistant.orchestration.evidence_registry import PrecedentSource

JSON = JSONB(none_as_null=True)


class StaleExecution(Exception):
    """La ejecución ya no es la propietaria de un análisis `running` (o la etapa no existe)."""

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
            .where(*_owner(analysis_id, execution_token), AgentRun.agent == agent)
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
            if _written_rows(session, statement) != 1:
                raise StaleExecution

    def record_sources(
        self, analysis_id: int, execution_token: uuid.UUID, sources: Sequence[PrecedentSource]
    ) -> None:
        """Alta o actualización de los antecedentes entregados (una fila por ticket y análisis).

        Si el antecedente ya consta (entregado antes a otro agente) se fusionan los agentes y se
        conserva el indicador de truncado. Solo se registra lo entregado al modelo.
        """
        with self._session_factory.begin() as session:
            for source in sources:
                if _written_rows(session, self._upsert(analysis_id, execution_token, source)) != 1:
                    raise StaleExecution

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
        ).where(*_owner(analysis_id, execution_token))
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
            set_={
                "delivered_to": literal_column(
                    "ARRAY(SELECT DISTINCT agent FROM unnest("
                    "analysis_sources.delivered_to || excluded.delivered_to) AS agent "
                    "ORDER BY agent)"
                ),
                "delivered_truncated": literal_column(
                    "analysis_sources.delivered_truncated OR excluded.delivered_truncated"
                ),
            },
        )


def _owner(analysis_id: int, execution_token: uuid.UUID) -> tuple[Any, ...]:
    return (
        Analysis.id == analysis_id,
        Analysis.execution_token == execution_token,
        Analysis.status == "running",
    )


def _written_rows(session: Session, statement: Any) -> int:
    """Filas escritas, contadas con `RETURNING` (el `rowcount` de INSERT … SELECT no es fiable)."""
    return len(session.execute(statement.returning(literal_column("1"))).all())
