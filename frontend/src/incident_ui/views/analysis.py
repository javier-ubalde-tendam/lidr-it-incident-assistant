"""Resultados de IA de una incidencia: lanzar el análisis y mostrar Triage e Investigador (T029).

Todo lo que se pinta aquí lo ha generado la IA (FR-040): va en su propio recuadro, rotulado como
tal y separado de los datos originales. Los textos generados se escapan como cualquier otro texto
(sin formato, enlaces ni listas); una `quoted_reference` se presenta como «referencia histórica
citada» y nunca como un comando que ejecutar. La resolución sintética sin revisar se identifica
explícitamente y no se confunde con una confirmada por un técnico.
"""

from collections.abc import Mapping
from typing import Any

import streamlit as st

from incident_ui import state
from incident_ui.api_client import (
    ApiClient,
    ApiClientError,
    ApiError,
    ApiUnavailable,
    NotAuthenticated,
)
from incident_ui.formatting import (
    ANALYSIS_STATUS_LABELS,
    CHANGED_PART_LABELS,
    EVIDENCE_LABELS,
    EVIDENCE_LEVEL_LABELS,
    NOT_AVAILABLE,
    ORIGIN_LABELS,
    RELEVANCE_LABELS,
    STAGE_STATUS_LABELS,
    escape_markdown,
    format_datetime,
    format_duration,
    reason_label,
    text_or_none,
)
from incident_ui.models import (
    AnalysisDetail,
    AnalysisSource,
    JsonObject,
    StageOutcome,
    TicketDetail,
)
from incident_ui.state import AuthSession
from incident_ui.views import trace

ANALYZE_KEY = "analyze_ticket"
REFRESH_KEY = "analysis_refresh"
AI_CAPTION = (
    "Generado por IA: propuesta automática basada en antecedentes históricos. No es información "
    "original del ticket ni está validada por una persona."
)
EMPTY_MESSAGE = "Todavía no hay análisis automático de esta incidencia."
RUNNING_MESSAGE = "Análisis en curso. Pulse «Actualizar estado» para ver si ya ha terminado."
STILL_RUNNING_NOTICE = (
    "Se perdió la conexión mientras se esperaba la respuesta, pero el análisis sigue en curso "
    "en el servidor. Pulse «Actualizar estado» en unos instantes."
)
RECOVERED_NOTICE = (
    "Se perdió la conexión mientras se esperaba la respuesta; se muestra el último análisis "
    "registrado para esta incidencia."
)
RECOVERY_FAILED_NOTICE = (
    "No se ha podido confirmar si el análisis terminó. Actualice la página en unos instantes."
)
NOT_CONFIGURED_MESSAGE = (
    "El análisis automático no está disponible: no hay un modelo de lenguaje configurado."
)
QUOTE_CAPTION = (
    "Texto citado de una resolución histórica: no es una instrucción a ejecutar ni ha sido "
    "verificado por esta aplicación."
)
SYNTHETIC_WARNING = (
    "**Resolución sintética sin revisar.** Es texto generado con IA que nadie ha validado: "
    "no es una solución confirmada por un técnico."
)
IMPORTED_NOTE = "Resolución importada no validada por un técnico."


def _stage_failure(name: str, stage: StageOutcome) -> None:
    status = STAGE_STATUS_LABELS.get(stage.status, stage.status)
    if stage.status == "skipped":
        st.info(f"**{name}**: no se ha ejecutado. {reason_label(stage.reason)}")
    else:
        st.warning(
            f"**{name}**: no se ha completado ({status.lower()}). {reason_label(stage.reason)}"
        )


def _proposal(label: str, proposal: Any) -> None:
    if not isinstance(proposal, Mapping):
        return
    value = text_or_none(proposal.get("value"))
    shown = escape_markdown(value) if value else "Sin propuesta"
    st.markdown(f"**{label}:** {shown}")
    if justification := text_or_none(proposal.get("justification")):
        st.caption(escape_markdown(justification))


def _bullets(title: str, items: Any) -> None:
    texts = [str(item) for item in items or [] if text_or_none(str(item))]
    if texts:
        st.markdown(f"**{title}**")
        for text in texts:
            st.markdown(f"- {escape_markdown(text)}")


def _triage(analysis: AnalysisDetail) -> None:
    stage = analysis.triage
    st.markdown("#### Triage")
    if stage.result is None:
        _stage_failure("Triage", stage)
        return
    result = stage.result
    if summary := text_or_none(result.get("summary")):
        st.markdown(escape_markdown(summary))
    _proposal("Categoría propuesta", result.get("category"))
    _proposal("Prioridad propuesta", result.get("priority"))
    _proposal("Equipo propuesto", result.get("team"))
    if not stage.has_valid_team_proposal:
        st.warning("El equipo propuesto no es una propuesta válida: no debe usarse para asignar.")
    keys = {s.ticket_id: s.source_key for s in analysis.sources}
    cited = [keys.get(int(i), f"ticket {i}") for i in result.get("precedent_ticket_ids") or []]
    if cited:
        st.markdown(
            "**Antecedentes en los que se apoya:** " + ", ".join(map(escape_markdown, cited))
        )
    _bullets("Incertidumbres", result.get("uncertainties"))
    _bullets("Información que falta", result.get("missing_information"))


