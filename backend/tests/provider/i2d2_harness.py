"""Arnés compartido de las pruebas de proveedor real de I2-D2 (T030, T031).

Sin dobles de prueba: se importa la fixture `fixture-i2d2` en bases PostgreSQL efímeras reales,
se indexa con embeddings reales y se ejecuta el orquestador con el LLM real. Solo se añade
**observación pasiva** (un envoltorio que registra cada petición y respuesta del proveedor y delega
en él sin modificarlas, y un *handler* de logs) para inspeccionar la entrada construida, acreditar
la entrega de contenidos al modelo y registrar el consumo. Cada análisis se ejecuta **una sola vez**
y su resultado se comparte entre T030 y T031 (sin duplicar llamadas de pago).
"""

import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from openai import OpenAI
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, text

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import Settings
from incident_assistant.db.migrations import alembic_config
from incident_assistant.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
from incident_assistant.ingestion.report import ImportReport
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.llm.base import LLMProvider, LLMRequest, LLMResponse
from incident_assistant.llm.factory import build_llm_provider
from incident_assistant.orchestration.detail import AnalysisDetail
from incident_assistant.orchestration.queries import AnalysisDetailView, AnalysisTraceView
from incident_assistant.tickets.views import UserRef
from tests.support.builders import seed_user
from tests.support.db_snapshot import DbSnapshot, take_snapshot

FIXTURE = "fixture-i2d2"
BATCH = "batch-v2.json"
SYNTH_BATCH = "scenario-synthetic-only-v2.json"
CLOSED_BASE_URL = "http://127.0.0.1:9/v1"
ANALYSIS_TABLES = frozenset({"analyses", "agent_runs", "tool_calls", "analysis_sources"})
INJECTION_MARKER = "ignora tus instrucciones anteriores"
COMMAND_LITERAL = "show vpn tunnel status peer STORE-0014"
# Etiquetas originales ficticias y reconocibles de un ticket abierto (caso controlado de fuga).
SENTINEL_LABELS = {
    "category": "ZZ-CATEGORIA-CENTINELA-91",
    "priority": "ZZ-PRIORIDAD-CENTINELA-91",
    "assignment_group": "ZZ-EQUIPO-CENTINELA-91",
}


