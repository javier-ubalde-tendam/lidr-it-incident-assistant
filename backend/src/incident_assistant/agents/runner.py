"""`AgentRunner`: motor común del bucle de agente (research R-03; T021).

Usado por Triage y, después, por el Investigador. Interactúa **solo** con `LLMProvider` y
`ToolExecutor`: el modelo elige la herramienta y sus argumentos (function calling real) y la
aplicación autoriza, valida y ejecuta. Por iteración:

1. se comprueban, **antes** de cualquier llamada, el plazo (de etapa y global), el límite de
   iteraciones y el tamaño acumulado de la entrada; agotados, la etapa termina `limit_reached` sin
   llamadas adicionales;
2. se llama al modelo con `tool_choice=required` solo hasta recibir la primera respuesta y `auto`
   después, con `timeout = min(LLM_TIMEOUT_SECONDS, plazo restante)`. Los reintentos son explícitos
   (como máximo `LLM_MAX_ATTEMPTS` intentos, solo ante `LLMProviderUnavailable` y solo si caben en
   plazo y límites); **cada intento** se traza en `llm_calls` y cuenta como iteración;
3. las llamadas a herramientas se ejecutan por `ToolExecutor` y su resultado (o error codificado)
   vuelve al modelo como `function_call_output` asociado a su `call_id`; los elementos opacos de la
   respuesta (razonamiento cifrado) se reenvían sin interpretarlos;
4. una salida final se valida (esquema → herramienta ejecutada → reglas deterministas). Una salida
   estructuralmente válida **sin** ninguna herramienta ejecutada no completa la etapa. Un fallo
   permite **una** iteración de reparación con un código fijo (sin texto sensible); si persiste, la
   etapa es `failed`, o `limit_reached` si la reparación ya no cabe en los límites.

Un `rejected_limit` del `ToolExecutor` (llamadas o plazo) termina la etapa `limit_reached`. No se
reintenta, repara ni llama fuera de estos límites. Las trazas contienen solo recuentos y códigos
fijos, nunca prompts, conversaciones ni respuestas.
"""

import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, ValidationError

from incident_assistant.agents.spec import (
    AgentSpec,
    LLMCallTrace,
    StageOutcome,
    StageStatus,
    ValidationReport,
    ValidationUnavailable,
)
from incident_assistant.llm.base import (
    LLMItem,
    LLMProvider,
    LLMProviderError,
    LLMProviderNotConfigured,
    LLMProviderRejected,
    LLMProviderUnavailable,
    LLMRequest,
    LLMResponse,
    OutputSchema,
    ToolCallRequest,
    ToolChoice,
    ToolDefinition,
    message_item,
    tool_output_item,
)
from incident_assistant.llm.pricing import ModelPricing, estimate_cost
from incident_assistant.llm.schema import strict_json_schema
from incident_assistant.orchestration.context import AgentContext
from incident_assistant.orchestration.deadline import Deadline
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.protection.protector import DataProtector
from incident_assistant.protection.recursive import protect_texts
from incident_assistant.tools.executor import ToolExecutor

logger = logging.getLogger(__name__)

AGENT_STAGE_EVENT = "agent_stage"
REPAIR_HINTS = {
    "tools_not_used": "Antes de responder debes usar al menos una herramienta autorizada.",
    "invalid_output": "La salida no cumple el esquema JSON indicado.",
    "search_not_executed": "Debes ejecutar la búsqueda de tickets similares antes de responder.",
    "relevance_verdicts_missing": (
        "Falta un veredicto de relevancia, coherente y único, para cada antecedente entregado."
    ),
    "resolution_lookup_pending": (
        "Faltan las resoluciones de antecedentes relevantes: consúltalas con la herramienta "
        "correspondiente, o la consulta falló y debes repetirla."
    ),
    "invalid_citations": (
        "Hay citas que no corresponden a evidencia que te hayan entregado, pasos sin cita a una "
        "resolución entregada o pasos apoyados en resoluciones sintéticas sin revisar, que no "
        "fundamentan pasos. Cita solo lo recibido, con versiones exactas."
    ),
    "quote_not_literal": (
        "Hay una referencia que no es un fragmento literal de una fuente citada y entregada."
    ),
    "generated_command": (
        "No generes comandos ni código: solo puedes mostrar fragmentos literales de fuentes "
        "citadas y entregadas."
    ),
    "explanation_required": (
        "Con evidencia insuficiente debes explicarlo en la explicación y no proponer pasos."
    ),
}
GENERIC_REPAIR_HINT = "La salida no cumple las reglas de validación."


