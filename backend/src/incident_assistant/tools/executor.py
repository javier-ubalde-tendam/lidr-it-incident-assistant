"""`ToolExecutor`: reglas y guardrails de las herramientas, en el orden del contrato (§3; T019).

Orden de las reglas para cada invocación del modelo (nada de lo que pida el modelo se ejecuta sin
pasar por todas):

1. **Nombre**: desconocido ⇒ `rejected_unknown_tool` (traza con el valor fijo `unknown`: nunca un
   nombre arbitrario); no autorizado para el agente ⇒ `rejected_unauthorized`.
2. **Argumentos** (Pydantic estricto): inválidos ⇒ `rejected_invalid_arguments`; el modelo recibe el
   campo y el código de validación, sin eco de valores, y los argumentos no se persisten.
3. **Alcance** de los identificadores (`EvidenceRegistry`): `rejected_out_of_scope`.
4. **Límites**: exceso de llamadas o plazo insuficiente para el presupuesto de la herramienta ⇒
   `rejected_limit`.
5. **Ejecución** con presupuesto temporal (`statement_timeout` = mínimo entre el timeout de las
   consultas y el tiempo restante). Los fallos se traducen a un `error_code` de **catálogo
   cerrado** y se devuelven al modelo como error codificado, nunca como resultado vacío.
6. **Entrega**: todo texto se protege con `DataProtector.anonymize_for_external` de forma
   recursiva, el resultado se trunca por elementos completos a `TOOL_RESULT_MAX_CHARS` y solo lo
   efectivamente entregado se registra como evidencia citable.

Toda invocación (aceptada o rechazada) cuenta en los límites de la etapa y deja una traza; los
errores inesperados se registran solo con tipo y origen (FR-020, FR-029).
"""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, get_args, get_origin

from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError

from incident_assistant.db.session import StatementBudgetExhausted, is_statement_timeout
from incident_assistant.llm.base import ToolCallRequest, ToolDefinition
from incident_assistant.logging_setup import unexpected_error_fields
from incident_assistant.orchestration.audit import ToolCallTrace
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.run import AnalysisRun, ToolCallRecord
from incident_assistant.protection.protector import DataProtector
from incident_assistant.protection.recursive import protect_texts
from incident_assistant.tools.contracts import (
    KNOWN_TOOLS,
    MAX_DELIVERED_PRECEDENTS,
    TOOL_MATRIX,
    UNKNOWN_TOOL,
    GetTicketArgs,
    GetTicketHistoryArgs,
    GetTicketResolutionsArgs,
    ResolutionData,
    SimilarTicketData,
    ToolArguments,
    ToolSpec,
    tool_definitions,
)
from incident_assistant.tools.implementations import (
    RetrievedResolution,
    ToolContext,
    ToolFailure,
    ToolImplementations,
)
from incident_assistant.tools.truncation import FitResult, ResultTooLarge, fit_payload, to_json

logger = logging.getLogger(__name__)

TOOL_CALL_EVENT = "tool_call"
ToolOutcome = Literal[
    "executed",
    "rejected_unknown_tool",
    "rejected_unauthorized",
    "rejected_out_of_scope",
    "rejected_invalid_arguments",
    "rejected_limit",
    "failed",
]
# Catálogo cerrado de códigos de error de herramientas (`tool_calls.error_code`).
ERROR_CODES = frozenset(
    {
        "unknown_tool",
        "unauthorized_tool",
        "invalid_arguments",
        "out_of_scope",
        "call_limit",
        "stage_timeout",
        "ticket_not_found",
        "search_unavailable",
        "db_timeout",
        "database_error",
        "tool_not_available",
        "result_too_large",
        "internal_error",
    }
)
MAX_REPORTED_FIELDS = 10


@dataclass(frozen=True)
class ToolResultEnvelope:
    call_id: str
    tool_name: str  # nombre del catálogo o `unknown`
    outcome: ToolOutcome
    result_status: str | None
    payload_json: str  # protegido y truncado; es lo que se envía al modelo
    error_code: str | None


@dataclass(frozen=True)
class _Truncation:
    lists: tuple[str, ...] = ()
    text_fields: tuple[str, ...] = ()