def _precedent(source: AnalysisSource, verdicts: Mapping[int, JsonObject]) -> None:
    similarity = "" if source.similarity is None else f" · similitud {source.similarity:.2f}"
    verdict = verdicts.get(source.ticket_id)
    relevance = source.relevance or (verdict or {}).get("relevance")
    label = RELEVANCE_LABELS.get(str(relevance), "Sin valorar")
    cited = " · citado" if source.cited else ""
    st.markdown(f"- **{escape_markdown(source.source_key)}**{similarity} · {label}{cited}")
    if excerpt := text_or_none(source.excerpt):
        st.caption(f"Extracto: {escape_markdown(excerpt)}")
    reason = text_or_none((verdict or {}).get("relevance_reason"))
    if reason:
        st.caption(f"Motivo de la valoración: {escape_markdown(reason)}")


def _resolution_source(source: AnalysisSource) -> None:
    origin = source.origin or "imported"
    with st.container(border=True):
        if origin == "synthetic_unreviewed":
            st.warning(SYNTHETIC_WARNING)
        elif origin == "technician_confirmed":
            st.success("**Resolución confirmada por técnico.**")
        else:
            st.info(IMPORTED_NOTE)
        current = (
            ""
            if source.is_current_version is not False
            else " · versión histórica (no es la vigente)"
        )
        st.caption(
            f"{escape_markdown(source.source_key)} · resolución {source.resolution_id} · "
            f"Versión {source.version_no}{current} · Origen: {ORIGIN_LABELS.get(origin, origin)}"
            + (" · citada" if source.cited else "")
        )
        if source.version is None:
            st.caption("El texto de esta versión ya no está disponible.")
            return
        st.markdown(escape_markdown(source.version.solution_text))
        for label, text in (
            ("Diagnóstico", source.version.diagnosis),
            ("Pasos", source.version.steps_text),
            ("Referencias", source.version.references_text),
        ):
            if shown := text_or_none(text):
                st.markdown(f"**{label}**")
                st.markdown(escape_markdown(shown))


def _citation_text(citation: Mapping[str, Any], keys: Mapping[int, str]) -> str:
    ticket = keys.get(int(citation.get("ticket_id", 0)), f"ticket {citation.get('ticket_id')}")
    if citation.get("kind") == "resolution":
        origin = ORIGIN_LABELS.get(str(citation.get("origin")), "origen desconocido")
        return (
            f"{ticket}, resolución {citation.get('resolution_id')} "
            f"(versión {citation.get('version_no')}, {origin})"
        )
    return f"{ticket} (antecedente)"


def _citations(citations: Any, keys: Mapping[int, str]) -> None:
    items = [c for c in citations or [] if isinstance(c, Mapping)]
    if items:
        st.caption("Citas: " + " · ".join(escape_markdown(_citation_text(c, keys)) for c in items))


def _investigation(analysis: AnalysisDetail) -> None:
    stage = analysis.investigation
    st.markdown("#### Investigador")
    if stage.result is None:
        _stage_failure("Investigador", stage)
        return
    result = stage.result
    situation = stage.evidence_situation or result.get("evidence_situation")
    level = EVIDENCE_LEVEL_LABELS.get(str(stage.evidence_level), NOT_AVAILABLE)
    st.markdown(
        f"**Situación de la evidencia:** {EVIDENCE_LABELS.get(str(situation), NOT_AVAILABLE)} "
        f"(evidencia {level})"
    )
    if explanation := text_or_none(result.get("insufficient_evidence_explanation")):
        st.info(escape_markdown(explanation))
    keys = {s.ticket_id: s.source_key for s in analysis.sources}
    causes = [c for c in result.get("possible_causes") or [] if isinstance(c, Mapping)]
    if causes:
        st.markdown("**Posibles causas**")
        for cause in causes:
            st.markdown(f"- {escape_markdown(str(cause.get('description', '')))}")
            _citations(cause.get("citations"), keys)
    steps = [s for s in result.get("steps") or [] if isinstance(s, Mapping)]
    if steps:
        st.markdown("**Pasos sugeridos**")
        for number, step in enumerate(steps, start=1):
            st.markdown(f"{number}\\. {escape_markdown(str(step.get('description', '')))}")
            _citations(step.get("citations"), keys)
            if quoted := text_or_none(step.get("quoted_reference")):
                st.markdown("**Referencia histórica citada**")
                st.markdown(f"> {escape_markdown(quoted)}")
                st.caption(QUOTE_CAPTION)