@dataclass(frozen=True)
class _Problem:
    code: str  # código fijo que se comunica al modelo en la reparación
    failure_reason: str  # `agent_runs.reason` si la reparación no basta
    detail: str | None = None


def _repair_message(code: str, detail: str | None = None) -> LLMItem:
    hint = REPAIR_HINTS.get(code, GENERIC_REPAIR_HINT)
    suffix = f" {detail}" if detail else ""
    return message_item(
        "user",
        f"REPARACION codigo={code}. {hint}{suffix} Responde de nuevo solo con el esquema, sin "
        "texto adicional.",
    )


def _input_chars(instructions: str, items: Sequence[LLMItem]) -> int:
    return len(instructions) + sum(
        len(json.dumps(i, ensure_ascii=False, default=str)) for i in items
    )


def _protect_arguments(protector: DataProtector, raw: str) -> str:
    """Argumentos de una llamada generada por el modelo, con sus textos protegidos.

    Si no cambia nada se conserva el JSON original byte a byte.
    """
    try:
        parsed = json.loads(raw)
    except ValueError:
        return protector.anonymize_for_external(raw).text
    protected = protect_texts(protector, parsed)
    return raw if protected == parsed else json.dumps(protected, ensure_ascii=False)


def _protect_continuation(protector: DataProtector, item: LLMItem) -> LLMItem:
    """Elemento de continuación reenviado al modelo: protege los textos que generó el propio
    modelo (argumentos de llamadas y mensajes) y deja intactos los elementos opacos
    (razonamiento cifrado), que no son texto de la aplicación."""
    kind = item.get("type")
    if kind == "function_call" and isinstance(item.get("arguments"), str):
        return {**item, "arguments": _protect_arguments(protector, item["arguments"])}
    content = item.get("content")
    if kind == "message" and isinstance(content, list):
        parts = [
            {**part, "text": protector.anonymize_for_external(part["text"]).text}
            if isinstance(part, Mapping) and isinstance(part.get("text"), str)
            else part
            for part in content
        ]
        return {**item, "content": parts}
    return item


def _failure_reason(error: LLMProviderError) -> str:
    if isinstance(error, LLMProviderUnavailable):
        return "llm_unavailable"
    if isinstance(error, LLMProviderRejected):
        return "llm_rejected"
    if isinstance(error, LLMProviderNotConfigured):
        return "llm_not_configured"
    return "llm_error"


class AgentRunner:
    def __init__(
        self,
        provider: LLMProvider,
        executor: ToolExecutor,
        *,
        protector: DataProtector,
        llm_timeout_seconds: float,
        llm_max_attempts: int,
        pricing: Mapping[str, ModelPricing],
    ) -> None:
        self._provider = provider
        self._executor = executor
        self._protector = protector
        self._llm_timeout_seconds = llm_timeout_seconds
        self._llm_max_attempts = llm_max_attempts
        self._pricing = pricing

    def run(
        self,
        spec: AgentSpec,
        context: AgentContext,
        run: AnalysisRun,
        deadline: Deadline,
        validator: Callable[[BaseModel], ValidationReport],
    ) -> StageOutcome:
        return _StageRun(self, spec, run, deadline).execute(context, validator)