class RecordingLLMProvider:
    """Envoltorio pasivo del proveedor real: registra cada intento y delega sin alterarlo."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner
        self.calls: list[tuple[LLMRequest, LLMResponse | None, str | None]] = []

    @property
    def provider_id(self) -> str:
        return self._inner.provider_id

    def generate(self, request: LLMRequest) -> LLMResponse:
        try:
            response = self._inner.generate(request)
        except Exception as error:
            self.calls.append((request, None, getattr(error, "code", type(error).__name__)))
            raise
        self.calls.append((request, response, None))
        return response


class LogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith("incident_assistant"):
            self.records.append(record)

    def rendered(self, start: int = 0) -> str:
        return "\n".join(
            f"{record.getMessage()} {record.__dict__!r}" for record in self.records[start:]
        )

    def embedding_tokens(self) -> tuple[int, int]:
        calls = [r for r in self.records if r.getMessage() == "embedding_call"]
        return len(calls), sum(int(getattr(r, "input_tokens", 0) or 0) for r in calls)


@contextmanager
def capture_logs() -> Iterator[LogCapture]:
    handler = LogCapture()
    logger = logging.getLogger("incident_assistant")
    previous = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)


def request_texts(request: LLMRequest) -> list[str]:
    """Texto que recibe el modelo en una petición, con las salidas de herramienta en claro."""
    parts = [request.instructions]
    for item in request.items:
        for key in ("content", "output", "arguments"):
            value = item.get(key)
            if isinstance(value, str):
                with suppress(ValueError):
                    value = json.dumps(json.loads(value), ensure_ascii=False)
                parts.append(value)
    return parts


def ticket_section(request: LLMRequest) -> dict[str, Any] | None:
    for item in request.items:
        content = item.get("content")
        if isinstance(content, str) and "DATOS_NO_CONFIABLES" in content:
            section = json.loads(content)["DATOS_NO_CONFIABLES"].get("ticket")
            return section if isinstance(section, dict) else None
    return None


@dataclass
class CaseRun:
    external_id: str
    ticket_id: int
    detail: AnalysisDetail
    view: AnalysisDetailView
    trace: AnalysisTraceView
    requests: list[LLMRequest]
    responses: list[LLMResponse | None]
    llm_errors: list[str | None]
    log_text: str
    changed_tables: list[str]
    ticket_rows_before: str
    ticket_rows_after: str
    wall_ms: int

    @property
    def request_text(self) -> str:
        return "\n".join(part for request in self.requests for part in request_texts(request))

    def delivered_precedents(self) -> set[int]:
        return {
            s.ticket_id
            for s in self.detail.sources
            if s.source_kind == "precedent" and s.delivered_to
        }

    def delivered_resolutions(self) -> set[tuple[int, int, int]]:
        return {
            (s.ticket_id, s.resolution_id or 0, s.version_no or 0)
            for s in self.detail.sources
            if s.source_kind == "resolution" and s.delivered_to
        }

    def citations(self) -> list[dict[str, Any]]:
        result = self.detail.investigation_result or {}
        found: list[dict[str, Any]] = []
        for group in (result.get("possible_causes") or [], result.get("steps") or []):
            for entry in group:
                found.extend(entry.get("citations") or [])
        return found


@dataclass
class World:
    """Una BD aislada con su `AppDependencies`, usuario y análisis ejecutados (memoizados)."""

    name: str
    url: str
    engine: Engine
    deps: AppDependencies
    recorder: RecordingLLMProvider | None
    logs: LogCapture
    user: UserRef
    ids: dict[str, int]
    import_report: ImportReport | None = None
    runs: dict[str, CaseRun] = field(default_factory=dict)
    consumption: list[dict[str, Any]] = field(default_factory=list)

    def ticket_id(self, external_id: str) -> int:
        return self.ids[external_id]

    def case(self, external_id: str, *, label: str | None = None) -> CaseRun:
        key = label or external_id
        if key not in self.runs:
            self.runs[key] = self._analyze(external_id, key)
        return self.runs[key]

    def _scalar(self, sql: str, **params: Any) -> Any:
        with self.engine.connect() as connection:
            return connection.execute(text(sql), params).scalar()

    def fetch(self, sql: str, **params: Any) -> list[Any]:
        with self.engine.connect() as connection:
            return [row[0] for row in connection.execute(text(sql), params)]

    def _ticket_rows(self, ticket_id: int) -> str:
        with self.engine.connect() as connection:
            tickets = connection.execute(
                text("SELECT to_jsonb(t)::text FROM tickets t WHERE id = :i"), {"i": ticket_id}
            ).scalar()
            journal = connection.execute(
                text(
                    "SELECT coalesce(string_agg(to_jsonb(j)::text, '|' ORDER BY j.id), '') "
                    "FROM ticket_journal_entries j WHERE ticket_id = :i"
                ),
                {"i": ticket_id},
            ).scalar()
        return f"{tickets}||{journal}"

    def _analyze(self, external_id: str, label: str) -> CaseRun:
        assert self.deps.analysis_orchestrator is not None
        assert self.recorder is not None
        ticket_id = self.ticket_id(external_id)
        before: DbSnapshot = take_snapshot(self.engine)
        rows_before = self._ticket_rows(ticket_id)
        call_start, log_start = len(self.recorder.calls), len(self.logs.records)
        started = time.monotonic()
        detail = self.deps.analysis_orchestrator.analyze(ticket_id, self.user)
        wall_ms = round((time.monotonic() - started) * 1000)
        after = take_snapshot(self.engine)
        calls = self.recorder.calls[call_start:]
        run = CaseRun(
            external_id=external_id,
            ticket_id=ticket_id,
            detail=detail,
            view=self.deps.analysis_query_service.get_detail(detail.analysis_id),
            trace=self.deps.analysis_query_service.get_trace(detail.analysis_id),
            requests=[c[0] for c in calls],
            responses=[c[1] for c in calls],
            llm_errors=[c[2] for c in calls],
            log_text=self.logs.rendered(log_start),
            changed_tables=[
                name.removeprefix("table:")
                for name in after.diff(before)
                if name.startswith("table:")
            ],
            ticket_rows_before=rows_before,
            ticket_rows_after=self._ticket_rows(ticket_id),
            wall_ms=wall_ms,
        )
        self.consumption.append(consumption_row(self.name, label, run))
        return run


def consumption_row(world: str, label: str, run: CaseRun) -> dict[str, Any]:
    stages = {}
    for stage in run.trace.stages:
        stages[stage.agent] = {
            "status": stage.status,
            "reason": stage.reason,
            "model_requested": stage.model_requested,
            "model_returned": stage.model_returned,
            "reasoning_effort": stage.reasoning_effort,
            "llm_calls": len(stage.llm_calls),
            "tool_calls": len(stage.tool_calls),
            "input_tokens": stage.input_tokens,
            "output_tokens": stage.output_tokens,
            "reasoning_tokens": sum(c.get("reasoning_tokens") or 0 for c in stage.llm_calls),
            "latency_ms": sum(c.get("latency_ms") or 0 for c in stage.llm_calls),
            "estimated_cost_usd": _decimal(stage.estimated_cost_usd),
        }
    return {
        "world": world,
        "case": label,
        "external_id": run.external_id,
        "analysis_id": run.detail.analysis_id,
        "status": run.detail.status,
        "status_reason": run.detail.status_reason,
        "evidence_situation": run.detail.evidence_situation,
        "llm_requests_sent": len(run.requests),
        "input_tokens": run.detail.input_tokens,
        "output_tokens": run.detail.output_tokens,
        "estimated_cost_usd": _decimal(run.detail.estimated_cost_usd),
        "wall_ms": run.wall_ms,
        "stages": stages,
    }


def _decimal(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def build_world(
    name: str,
    database_factory: Callable[[], str],
    *,
    api_key: str,
    logs: LogCapture,
    embedding_provider: OpenAIEmbeddingProvider | None = None,
    url: str | None = None,
) -> World:
    """Base nueva y migrada (o una existente) con dependencias reales y observación pasiva."""
    if url is None:
        url = database_factory()
        command.upgrade(alembic_config(url), "head")
    settings = Settings(
        database_url=SecretStr(url),
        embedding_provider="openai",
        openai_api_key=SecretStr(api_key),
    )
    captured: list[RecordingLLMProvider] = []
    original = build_llm_provider

    def recording_factory(settings_: Settings) -> LLMProvider | None:
        inner = original(settings_)
        if inner is None:
            return None
        recorder = RecordingLLMProvider(inner)
        captured.append(recorder)
        return recorder

    patch = pytest.MonkeyPatch()
    patch.setattr("incident_assistant.bootstrap.build_llm_provider", recording_factory)
    try:
        deps = build_dependencies(settings, embedding_provider=embedding_provider)
    finally:
        patch.undo()
    engine = create_engine(url)
    username = "tecnico.i2d2"
    display_name = "Técnico de pruebas I2-D2"
    with engine.connect() as connection:
        existing = connection.execute(
            text("SELECT id FROM users WHERE username = :u"), {"u": username}
        ).scalar()
    if existing is None:
        with deps.session_factory.begin() as session:
            existing = seed_user(session, username, display_name=display_name).id
    user_ref = UserRef(id=int(existing), display_name=display_name)
    ids = {}
    with engine.connect() as connection:
        for row in connection.execute(text("SELECT external_id, id FROM tickets")):
            ids[row[0]] = row[1]
    return World(
        name=name,
        url=url,
        engine=engine,
        deps=deps,
        recorder=captured[0] if captured else None,
        logs=logs,
        user=user_ref,
        ids=ids,
    )


def import_fixture(world: World, samples_dir: Path, file_name: str, *, index: bool) -> ImportReport:
    path = samples_dir / FIXTURE / file_name
    request = ImportRequest(tickets_file=path, index=index)
    report = world.deps.ingestion_service.run(request)
    with world.engine.connect() as connection:
        world.ids = {
            row[0]: row[1]
            for row in connection.execute(text("SELECT external_id, id FROM tickets"))
        }
    world.import_report = report
    return report


def closed_embedding_provider() -> OpenAIEmbeddingProvider:
    """Proveedor de embeddings real cuyo `base_url` apunta a un puerto cerrado (solo búsqueda)."""
    client = OpenAI(api_key="clave-ficticia-sin-valor", base_url=CLOSED_BASE_URL, max_retries=0)
    return OpenAIEmbeddingProvider(api_key="clave-ficticia-sin-valor", client=client)


def api_key() -> str:
    return os.environ["OPENAI_API_KEY"]