_TRUNCATION = {
    "get_ticket": _Truncation(text_fields=("description", "summary")),
    "get_ticket_history": _Truncation(lists=("entries",), text_fields=("content",)),
    "get_catalog": _Truncation(lists=("categories", "priorities", "teams")),
    "search_similar_tickets": _Truncation(lists=("results",), text_fields=("excerpt",)),
    "get_ticket_resolutions": _Truncation(
        lists=("resolutions",),
        text_fields=("solution_text", "diagnosis", "steps_text", "notes"),
    ),
}


@dataclass(frozen=True)
class _Resolution:
    tool_name: str
    outcome: ToolOutcome
    error_code: str | None = None
    result_status: str | None = None
    payload: str = ""
    arguments: dict[str, Any] | None = None
    result_count: int | None = None
    cache_hit: bool = False
    embedding_requests: int = 0


def sanitized_arguments(arguments: ToolArguments) -> dict[str, Any]:
    """Argumentos ya validados para la traza: enteros, booleanos y enumeraciones tal cual; los
    textos libres se sustituyen por su longitud (`{"chars": n}`)."""
    sanitized: dict[str, Any] = {}
    for name, info in type(arguments).model_fields.items():
        value = getattr(arguments, name)
        if isinstance(value, str) and not _is_enumeration(info.annotation):
            sanitized[name] = {"chars": len(value)}
        else:
            sanitized[name] = value
    return sanitized


def _ticket_argument(arguments: dict[str, Any] | None) -> int | None:
    value = arguments.get("ticket_id") if arguments else None
    return value if isinstance(value, int) else None


def _is_enumeration(annotation: Any) -> bool:
    if get_origin(annotation) is Literal:
        return True
    return any(get_origin(arg) is Literal for arg in get_args(annotation))


def _error_payload(code: str, fields: list[dict[str, str]] | None = None) -> str:
    error: dict[str, Any] = {"code": code}
    if fields:
        error["fields"] = fields
    return to_json({"error": error})