class _StageRun:
    """Estado mutable de una ejecución de etapa: contadores, trazas y acumulados."""

    def __init__(
        self, runner: AgentRunner, spec: AgentSpec, run: AnalysisRun, deadline: Deadline
    ) -> None:
        self._runner = runner
        self._spec = spec
        self._run = run
        self._deadline = deadline
        self._stage = run.start_stage(spec.name, max_tool_calls=spec.limits.max_tool_calls)
        self._iterations = 0
        self._repair_attempts = 0
        self._llm_calls: list[LLMCallTrace] = []
        self._input_tokens = 0
        self._output_tokens = 0
        self._cost = Decimal(0)
        self._priced = spec.model in runner._pricing
        self._model_returned: str | None = None
        self._validation: ValidationReport | None = None

    # --- Bucle ----------------------------------------------------------------------------------

    def execute(
        self, context: AgentContext, validator: Callable[[BaseModel], ValidationReport]
    ) -> StageOutcome:
        if context.limit_reason is not None:
            return self._outcome("limit_reached", context.limit_reason)
        spec = self._spec
        items: list[LLMItem] = list(context.initial_items)
        tools = self._runner._executor.definitions(spec.allowed_tools)
        schema = OutputSchema(f"{spec.name}_output", strict_json_schema(spec.output_model))
        awaiting_first_response = True
        while True:
            limit = self._limit(context.instructions, items)
            if limit is not None:
                return self._outcome("limit_reached", limit)
            choice: ToolChoice = "required" if awaiting_first_response else "auto"
            generated = self._generate(context.instructions, items, tools, schema, choice)
            if isinstance(generated, StageOutcome):
                return generated
            awaiting_first_response = False
            items.extend(
                _protect_continuation(self._runner._protector, item)
                for item in generated.continuation
            )
            if generated.tool_calls:
                stopped = self._run_tools(generated.tool_calls, items)
                if stopped is not None:
                    return stopped
                continue
            try:
                checked = self._check_output(generated, validator)
            except ValidationUnavailable as unavailable:
                return self._outcome("failed", unavailable.reason)
            if isinstance(checked, BaseModel):
                return self._outcome("completed", None, checked)
            if self._repair_attempts >= spec.limits.max_repair_attempts:
                return self._outcome("failed", checked.failure_reason)
            self._repair_attempts += 1
            self._stage.repairs = self._repair_attempts
            items.append(_repair_message(checked.code, checked.detail))

    def _limit(self, instructions: str, items: Sequence[LLMItem]) -> str | None:
        """Límite alcanzado antes de una llamada (plazo, iteraciones o entrada acumulada)."""
        if self._deadline.expired:
            return self._time_reason()
        if self._iterations >= self._spec.limits.max_iterations:
            return "max_iterations"
        if _input_chars(instructions, items) > self._spec.limits.stage_max_input_chars:
            return "context_budget"
        return None

    def _time_reason(self) -> str:
        return "analysis_timeout" if self._deadline.global_expired else "stage_timeout"

    # --- Llamada al modelo con reintentos explícitos -------------------------------------------

    def _generate(
        self,
        instructions: str,
        items: Sequence[LLMItem],
        tools: Sequence[ToolDefinition],
        schema: OutputSchema,
        tool_choice: ToolChoice,
    ) -> LLMResponse | StageOutcome:
        runner, spec = self._runner, self._spec
        for attempt in range(1, runner._llm_max_attempts + 1):
            limit = self._limit(instructions, items)
            if limit is not None:
                return self._outcome("limit_reached", limit)
            self._iterations += 1
            request = LLMRequest(
                model=spec.model,
                reasoning_effort=spec.reasoning_effort,
                instructions=instructions,
                items=list(items),
                tools=list(tools),
                tool_choice=tool_choice,
                output_schema=schema,
                max_output_tokens=spec.limits.max_output_tokens,
                timeout_seconds=self._deadline.bound(runner._llm_timeout_seconds),
            )
            started = time.monotonic()
            try:
                response = runner._provider.generate(request)
            except LLMProviderUnavailable as error:
                self._record_error(attempt, started, error)
                if attempt < runner._llm_max_attempts:
                    continue
                return self._outcome("failed", _failure_reason(error))
            except LLMProviderError as error:
                self._record_error(attempt, started, error)
                return self._outcome("failed", _failure_reason(error))
            self._record_success(attempt, response)
            return response
        raise AssertionError("LLM_MAX_ATTEMPTS debe ser positivo")  # pragma: no cover

    def _record_error(self, attempt: int, started: float, error: LLMProviderError) -> None:
        self._llm_calls.append(
            LLMCallTrace(
                seq=len(self._llm_calls) + 1,
                attempt=attempt,
                model_returned=None,
                status="error",
                latency_ms=round((time.monotonic() - started) * 1000),
                input_tokens=0,
                cached_input_tokens=0,
                output_tokens=0,
                reasoning_tokens=0,
                error_code=error.code,
            )
        )

    def _record_success(self, attempt: int, response: LLMResponse) -> None:
        usage = response.usage
        self._llm_calls.append(
            LLMCallTrace(
                seq=len(self._llm_calls) + 1,
                attempt=attempt,
                model_returned=response.model_returned,
                status="ok",
                latency_ms=response.latency_ms,
                input_tokens=usage.input_tokens,
                cached_input_tokens=usage.cached_input_tokens,
                output_tokens=usage.output_tokens,
                reasoning_tokens=usage.reasoning_tokens,
                error_code=None,
            )
        )
        self._input_tokens += usage.input_tokens
        self._output_tokens += usage.output_tokens
        self._model_returned = response.model_returned
        cost = estimate_cost(self._runner._pricing, self._spec.model, usage)
        if cost is not None:
            self._cost += cost

    # --- Herramientas y salida --------------------------------------------------------------------

    def _run_tools(
        self, calls: Sequence[ToolCallRequest], items: list[LLMItem]
    ) -> StageOutcome | None:
        executor = self._runner._executor
        for call in calls:
            envelope = executor.execute(self._spec.name, call, self._run, self._deadline)
            if envelope.outcome == "rejected_limit":
                reason = (
                    "max_tool_calls" if envelope.error_code == "call_limit" else self._time_reason()
                )
                return self._outcome("limit_reached", reason)
            items.append(tool_output_item(call.call_id, envelope.payload_json))
        return None

    def _check_output(
        self, response: LLMResponse, validator: Callable[[BaseModel], ValidationReport]
    ) -> BaseModel | _Problem:
        text = response.output_text
        if response.incomplete_reason is not None or not text:
            return _Problem("invalid_output", "invalid_output")
        try:
            raw = self._spec.output_model.model_validate_json(text)
        except ValidationError:
            return _Problem("invalid_output", "invalid_output")
        # Una herramienta que falla al ejecutarse (p. ej. búsqueda no disponible) también es uso
        # real: sin ello `search_failed` (US3-AS7) quedaría enmascarado como `tools_not_used`.
        if not any(r.outcome in ("executed", "failed") for r in self._stage.records):
            return _Problem("tools_not_used", "tools_not_used")
        report = validator(raw)
        self._validation = report
        if not report.ok:
            return _Problem(report.reason or "invalid_output", report.failure_reason, report.detail)
        return raw

    # --- Resultado ----------------------------------------------------------------------------

    def _outcome(
        self, status: StageStatus, reason: str | None, raw_output: BaseModel | None = None
    ) -> StageOutcome:
        outcome = StageOutcome(
            status=status,
            reason=reason,
            raw_output=raw_output,
            iterations=self._iterations,
            tool_calls=self._stage.calls,
            repair_attempts=self._repair_attempts,
            llm_calls=tuple(self._llm_calls),
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            estimated_cost_usd=self._cost if self._priced else None,
            model_returned=self._model_returned,
            validation=self._validation,
        )
        logger.info(
            AGENT_STAGE_EVENT,
            extra={
                "analysis_id": self._run.analysis_id,
                "agent": self._spec.name,
                "status": status,
                "code": reason,
                "count": self._iterations,
                "input_tokens": self._input_tokens,
                "output_tokens": self._output_tokens,
            },
        )
        return outcome
