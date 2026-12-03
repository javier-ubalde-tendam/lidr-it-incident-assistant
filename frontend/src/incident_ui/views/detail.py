"""Detalle de una incidencia (FR-006): datos originales, resoluciones, IA y decisión humana.

Cada bloque va en su propio recuadro para separar visualmente lo que viene del origen, lo que
son resoluciones históricas, lo que generará la IA y lo que decidirán las personas.
"""

import streamlit as st

from incident_ui import state
from incident_ui.api_client import ApiClient, ApiClientError, NotAuthenticated
from incident_ui.formatting import (
    ENTRY_TYPE_LABELS,
    NOT_AVAILABLE,
    PROVENANCE_LABELS,
    SYSTEM_EVENT_LABEL,
    VALIDATION_LABELS,
    escape_markdown,
    format_datetime,
    has_anonymization_markers,
    or_not_available,
    status_label,
    text_or_none,
)
from incident_ui.models import HistoryEntry, Resolution, TicketDetail, TicketRecord
from incident_ui.state import AuthSession

HISTORY_EXPANDED_UP_TO = 10
GENERIC_ENTRY_LABEL = "Registro"
SYSTEM_PREFIX = "[SYSTEM]"
ANONYMISATION_NOTE = (
    "Los marcadores `ph_*` sustituyen datos personales u organizativos anonimizados en el "
    "origen; se muestran tal cual."
)
IMPORTED_WARNING = (
    "**Resolución importada · {validation}.** Esta resolución no ha sido validada por un técnico "
    "y no debe interpretarse como una solución aplicada ni confirmada."
)
PROVENANCE_CAPTION = (
    "La procedencia «Importada» indica texto cargado desde un origen externo; la API no informa "
    "de si fue redactado por una persona o generado automáticamente."
)


def _field(label: str, value: str) -> str:
    return f"**{label}**  \n{value}"


def _metadata(ticket: TicketRecord) -> None:
    cells = [
        ("Incidencia", escape_markdown(ticket.external_id)),
        ("Origen", escape_markdown(ticket.source_key)),
        ("Estado", status_label(ticket.status)),
        ("Estado en origen", or_not_available(ticket.source_status)),
        ("Prioridad", or_not_available(ticket.priority)),
        ("Categoría", or_not_available(ticket.category)),
        ("Equipo asignado", or_not_available(ticket.assignment_group)),
        ("Apertura", format_datetime(ticket.opened_at)),
        ("Resolución", format_datetime(ticket.resolved_at)),
        ("Cierre", format_datetime(ticket.closed_at)),
    ]
    for start in range(0, len(cells), 5):
        for column, (label, value) in zip(st.columns(5), cells[start : start + 5], strict=False):
            column.markdown(_field(label, value))


def _entry_label(entry: HistoryEntry) -> str:
    if entry.entry_type is not None:
        return ENTRY_TYPE_LABELS.get(entry.entry_type, entry.entry_type)
    if entry.content.startswith(SYSTEM_PREFIX):
        return SYSTEM_EVENT_LABEL
    return GENERIC_ENTRY_LABEL


def _history(detail: TicketDetail) -> None:
    entries = detail.history
    if not entries:
        st.caption("Sin historial de comentarios ni cambios.")
        return
    title = f"Historial ({len(entries)} entradas, más recientes primero)"
    with st.expander(title, expanded=len(entries) <= HISTORY_EXPANDED_UP_TO):
        if detail.history_truncated:
            st.caption("Se muestran las 50 entradas más recientes del historial.")
        for position, entry in enumerate(entries):
            author = text_or_none(entry.author)
            parts = [_entry_label(entry), format_datetime(entry.entry_at)]
            st.caption(" · ".join(parts + ([author] if author else [])))
            st.markdown(escape_markdown(entry.content))
            if position < len(entries) - 1:
                st.divider()


def _original_data(detail: TicketDetail) -> None:
    ticket = detail.ticket
    with st.container(border=True):
        st.subheader("Datos originales")
        st.caption("Tal como se importaron del sistema de origen; no se modifican.")
        _metadata(ticket)
        st.markdown("**Descripción**")
        st.markdown(or_not_available(ticket.description))
        if summary := text_or_none(ticket.summary):
            st.markdown("**Resumen**")
            st.markdown(escape_markdown(summary))
        else:
            st.caption("Este ticket no tiene resumen en el sistema de origen.")
        texts = [ticket.short_description, ticket.description, ticket.summary]
        texts += [entry.content for entry in detail.history]
        if has_anonymization_markers(*texts):
            st.caption(ANONYMISATION_NOTE)
        _history(detail)


def _resolution(resolution: Resolution) -> None:
    confirmed = resolution.provenance == "technician_confirmed"
    validation = VALIDATION_LABELS.get(resolution.validation_status, resolution.validation_status)
    provenance = PROVENANCE_LABELS.get(resolution.provenance, resolution.provenance)
    with st.container(border=True):
        if confirmed:
            author = resolution.confirmed_by.display_name if resolution.confirmed_by else None
            st.success(
                f"**Resolución confirmada por {escape_markdown(author or NOT_AVAILABLE)}** · "
                f"{format_datetime(resolution.confirmed_at)}"
            )
        else:
            st.warning(IMPORTED_WARNING.format(validation=validation))
        st.caption(
            f"Procedencia: {provenance} · Estado: {validation} · Versión {resolution.version_no}"
        )
        st.markdown("**Solución**")
        st.markdown(escape_markdown(resolution.solution_text))
        for label, text in (
            ("Diagnóstico", resolution.diagnosis),
            ("Pasos", resolution.steps_text),
            ("Referencias", resolution.references_text),
        ):
            if shown := text_or_none(text):
                st.markdown(f"**{label}**")
                st.markdown(escape_markdown(shown))


def _resolutions(detail: TicketDetail) -> None:
    with st.container(border=True):
        st.subheader("Resoluciones históricas")
        if not detail.resolutions:
            st.info("Este ticket no tiene resoluciones registradas.")
            return
        if any(r.provenance == "imported" for r in detail.resolutions):
            st.caption(PROVENANCE_CAPTION)
        for resolution in detail.resolutions:
            _resolution(resolution)


def _reserved_sections(detail: TicketDetail) -> None:
    with st.container(border=True):
        st.subheader("Resultados de IA")
        st.caption(
            "Reservado: aquí se mostrarán el triage y la investigación generados por IA, "
            "separados de los datos originales."
        )
        if detail.latest_analysis is None:
            st.info(
                "Todavía no hay análisis automático de esta incidencia. "
                "Esta función se incorporará en una versión posterior."
            )
        else:
            st.info("Hay un análisis automático disponible para esta incidencia.")
    with st.container(border=True):
        st.subheader("Decisión humana")
        st.caption("Reservado: aquí se mostrará la decisión sobre la asignación y su autor.")
        if detail.latest_decision is None:
            st.info("Todavía no hay decisión humana registrada.")
        else:
            st.info("Hay una decisión humana registrada para esta incidencia.")


def render(client: ApiClient, session: AuthSession, ticket_id: int) -> None:
    if st.button("‹ Volver al listado", key="detail_back"):
        state.clear_selection()
        st.rerun()
    try:
        detail = client.get_ticket(session.token, ticket_id)
    except NotAuthenticated:
        raise
    except ApiClientError as exc:
        st.error(exc.user_message)
        return

    st.header(escape_markdown(detail.ticket.short_description))
    st.caption(
        f"{escape_markdown(detail.ticket.external_id)} · {status_label(detail.ticket.status)}"
    )
    _original_data(detail)
    _resolutions(detail)
    _reserved_sections(detail)
