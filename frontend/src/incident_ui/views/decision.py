"""Decisión humana sobre la propuesta de equipo (T036; FR-030, FR-032, FR-040; MVP-08).

La sección se muestra **separada** de los datos originales del ticket y de la propuesta de la IA:
aquí solo aparece lo que decide una persona, con su autor, fecha y observaciones. El formulario
permite aprobar el equipo propuesto, modificarlo (otro equipo del catálogo vigente y observación) o
rechazar la propuesta (observación). Se deshabilita sin propuesta válida o con decisión existente.

La mutación solo se ejecuta al enviar el `st.form`; ninguna interacción previa llama a la API. Un
doble envío acaba en `409 decision_already_exists`, que se explica y se resuelve mostrando la
decisión guardada. Categoría y prioridad son sugerencias informativas: no se deciden ni se editan.
"""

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
    DECISION_LABELS,
    NOT_AVAILABLE,
    escape_markdown,
    format_datetime,
    or_not_available,
    text_or_none,
)
from incident_ui.models import AnalysisDetail, Decision, LatestDecision, TicketDetail
from incident_ui.state import AuthSession

COMMENT_MAX_LENGTH = 2000
CHOICES = ("approved", "modified", "rejected")
CHOICE_LABELS = {
    "approved": "Aprobar el equipo propuesto",
    "modified": "Modificar el equipo",
    "rejected": "Rechazar la propuesta",
}
HUMAN_CAPTION = (
    "Decisión de una persona sobre la propuesta de equipo de la IA. Queda registrada con su autor "
    "y no se puede modificar ni borrar. No cambia los datos originales del ticket."
)
SUGGESTION_NOTE = (
    "Categoría y prioridad son sugerencias informativas de la IA: en este incremento no se "
    "deciden ni se editan."
)
NO_ANALYSIS_MESSAGE = "Analice la incidencia para poder decidir sobre la asignación."
RUNNING_MESSAGE = "El análisis sigue en curso: aún no se puede decidir."
NO_DECISION_MESSAGE = "Todavía no hay decisión humana registrada para este análisis."
NO_PROPOSAL_MESSAGE = (
    "Este análisis no tiene una propuesta de equipo válida: no se puede aprobar ni modificar "
    "una propuesta inexistente."
)
DECIDED_MESSAGE = "Este análisis ya tiene una decisión: no puede cambiarse ni repetirse."
CATALOG_UNAVAILABLE = "No se ha podido cargar el catálogo de equipos."
ALREADY_DECIDED_NOTICE = (
    "Este análisis ya tenía una decisión registrada (por un doble envío u otra persona). "
    "Se muestra la decisión guardada; no se ha registrado ninguna otra."
)
NO_PROPOSAL_NOTICE = (
    "El análisis no tiene una propuesta de equipo válida: no se ha registrado nada."
)
UNCONFIRMED_NOTICE = (
    "No se ha podido confirmar si la decisión quedó registrada. Se muestra el estado actual: "
    "compruebe si ya consta antes de volver a enviarla."
)
SAVED_NOTICE = "Decisión registrada. Ya no puede modificarse."
FIELD_MESSAGES = {
    ("final_team", "team_not_in_catalog"): "El equipo no figura en el catálogo vigente.",
    ("final_team", "must_differ_from_proposal"): "El equipo final debe ser distinto del propuesto.",
    ("final_team", "required"): "Seleccione el equipo final.",
    ("comment", "required"): "La observación es obligatoria.",
    ("comment", "too_long"): "La observación supera los 2.000 caracteres.",
}


def widget_key(name: str, analysis_id: int) -> str:
    return f"decision_{name}_{analysis_id}"


def _decision_label(decision: str) -> str:
    return DECISION_LABELS.get(decision, decision)


def _recorded(decision: Decision) -> None:
    st.success(f"**Decisión registrada: {_decision_label(decision.decision)}**")
    final = (
        escape_markdown(decision.final_team)
        if decision.final_team
        else "Sin equipo final (propuesta rechazada)"
    )
    st.markdown(f"**Equipo final:** {final}")
    st.markdown(
        f"**Decidida por:** {escape_markdown(decision.decided_by.display_name)} · "
        f"{format_datetime(decision.decided_at)}"
    )
    comment = text_or_none(decision.comment)
    st.markdown("**Observaciones**")
    st.markdown(escape_markdown(comment) if comment else "Sin observaciones.")
    st.caption(
        "Propuesta original de la IA en el momento de decidir · "
        f"Equipo: {escape_markdown(decision.proposed_team)} · "
        f"Categoría (sugerencia): {or_not_available(decision.proposed_category)} · "
        f"Prioridad (sugerencia): {or_not_available(decision.proposed_priority)}"
    )


def _earlier(decision: LatestDecision) -> None:
    final = escape_markdown(decision.final_team) if decision.final_team else NOT_AVAILABLE
    st.caption(
        f"Decisión sobre un análisis anterior de esta incidencia: "
        f"{_decision_label(decision.decision).lower()} · equipo final {final} · "
        f"{escape_markdown(decision.decided_by.display_name)} · "
        f"{format_datetime(decision.decided_at)}"
    )