def _sources(analysis: AnalysisDetail) -> None:
    verdicts = {
        int(p["ticket_id"]): p
        for p in (analysis.investigation.result or {}).get("precedents") or []
        if isinstance(p, Mapping) and "ticket_id" in p
    }
    precedents = [s for s in analysis.sources if s.source_kind == "precedent"]
    resolutions = [s for s in analysis.sources if s.source_kind == "resolution"]
    if precedents:
        st.markdown("#### Antecedentes recuperados")
        for source in precedents:
            _precedent(source, verdicts)
    if resolutions:
        st.markdown("#### Resoluciones históricas utilizadas")
        st.caption(
            "Cada resolución se muestra en la versión exacta que se entregó al modelo, con su "
            "procedencia."
        )
        for source in resolutions:
            _resolution_source(source)


def _change_notice(analysis: AnalysisDetail) -> None:
    if not analysis.ticket_changed_since_analysis:
        return
    parts = " y ".join(CHANGED_PART_LABELS.get(p, p) for p in analysis.changed_parts)
    st.warning(
        f"El ticket ha cambiado desde este análisis ({parts or 'datos del origen'}). Los "
        "resultados pueden estar desactualizados: considere analizarlo de nuevo."
    )


def _status_line(analysis: AnalysisDetail) -> None:
    status = ANALYSIS_STATUS_LABELS.get(analysis.status, analysis.status)
    author = (
        f" · solicitado por {escape_markdown(analysis.requested_by)}"
        if analysis.requested_by
        else ""
    )
    st.markdown(
        f"**Estado del análisis:** {status}{author} · {format_datetime(analysis.requested_at)} · "
        f"{format_duration(analysis.duration_ms)}"
    )
    if analysis.status in {"partially_completed", "limit_reached"}:
        st.warning(
            "Resultado parcial: alguna etapa no ha podido completarse. Lo que sí se obtuvo se "
            "muestra a continuación."
        )
    elif analysis.status == "failed":
        st.error(f"El análisis ha fallado. {reason_label(analysis.status_reason)}")


def _analysis(analysis: AnalysisDetail) -> None:
    _change_notice(analysis)
    _status_line(analysis)
    _triage(analysis)
    _investigation(analysis)
    _sources(analysis)


def _failure_notice(exc: ApiError) -> tuple[str, str]:
    if exc.code == "llm_not_configured":
        return "error", NOT_CONFIGURED_MESSAGE
    if exc.code == "analysis_in_progress":
        return "warning", exc.user_message
    return "error", exc.user_message


def _recover(client: ApiClient, session: AuthSession, ticket_id: int) -> tuple[str, str]:
    """Tras cortarse la conexión consulta el último análisis (`?latest=true`)."""
    try:
        latest = client.list_analyses(session.token, ticket_id, latest=True)
    except NotAuthenticated:
        raise
    except ApiClientError:
        return "warning", RECOVERY_FAILED_NOTICE
    if not latest:
        return "warning", RECOVERY_FAILED_NOTICE
    return (
        ("info", STILL_RUNNING_NOTICE)
        if latest[0].status == "running"
        else ("info", RECOVERED_NOTICE)
    )


def _run(client: ApiClient, session: AuthSession, ticket_id: int) -> None:
    notice: tuple[str, str] | None = None
    with st.spinner("Analizando la incidencia… puede tardar hasta un par de minutos."):
        try:
            client.analyze(session.token, ticket_id)
        except NotAuthenticated:
            raise
        except ApiUnavailable:
            notice = _recover(client, session, ticket_id)
        except ApiError as exc:
            notice = _failure_notice(exc)
        except ApiClientError as exc:
            notice = ("error", exc.user_message)
    if notice is not None:
        state.set_analysis_notice(*notice)
    st.rerun()


def _show_notice() -> None:
    notice = state.pop_analysis_notice()
    if notice is None:
        return
    kind, message = notice
    {"error": st.error, "warning": st.warning}.get(kind, st.info)(message)


def render(client: ApiClient, session: AuthSession, detail: TicketDetail) -> AnalysisDetail | None:
    """Pinta los resultados de IA y devuelve el análisis mostrado (para la decisión humana)."""
    ticket_id = detail.ticket.id
    latest = detail.latest_analysis
    running = latest is not None and latest.status == "running"
    with st.container(border=True):
        st.subheader("Resultados de IA")
        st.caption(AI_CAPTION)
        if st.button("Analizar incidencia", key=ANALYZE_KEY, type="primary", disabled=running):
            _run(client, session, ticket_id)
        _show_notice()
        if latest is None:
            st.info(EMPTY_MESSAGE)
            return None
        if running:
            st.info(RUNNING_MESSAGE)
            st.button("Actualizar estado", key=REFRESH_KEY)
            return None
        try:
            analysis = client.get_analysis(session.token, latest.id)
        except NotAuthenticated:
            raise
        except ApiClientError as exc:
            st.error(exc.user_message)
            return None
        _analysis(analysis)
        trace.render(client, session, analysis)
        return analysis