class ToolExecutor:
    def __init__(
        self,
        *,
        implementations: ToolImplementations,
        specs: dict[str, ToolSpec],
        protector: DataProtector,
        result_max_chars: int,
        db_timeout_seconds: float,
        embedding_timeout_seconds: float,
    ) -> None:
        self._implementations = implementations
        self._specs = specs
        self._protector = protector
        self._result_max_chars = result_max_chars
        self._db_timeout_seconds = db_timeout_seconds
        self._embedding_timeout_seconds = embedding_timeout_seconds

    def definitions(self, allowed: frozenset[str] | set[str]) -> list[ToolDefinition]:
        """Definiciones con esquema estricto de las herramientas autorizadas e implementadas."""
        return tool_definitions(self._specs, allowed)

    def execute(
        self, agent: str, call: ToolCallRequest, run: AnalysisRun, deadline: Deadline
    ) -> ToolResultEnvelope:
        started_at = datetime.now(UTC)
        started = time.monotonic()
        stage = run.stage(agent)
        prior_calls = stage.calls
        stage.calls += 1
        resolution = self._resolve(agent, call, run, deadline, prior_calls)
        duration_ms = round((time.monotonic() - started) * 1000)
        trace = ToolCallTrace(
            seq=prior_calls + 1,
            tool_name=resolution.tool_name,
            outcome=resolution.outcome,
            error_code=resolution.error_code,
            arguments=resolution.arguments,
            result_status=resolution.result_status,
            result_count=resolution.result_count,
            cache_hit=resolution.cache_hit,
            embedding_requests=resolution.embedding_requests,
            started_at=started_at,
            duration_ms=duration_ms,
        )
        run.audit.record_tool_call(run.analysis_id, run.execution_token, agent, trace)
        if resolution.outcome == "executed":
            stage.executed += 1
        stage.records.append(
            ToolCallRecord(
                resolution.tool_name,
                resolution.outcome,
                resolution.result_status,
                _ticket_argument(resolution.arguments),
            )
        )
        self._log(run, agent, resolution, duration_ms)
        return ToolResultEnvelope(
            call_id=call.call_id,
            tool_name=resolution.tool_name,
            outcome=resolution.outcome,
            result_status=resolution.result_status,
            payload_json=resolution.payload,
            error_code=resolution.error_code,
        )

    # --- Reglas 1–4 -------------------------------------------------------------------------------

    def _resolve(
        self, agent: str, call: ToolCallRequest, run: AnalysisRun, deadline: Deadline, prior: int
    ) -> _Resolution:
        if call.name not in KNOWN_TOOLS:
            return self._rejection(UNKNOWN_TOOL, "rejected_unknown_tool", "unknown_tool")
        name = call.name
        if name not in TOOL_MATRIX.get(agent, frozenset()):
            return self._rejection(name, "rejected_unauthorized", "unauthorized_tool")
        spec = self._specs.get(name)
        if spec is None:  # autorizada pero sin especificación registrada: fallo con código fijo
            return self._rejection(name, "failed", "tool_not_available")
        try:
            arguments = spec.arguments.model_validate_json(call.arguments_json.strip() or "{}")
        except ValidationError as error:
            fields = _reported_fields(error, spec.arguments)
            return _Resolution(
                name,
                "rejected_invalid_arguments",
                "invalid_arguments",
                payload=_error_payload("invalid_arguments", fields),
            )
        sanitized = sanitized_arguments(arguments)
        if (
            spec.ticket_scoped
            and isinstance(arguments, GetTicketArgs | GetTicketHistoryArgs)
            and not run.registry.in_scope(agent, arguments.ticket_id)
        ) or (
            spec.resolution_scoped
            and isinstance(arguments, GetTicketResolutionsArgs)
            and not run.registry.in_precedent_scope(agent, arguments.ticket_id)
        ):
            return self._rejection(name, "rejected_out_of_scope", "out_of_scope", sanitized)
        stage = run.stage(agent)
        if prior >= stage.max_tool_calls:
            return self._rejection(name, "rejected_limit", "call_limit", sanitized)
        required = self._embedding_timeout_seconds if spec.uses_embeddings else 0.0
        if not deadline.has_budget(required):
            return self._rejection(name, "rejected_limit", "stage_timeout", sanitized)
        return self._execute(agent, name, arguments, sanitized, run, deadline)

    @staticmethod
    def _rejection(
        name: str,
        outcome: ToolOutcome,
        code: str,
        arguments: dict[str, Any] | None = None,
    ) -> _Resolution:
        return _Resolution(name, outcome, code, payload=_error_payload(code), arguments=arguments)

    # --- Reglas 5 y 6 ---------------------------------------------------------------------------

    def _execute(
        self,
        agent: str,
        name: str,
        arguments: ToolArguments,
        sanitized: dict[str, Any],
        run: AnalysisRun,
        deadline: Deadline,
    ) -> _Resolution:
        context = ToolContext(
            agent=agent,
            analyzed_ticket_id=run.ticket_id,
            statement_budget=lambda: deadline.bound(self._db_timeout_seconds),
            cache=run.registry,
        )
        try:
            output = self._implementations.run(name, arguments, context)
            data = output.result.model_dump(mode="python")
            if name == "search_similar_tickets":
                data = self._cap_precedents(agent, run, data)
            fit = self._deliver(name, data)
        except ToolFailure as failure:
            return self._failure(
                name,
                failure.code,
                sanitized,
                result_status=failure.result_status,
                embedding_requests=failure.embedding_requests,
            )
        except ResultTooLarge:
            return self._failure(name, "result_too_large", sanitized)
        except StatementBudgetExhausted:
            return self._failure(name, "stage_timeout", sanitized)
        except DBAPIError as error:
            code = "db_timeout" if is_statement_timeout(error) else "database_error"
            return self._failure(name, code, sanitized)
        except Exception as error:
            logger.error("tool_unexpected_error", extra=unexpected_error_fields(error))
            return self._failure(name, "internal_error", sanitized)
        if name == "search_similar_tickets":
            self._register_search(agent, run, output.retrieved, fit)
        elif name == "get_ticket_resolutions":
            self._register_resolutions(agent, run, output.retrieved_resolutions, fit)
        rule = _TRUNCATION[name]
        count = (
            sum(len(fit.payload[key]) for key in rule.lists) if rule.lists else output.result_count
        )
        return _Resolution(
            name,
            "executed",
            result_status=output.result_status,
            payload=to_json(fit.payload),
            arguments=sanitized,
            result_count=count,
            cache_hit=output.cache_hit,
            embedding_requests=output.embedding_requests,
        )

    def _deliver(self, name: str, data: dict[str, Any]) -> FitResult:
        """Protege todo texto (recursivamente) y trunca por elementos completos."""
        protected = protect_texts(self._protector, data)
        rule = _TRUNCATION[name]
        return fit_payload(
            protected, self._result_max_chars, lists=rule.lists, text_fields=rule.text_fields
        )

    @staticmethod
    def _register_search(
        agent: str,
        run: AnalysisRun,
        retrieved: tuple[SimilarTicketData, ...],
        fit: FitResult,
    ) -> None:
        """Solo lo entregado (protegido y truncado) es evidencia citable de este agente."""
        results = fit.payload["results"]
        delivered = [SimilarTicketData.model_validate(item) for item in results]
        trimmed_ids = {results[index]["ticket_id"] for index in fit.trimmed.get("results", ())}
        run.registry.record_retrieved(agent, retrieved)
        run.registry.record_delivered(agent, delivered, truncated=trimmed_ids)

    @staticmethod
    def _cap_precedents(agent: str, run: AnalysisRun, data: dict[str, Any]) -> dict[str, Any]:
        """Límite acumulado de antecedentes **distintos** entregados al agente en toda la etapa.

        Los ya entregados (búsquedas repetidas o recuperadas de caché) pasan sin gastar cupo; los
        nuevos solo hasta completarlo. Los omitidos quedan recuperados pero no entregados (no
        citables) y el resultado sigue siendo `results` (`truncated`): nunca `no_results`.
        """
        limit = MAX_DELIVERED_PRECEDENTS.get(agent)
        if limit is None:
            return data
        delivered = run.registry.delivered_ticket_ids(agent)
        slots = limit - len(delivered)
        kept: list[dict[str, Any]] = []
        for item in data["results"]:
            if item["ticket_id"] in delivered:
                kept.append(item)
            elif slots > 0:
                kept.append(item)
                slots -= 1
        if len(kept) == len(data["results"]):
            return data
        return {**data, "results": kept, "truncated": True}

    @staticmethod
    def _register_resolutions(
        agent: str,
        run: AnalysisRun,
        retrieved: tuple[RetrievedResolution, ...],
        fit: FitResult,
    ) -> None:
        """Solo las versiones entregadas (protegidas y truncadas) son evidencia citable."""
        run.registry.record_resolutions_retrieved(agent, (r.version_id for r in retrieved))
        if not retrieved:
            return
        items = fit.payload["resolutions"]
        delivered = [ResolutionData.model_validate(item) for item in items]
        version_ids = {(r.data.resolution_id, r.data.version_no): r.version_id for r in retrieved}
        trimmed = {items[index]["resolution_id"] for index in fit.trimmed.get("resolutions", ())}
        run.registry.record_resolutions_delivered(
            agent,
            retrieved[0].ticket_id,
            [(version_ids[(d.resolution_id, d.version_no)], d) for d in delivered],
            truncated=trimmed,
        )

    @staticmethod
    def _failure(
        name: str,
        code: str,
        arguments: dict[str, Any],
        *,
        result_status: str | None = None,
        embedding_requests: int = 0,
    ) -> _Resolution:
        return _Resolution(
            name,
            "failed",
            code,
            result_status=result_status,
            payload=_error_payload(code),
            arguments=arguments,
            embedding_requests=embedding_requests,
        )

    @staticmethod
    def _log(run: AnalysisRun, agent: str, resolution: _Resolution, duration_ms: int) -> None:
        logger.info(
            TOOL_CALL_EVENT,
            extra={
                "analysis_id": run.analysis_id,
                "agent": agent,
                "tool": resolution.tool_name,
                "outcome": resolution.outcome,
                "error_code": resolution.error_code,
                "duration_ms": duration_ms,
            },
        )


def _reported_fields(error: ValidationError, model: type[ToolArguments]) -> list[dict[str, str]]:
    """Campo y código de cada fallo de validación, sin eco de valores ni de claves del modelo."""
    known = set(model.model_fields)
    fields: list[dict[str, str]] = []
    for item in error.errors(include_url=False, include_context=False, include_input=False):
        location = item["loc"]
        known_field = bool(location) and str(location[0]) in known
        name = str(location[0]) if known_field else ("unknown" if location else "")
        entry = {"field": name, "code": item["type"]}
        if entry not in fields:
            fields.append(entry)
    return fields[:MAX_REPORTED_FIELDS]
