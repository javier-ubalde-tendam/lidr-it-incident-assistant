"""Resolución confirmada por el técnico: alta, corrección e historial (T043; FR-033–FR-037, FR-040).

Sección propia, separada de los datos originales del ticket, de los resultados de la IA y de la
decisión de asignación: aquí solo aparece lo que redacta y confirma una persona. El formulario de
alta empieza **vacío** aunque exista un análisis de IA y ningún control copia texto del análisis
(FR-037). Solo la solución es obligatoria; diagnóstico, pasos y referencias son opcionales.

Una corrección crea una versión nueva con motivo obligatorio sobre la versión vigente mostrada
(`expected_version_no`); las anteriores se conservan en el historial con su autor e instante. La
mutación solo ocurre al enviar el `st.form`: un doble envío del alta acaba en `409
confirmed_resolution_exists` y una corrección sobre una versión superada en `409 version_conflict`;
en ambos casos se muestra el estado guardado. La indexación del ticket es posterior al registro: si
queda `pending` o está `disabled`, se avisa sin que la resolución se pierda (FR-036).
"""

from collections.abc import Callable

import streamlit as st

from incident_ui import state
from incident_ui.api_client import (
    ApiClient,
    ApiClientError,
    ApiError,
    ApiUnavailable,
    NotAuthenticated,
)
from incident_ui.formatting import NOT_AVAILABLE, escape_markdown, format_datetime, text_or_none
from incident_ui.models import ConfirmedResolution, ConfirmedVersion, IndexingResult, TicketDetail
from incident_ui.state import AuthSession

SECTION_TITLE = "Resolución confirmada por el técnico"
TEXT_MAX_LENGTH = 20_000
REASON_MAX_LENGTH = 500
HUMAN_CAPTION = (
    "Solución aplicada y confirmada por una persona. Se registra con su autor y sus versiones; no "
    "procede de la IA ni modifica los datos originales del ticket. Solo la descripción y el "
    "resumen originales del ticket se usan para buscar antecedentes."
)
EMPTY_FORM_NOTE = (
    "Redacte la resolución aplicada. El formulario no se rellena con resultados de la IA."
)
NO_RESOLUTION_MESSAGE = "Todavía no hay resolución confirmada por un técnico."
LOAD_ERROR = "No se ha podido cargar la resolución confirmada."
SOLUTION_LABEL = "Solución aplicada (obligatoria)"
DIAGNOSIS_LABEL = "Diagnóstico o causa (opcional)"
STEPS_LABEL = "Pasos realizados (opcional)"
REFERENCES_LABEL = "Referencias (opcional)"
REASON_LABEL = "Motivo de la corrección (obligatorio)"
SOLUTION_REQUIRED = "La solución es obligatoria."
REASON_REQUIRED = "El motivo de la corrección es obligatorio."
SAVED = "Resolución registrada como confirmada por técnico."
CORRECTED = "Corrección registrada como nueva versión; la anterior se conserva en el historial."
INDEXING_NOTICES: dict[str, tuple[str, str]] = {
    "indexed": ("success", "El ticket se ha indexado como antecedente (descripción y resumen)."),
    "unchanged": (
        "success",
        "El índice del ticket ya estaba al día: no ha sido necesario recalcularlo.",
    ),
    "pending": (
        "warning",
        "La resolución está guardada, pero la indexación del ticket ha quedado pendiente (el "
        "proveedor de embeddings no respondió). Se completará con la recuperación de pendientes.",
    ),
    "disabled": (
        "warning",
        "La resolución está guardada, pero la indexación está desactivada en este entorno: el "
        "ticket no estará disponible como antecedente hasta que se indexe.",
    ),
}
ALREADY_EXISTS_NOTICE = (
    "El ticket ya tenía una resolución confirmada (por un doble envío u otra persona). Se muestra "
    "la guardada; no se ha registrado ninguna otra. Para cambiarla, use la corrección."
)
VERSION_CONFLICT_NOTICE = (
    "La resolución ha cambiado desde que la consultó (otra corrección se registró antes). Se "
    "muestra la versión vigente: revise su contenido y vuelva a enviar la corrección si procede."
)
STALE_REGISTER_NOTICE = (
    "Mientras tenía abierta esta página se registró una resolución confirmada (en otra pestaña o "
    "por otra persona). Se muestra la guardada; si había rellenado el formulario de alta, su texto "
    "no se ha registrado. Para cambiarla, use la corrección."
)
STALE_CORRECTION_NOTICE = (
    "La resolución ha cambiado desde que la consultó (se registró otra corrección en otra "
    "pestaña o por otra persona). Se muestra la versión vigente; si estaba corrigiendo, su "
    "corrección no se ha registrado: revísela y vuelva a enviarla si procede."
)
UNCONFIRMED_NOTICE = (
    "No se ha podido confirmar si la operación quedó registrada. Se muestra el estado actual: "
    "compruébelo antes de volver a enviarla."
)
FIELD_MESSAGES = {
    ("solution_text", "required"): SOLUTION_REQUIRED,
    ("solution_text", "too_long"): "La solución supera los 20.000 caracteres.",
    ("diagnosis", "too_long"): "El diagnóstico supera los 20.000 caracteres.",
    ("steps_text", "too_long"): "Los pasos superan los 20.000 caracteres.",
    ("references_text", "too_long"): "Las referencias superan los 20.000 caracteres.",
    ("change_reason", "required"): REASON_REQUIRED,
    ("change_reason", "too_long"): "El motivo supera los 500 caracteres.",
}


