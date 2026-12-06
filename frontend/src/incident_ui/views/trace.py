"""Traza técnica, métricas y consumo de un análisis (FR-042; T029).

Solo muestra lo que la API expone sin textos libres: configuración por agente, versiones de
prompt, intentos al modelo, herramientas invocadas, validaciones y tokens. Nunca prompts,
respuestas del proveedor ni contenido del ticket.
"""

from typing import Any

import streamlit as st

from incident_ui.api_client import ApiClient, ApiClientError, NotAuthenticated
from incident_ui.formatting import (
    NOT_AVAILABLE,
    STAGE_NAMES,
    STAGE_STATUS_LABELS,
    escape_markdown,
    format_cost,
    format_duration,
)
from incident_ui.models import AnalysisDetail, AnalysisTrace, JsonObject, TraceStage
from incident_ui.state import AuthSession

TRACE_TITLE = "Traza técnica del análisis"
TRACE_CAPTION = (
    "Metadatos de ejecución sin textos del ticket, prompts ni respuestas del modelo. "
    "Los códigos son identificadores fijos del sistema."
)


def _value(data: JsonObject, key: str) -> str:
    value: Any = data.get(key)
    return NOT_AVAILABLE if value is None else str(value)


def _config(trace: AnalysisTrace) -> None:
    st.markdown("**Configuración**")
    for agent, name in STAGE_NAMES.items():
        entry = trace.agents.get(agent) or {}
        st.markdown(
            f"- {name}: modelo `{_value(entry, 'model')}` · esfuerzo "
            f"`{_value(entry, 'reasoning_effort')}` · versión de prompt "
            f"`{_value(trace.prompt_versions, agent)}`"
        )
    st.markdown(
        f"- Embeddings: `{trace.embedding_model or NOT_AVAILABLE}` · versión de la aplicación "
        f"`{trace.app_version or NOT_AVAILABLE}`"
    )


def _llm_calls(stage: TraceStage) -> None:
    for call in stage.llm_calls:
        error = call.get("error_code")
        st.markdown(
            f"- Intento {_value(call, 'seq')}.{_value(call, 'attempt')} · "
            f"{_value(call, 'status')} · {_value(call, 'latency_ms')} ms · entrada "
            f"{_value(call, 'input_tokens')} · salida {_value(call, 'output_tokens')} · "
            f"razonamiento {_value(call, 'reasoning_tokens')}"
            + (f" · error `{error}`" if error else "")
        )


def _tool_calls(stage: TraceStage) -> None:
    if not stage.tool_calls:
        st.caption("Sin herramientas invocadas.")
        return
    for call in stage.tool_calls:
        error = call.get("error_code")
        st.markdown(
            f"- `{_value(call, 'tool_name')}` · {_value(call, 'outcome')} · "
            f"{_value(call, 'result_status')} · {_value(call, 'result_count')} resultados · "
            f"{_value(call, 'duration_ms')} ms · caché: {'sí' if call.get('cache_hit') else 'no'}"
            + (f" · error `{error}`" if error else "")
        )


def _stage(stage: TraceStage) -> None:
    name = STAGE_NAMES.get(stage.agent, stage.agent)
    status = STAGE_STATUS_LABELS.get(stage.status, stage.status)
    reason = f" · motivo `{stage.reason}`" if stage.reason else ""
    st.markdown(
        f"**{escape_markdown(name)}** · {status}{reason} · {format_duration(stage.duration_ms)} · "
        f"{stage.iterations} iteraciones · {stage.repair_attempts} reparaciones"
    )
    st.caption(
        f"Modelo solicitado {stage.model_requested} · devuelto "
        f"{stage.model_returned or NOT_AVAILABLE} · esfuerzo {stage.reasoning_effort}"
    )
    for item in stage.context_composition:
        truncated = " · truncado" if item.get("truncated") else ""
        st.caption(
            f"Contexto {_value(item, 'section')}: {_value(item, 'chars')} caracteres, "
            f"{_value(item, 'items')} elementos{truncated}"
        )
    _llm_calls(stage)
    _tool_calls(stage)
    if stage.validation_summary:
        summary = " · ".join(f"{key}: {value}" for key, value in stage.validation_summary.items())
        st.caption(f"Validación: {summary}")
    st.caption(
        f"Tokens de entrada {stage.input_tokens} · salida {stage.output_tokens} · "
        f"coste estimado {format_cost(stage.estimated_cost_usd)}"
    )


def render(client: ApiClient, session: AuthSession, analysis: AnalysisDetail) -> None:
    with st.expander(TRACE_TITLE, expanded=False):
        st.caption(TRACE_CAPTION)
        try:
            trace = client.get_trace(session.token, analysis.id)
        except NotAuthenticated:
            raise
        except ApiClientError as exc:
            st.error(exc.user_message)
            return
        usage = analysis.usage
        st.markdown(
            f"**Consumo total**: {usage.input_tokens} tokens de entrada y "
            f"{usage.output_tokens} de salida · coste estimado "
            f"{format_cost(usage.estimated_cost_usd)}"
            f" · duración {format_duration(analysis.duration_ms)}"
        )
        _config(trace)
        for stage in trace.stages:
            st.divider()
            _stage(stage)