def _proposed_team(analysis: AnalysisDetail) -> str | None:
    team = (analysis.triage.result or {}).get("team")
    value = team.get("value") if isinstance(team, dict) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _team_options(
    client: ApiClient, session: AuthSession, proposed: str | None, enabled: bool
) -> tuple[list[str], bool]:
    if not enabled:
        return [], False
    try:
        catalog = client.catalog(session.token)
    except NotAuthenticated:
        raise
    except ApiClientError:
        st.error(CATALOG_UNAVAILABLE)
        return [], False
    return [team.value for team in catalog.teams if team.value != proposed], True


def _validation_errors(choice: str | None, team: str | None, comment: str) -> list[str]:
    text = comment.strip()
    errors: list[str] = []
    if choice is None:
        errors.append("Seleccione una decisión.")
    if choice == "modified" and team is None:
        errors.append(FIELD_MESSAGES["final_team", "required"])
    if choice in {"modified", "rejected"} and not text:
        errors.append(FIELD_MESSAGES["comment", "required"])
    if len(text) > COMMENT_MAX_LENGTH:
        errors.append(FIELD_MESSAGES["comment", "too_long"])
    return errors


def _api_error_message(exc: ApiError) -> str:
    for detail in exc.details:
        field = str(detail.get("field", "")).removeprefix("body.")
        if message := FIELD_MESSAGES.get((field, str(detail.get("code")))):
            return message
    return exc.user_message


def _submit(
    client: ApiClient,
    session: AuthSession,
    analysis: AnalysisDetail,
    choice: str,
    team: str | None,
    comment: str,
) -> None:
    text = comment.strip()
    try:
        client.decide(
            session.token,
            analysis.id,
            choice,
            final_team=team if choice == "modified" else None,
            comment=text or None,
        )
    except NotAuthenticated:
        raise
    except ApiError as exc:
        if exc.code == "decision_already_exists":
            state.set_decision_notice("info", ALREADY_DECIDED_NOTICE)
        elif exc.code == "no_valid_proposal":
            state.set_decision_notice("warning", NO_PROPOSAL_NOTICE)
        elif exc.status == 422 or exc.code == "analysis_not_found":
            st.error(_api_error_message(exc))
            return
        else:
            st.error(exc.user_message)
            return
    except ApiUnavailable:
        state.set_decision_notice("warning", UNCONFIRMED_NOTICE)
    except ApiClientError as exc:
        st.error(exc.user_message)
        return
    else:
        state.set_decision_notice("success", SAVED_NOTICE)
    st.rerun()


def _form(client: ApiClient, session: AuthSession, analysis: AnalysisDetail) -> None:
    proposed = _proposed_team(analysis)
    decided = analysis.decision is not None
    valid = analysis.triage.has_valid_team_proposal and proposed is not None
    if not valid and not decided:
        st.warning(NO_PROPOSAL_MESSAGE)
    options, enabled = _team_options(client, session, proposed, valid and not decided)
    with st.form(f"decision_form_{analysis.id}"):
        choice = st.radio(
            "Decisión",
            CHOICES,
            index=None,
            format_func=lambda value: CHOICE_LABELS[value],
            key=widget_key("choice", analysis.id),
            disabled=not enabled,
        )
        team = st.selectbox(
            "Equipo final (solo al modificar)",
            options,
            index=None,
            placeholder="Seleccione un equipo distinto del propuesto",
            key=widget_key("team", analysis.id),
            disabled=not enabled,
        )
        comment = st.text_area(
            "Observaciones (obligatorias al modificar o rechazar)",
            max_chars=COMMENT_MAX_LENGTH,
            key=widget_key("comment", analysis.id),
            disabled=not enabled,
        )
        submitted = st.form_submit_button(
            "Registrar decisión", key=widget_key("submit", analysis.id), disabled=not enabled
        )
    if decided:
        st.caption(DECIDED_MESSAGE)
    st.caption(SUGGESTION_NOTE)
    if not submitted:
        return
    errors = _validation_errors(choice, team, comment or "")
    if errors:
        for message in errors:
            st.error(message)
        return
    assert choice is not None
    _submit(client, session, analysis, choice, team, comment or "")


def _notice() -> bool:
    notice = state.pop_decision_notice()
    if notice is None:
        return False
    kind, message = notice
    {"success": st.success, "error": st.error, "warning": st.warning}.get(kind, st.info)(message)
    return True


def _stale_page_notice(analysis: AnalysisDetail, own_notice_shown: bool) -> None:
    """Avisa si la decisión apareció desde el último pintado y no la registró esta sesión."""
    key = f"decision_seen_{analysis.id}"
    decided = analysis.decision is not None
    if decided and st.session_state.get(key) is False and not own_notice_shown:
        st.info(ALREADY_DECIDED_NOTICE)
    st.session_state[key] = decided


def render(
    client: ApiClient,
    session: AuthSession,
    detail: TicketDetail,
    analysis: AnalysisDetail | None,
) -> None:
    latest = detail.latest_analysis
    with st.container(border=True):
        st.subheader("Decisión humana")
        st.caption(HUMAN_CAPTION)
        notice_shown = _notice()
        if analysis is None:
            if latest is not None and latest.status == "running":
                st.info(RUNNING_MESSAGE)
            else:
                st.info(NO_ANALYSIS_MESSAGE)
            if detail.latest_decision is not None:
                _earlier(detail.latest_decision)
            return
        _stale_page_notice(analysis, notice_shown)
        if analysis.decision is not None:
            _recorded(analysis.decision)
        else:
            st.info(NO_DECISION_MESSAGE)
            if detail.latest_decision is not None:
                _earlier(detail.latest_decision)
        _form(client, session, analysis)