def widget_key(name: str, ticket_id: int, version_no: int | None = None) -> str:
    suffix = "" if version_no is None else f"_{version_no}"
    return f"resolution_{name}_{ticket_id}{suffix}"


def _optional(value: str | None) -> str | None:
    return text_or_none(value)


def _version_body(version: ConfirmedVersion) -> None:
    st.markdown("**Solución**")
    st.markdown(escape_markdown(version.solution_text))
    for label, text in (
        ("Diagnóstico o causa", version.diagnosis),
        ("Pasos realizados", version.steps_text),
        ("Referencias", version.references_text),
    ):
        if shown := text_or_none(text):
            st.markdown(f"**{label}**")
            st.markdown(escape_markdown(shown))


def _author(version: ConfirmedVersion) -> str:
    name = version.created_by.display_name if version.created_by else NOT_AVAILABLE
    return f"{escape_markdown(name)} · {format_datetime(version.created_at)}"


def _current(resolution: ConfirmedResolution) -> None:
    current = resolution.current
    st.success(f"**Confirmada por técnico · versión {current.version_no}** · {_author(current)}")
    _version_body(current)
    if reason := text_or_none(current.change_reason):
        st.caption(f"Motivo de la corrección: {escape_markdown(reason)}")


def _history(resolution: ConfirmedResolution) -> None:
    title = f"Historial de versiones ({len(resolution.versions)})"
    with st.expander(title, expanded=False):
        for position, version in enumerate(resolution.versions):
            status = "vigente" if version.is_current else "sustituida"
            st.markdown(f"**Versión {version.version_no}** ({status}) · {_author(version)}")
            if version.superseded_at is not None:
                st.caption(f"Sustituida el {format_datetime(version.superseded_at)}")
            if reason := text_or_none(version.change_reason):
                st.caption(f"Motivo: {escape_markdown(reason)}")
            _version_body(version)
            if position < len(resolution.versions) - 1:
                st.divider()


def _local_errors(solution: str, reason: str | None = None) -> list[str]:
    errors = [] if solution.strip() else [SOLUTION_REQUIRED]
    if reason is not None and not reason.strip():
        errors.append(REASON_REQUIRED)
    return errors


def _api_error_message(exc: ApiError) -> str:
    for detail in exc.details:
        field = str(detail.get("field", "")).removeprefix("body.")
        if message := FIELD_MESSAGES.get((field, str(detail.get("code")))):
            return message
    return exc.user_message


def _saved(message: str, indexing: IndexingResult) -> None:
    kind, extra = INDEXING_NOTICES.get(indexing.status, ("success", ""))
    state.set_resolution_notice(kind, f"{message} {extra}".strip())


def _mutate(action: Callable[[], IndexingResult], saved_message: str) -> None:
    """Ejecuta el envío y deja el aviso para el siguiente pintado; 422 se muestra en el sitio."""
    try:
        indexing = action()
    except NotAuthenticated:
        raise
    except ApiError as exc:
        if exc.code == "confirmed_resolution_exists":
            state.set_resolution_notice("info", ALREADY_EXISTS_NOTICE)
        elif exc.code == "version_conflict":
            state.set_resolution_notice("warning", VERSION_CONFLICT_NOTICE)
        elif exc.status == 422:
            st.error(_api_error_message(exc))
            return
        else:
            st.error(exc.user_message)
            return
    except ApiUnavailable:
        state.set_resolution_notice("warning", UNCONFIRMED_NOTICE)
    except ApiClientError as exc:
        st.error(exc.user_message)
        return
    else:
        _saved(saved_message, indexing)
    st.rerun()


def _register_form(client: ApiClient, session: AuthSession, ticket_id: int) -> None:
    st.info(NO_RESOLUTION_MESSAGE)
    with st.form(widget_key("register_form", ticket_id), clear_on_submit=False):
        st.caption(EMPTY_FORM_NOTE)
        solution = st.text_area(
            SOLUTION_LABEL,
            value="",
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("solution", ticket_id),
        )
        diagnosis = st.text_area(
            DIAGNOSIS_LABEL,
            value="",
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("diagnosis", ticket_id),
        )
        steps = st.text_area(
            STEPS_LABEL, value="", max_chars=TEXT_MAX_LENGTH, key=widget_key("steps", ticket_id)
        )
        references = st.text_area(
            REFERENCES_LABEL,
            value="",
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("references", ticket_id),
        )
        submitted = st.form_submit_button(
            "Registrar resolución", key=widget_key("register", ticket_id)
        )
    if not submitted:
        return
    if errors := _local_errors(solution or ""):
        for message in errors:
            st.error(message)
        return
    _mutate(
        lambda: (
            client.register_resolution(
                session.token,
                ticket_id,
                solution_text=(solution or "").strip(),
                diagnosis=_optional(diagnosis),
                steps_text=_optional(steps),
                references_text=_optional(references),
            ).indexing
        ),
        SAVED,
    )


def _correction_form(
    client: ApiClient, session: AuthSession, ticket_id: int, resolution: ConfirmedResolution
) -> None:
    current = resolution.current
    version = current.version_no
    with (
        st.expander("Corregir la resolución", expanded=False),
        st.form(widget_key("correct_form", ticket_id, version)),
    ):
        st.caption(
            f"Se corrige la versión vigente {version}. La corrección crea la versión "
            f"{version + 1} y conserva la actual en el historial."
        )
        solution = st.text_area(
            SOLUTION_LABEL,
            value=current.solution_text,
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("fix_solution", ticket_id, version),
        )
        diagnosis = st.text_area(
            DIAGNOSIS_LABEL,
            value=current.diagnosis or "",
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("fix_diagnosis", ticket_id, version),
        )
        steps = st.text_area(
            STEPS_LABEL,
            value=current.steps_text or "",
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("fix_steps", ticket_id, version),
        )
        references = st.text_area(
            REFERENCES_LABEL,
            value=current.references_text or "",
            max_chars=TEXT_MAX_LENGTH,
            key=widget_key("fix_references", ticket_id, version),
        )
        reason = st.text_area(
            REASON_LABEL,
            value="",
            max_chars=REASON_MAX_LENGTH,
            key=widget_key("fix_reason", ticket_id, version),
        )
        submitted = st.form_submit_button(
            "Registrar corrección", key=widget_key("correct", ticket_id, version)
        )
    if not submitted:
        return
    if errors := _local_errors(solution or "", reason or ""):
        for message in errors:
            st.error(message)
        return
    _mutate(
        lambda: (
            client.correct_resolution(
                session.token,
                ticket_id,
                expected_version_no=version,
                change_reason=(reason or "").strip(),
                solution_text=(solution or "").strip(),
                diagnosis=_optional(diagnosis),
                steps_text=_optional(steps),
                references_text=_optional(references),
            ).indexing
        ),
        CORRECTED,
    )


def _notice() -> bool:
    """Resultado del último envío de esta sesión; también como *toast*, visible sin desplazarse."""
    notice = state.pop_resolution_notice()
    if notice is None:
        return False
    kind, message = notice
    {"success": st.success, "error": st.error, "warning": st.warning}.get(kind, st.info)(message)
    st.toast(message)
    return True


def _stale_page_notice(
    ticket_id: int, resolution: ConfirmedResolution | None, own_notice_shown: bool
) -> None:
    """Avisa si la resolución cambió desde el último pintado y no fue por un envío de esta sesión.

    En el navegador, un envío desde una pestaña obsoleta se procesa tras volver a pintar con el
    estado actual: el formulario antiguo (alta, o corrección de una versión ya superada) deja de
    existir y el envío se descarta. Sin este aviso, el descarte pasaría inadvertido.
    """
    key = f"resolution_seen_{ticket_id}"
    current = 0 if resolution is None else resolution.current_version_no
    previous = st.session_state.get(key)
    if previous is not None and previous != current and not own_notice_shown:
        message = STALE_REGISTER_NOTICE if previous == 0 else STALE_CORRECTION_NOTICE
        st.warning(message)
        st.toast(message)
    st.session_state[key] = current


def render(client: ApiClient, session: AuthSession, detail: TicketDetail) -> None:
    ticket_id = detail.ticket.id
    with st.container(border=True):
        st.subheader(SECTION_TITLE)
        st.caption(HUMAN_CAPTION)
        own_notice_shown = _notice()
        try:
            resolution = client.get_resolution(session.token, ticket_id)
        except NotAuthenticated:
            raise
        except ApiClientError:
            st.error(LOAD_ERROR)
            return
        _stale_page_notice(ticket_id, resolution, own_notice_shown)
        if resolution is None:
            _register_form(client, session, ticket_id)
            return
        _current(resolution)
        _history(resolution)
        _correction_form(client, session, ticket_id, resolution)
