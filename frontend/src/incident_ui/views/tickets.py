"""Listado de incidencias con búsqueda, filtros, paginación e indicador de análisis (FR-005)."""

import math
from collections.abc import Callable, Sequence
from typing import Any

import streamlit as st

from incident_ui import state
from incident_ui.api_client import ApiClient, ApiClientError, NotAuthenticated, TicketFilters
from incident_ui.formatting import (
    STATUS_LABELS,
    escape_markdown,
    format_datetime,
    or_not_available,
    status_label,
)
from incident_ui.models import CatalogEntry, TicketListItem, TicketPage
from incident_ui.state import AuthSession

PAGE_SIZE = 25
ROW_WIDTHS = [1.4, 5, 1.5, 1.4]
FILTER_FIELDS = ("q", "status", "priority", "category", "team", "has_analysis")
ANALYSIS_LABELS = {True: "Con análisis", False: "Sin análisis"}


def _clear_filters() -> None:
    state.save_filters({})
    state.set_page(1)
    for field in FILTER_FIELDS:
        st.session_state.pop(f"filter_{field}", None)


def _select(
    label: str,
    field: str,
    values: Sequence[str | bool],
    saved: Any,
    all_label: str,
    describe: Callable[[Any], str],
    disabled: bool = False,
) -> Any:
    options: list[Any] = [None, *values]
    if saved is not None and saved not in options:
        options.append(saved)
    return st.selectbox(
        label,
        options,
        index=options.index(saved),
        key=f"filter_{field}",
        format_func=lambda value: all_label if value is None else describe(value),
        disabled=disabled,
    )


def _catalog_describer(entries: Sequence[CatalogEntry]) -> Callable[[Any], str]:
    counts = {entry.value: entry.ticket_count for entry in entries}

    def describe(value: Any) -> str:
        return f"{value} ({counts[value]})" if value in counts else str(value)

    return describe


def _filter_form(catalog_values: dict[str, Sequence[CatalogEntry]]) -> None:
    saved = state.saved_filters()
    with st.form("ticket_filters_form"):
        text = st.text_input(
            "Buscar",
            value=saved.get("q", ""),
            key="filter_q",
            placeholder="Identificador o título",
        )
        columns = st.columns(5)
        with columns[0]:
            status = _select(
                "Estado", "status", list(STATUS_LABELS), saved.get("status"), "Todos", status_label
            )
        chosen: dict[str, Any] = {}
        for column, (field, label, all_label) in zip(
            columns[1:4],
            (
                ("priority", "Prioridad", "Todas"),
                ("category", "Categoría", "Todas"),
                ("team", "Equipo", "Todos"),
            ),
            strict=True,
        ):
            entries = catalog_values[field]
            with column:
                chosen[field] = _select(
                    label,
                    field,
                    [e.value for e in entries],
                    saved.get(field),
                    all_label,
                    _catalog_describer(entries),
                    disabled=not entries and saved.get(field) is None,
                )
        with columns[4]:
            has_analysis = _select(
                "Análisis",
                "has_analysis",
                [True, False],
                saved.get("has_analysis"),
                "Todos",
                lambda value: ANALYSIS_LABELS[bool(value)],
            )
        submitted = st.form_submit_button("Aplicar filtros", key="filter_submit", type="primary")

    empty = [
        label
        for field, label in (
            ("priority", "prioridad"),
            ("category", "categoría"),
            ("team", "equipo"),
        )
        if not catalog_values[field]
    ]
    if empty:
        st.caption(f"Sin valores en el catálogo para: {', '.join(empty)}.")
    st.button("Limpiar filtros", key="filter_clear", on_click=_clear_filters, disabled=not saved)
    if submitted:
        selected = {"q": text.strip(), "status": status, "has_analysis": has_analysis, **chosen}
        state.save_filters({k: v for k, v in selected.items() if v not in (None, "")})
        state.set_page(1)
        st.rerun()


def _active_filters() -> TicketFilters:
    saved = state.saved_filters()
    return TicketFilters(
        q=saved.get("q"),
        status=saved.get("status"),
        priority=saved.get("priority"),
        category=saved.get("category"),
        team=saved.get("team"),
        has_analysis=saved.get("has_analysis"),
    )


def _pagination(page: TicketPage, pages: int) -> None:
    summary, previous, current, following = st.columns(
        [3, 1.5, 1.7, 1.5], vertical_alignment="center"
    )
    noun = "incidencia" if page.total == 1 else "incidencias"
    summary.markdown(f"**{page.total} {noun}**")
    if previous.button("Anterior", key="page_previous", disabled=page.page <= 1, width="stretch"):
        state.set_page(page.page - 1)
        st.rerun()
    current.markdown(f"Página {page.page} de {pages}")
    if following.button("Siguiente", key="page_next", disabled=page.page >= pages, width="stretch"):
        state.set_page(page.page + 1)
        st.rerun()


def _row(item: TicketListItem) -> None:
    with st.container(border=True):
        identity, main, analysis, action = st.columns(ROW_WIDTHS, vertical_alignment="center")
        identity.markdown(f"**{escape_markdown(item.external_id)}**")
        identity.caption(status_label(item.status))
        main.markdown(escape_markdown(item.short_description))
        main.caption(
            " · ".join(
                (
                    f"Prioridad: {or_not_available(item.priority)}",
                    f"Categoría: {or_not_available(item.category)}",
                    f"Equipo: {or_not_available(item.assignment_group)}",
                    f"Apertura: {format_datetime(item.opened_at)}",
                )
            )
        )
        analysis.markdown(
            ANALYSIS_LABELS[True] if item.has_analysis else f":gray[{ANALYSIS_LABELS[False]}]"
        )
        if action.button("Ver detalle", key=f"open_{item.id}", width="stretch"):
            state.select_ticket(item.id)
            st.rerun()


def _table(page: TicketPage) -> None:
    for item in page.items:
        _row(item)


def render(client: ApiClient, session: AuthSession) -> None:
    st.header("Incidencias")
    try:
        catalog = client.catalog(session.token)
        _filter_form(
            {"priority": catalog.priorities, "category": catalog.categories, "team": catalog.teams}
        )
        page = client.list_tickets(
            session.token, _active_filters(), page=state.get_page(), page_size=PAGE_SIZE
        )
    except NotAuthenticated:
        raise
    except ApiClientError as exc:
        st.error(exc.user_message)
        st.button("Reintentar", key="retry")
        return

    if page.total == 0:
        if state.saved_filters():
            st.info("No hay incidencias que coincidan con los filtros seleccionados.")
        else:
            st.info(
                "No hay incidencias almacenadas todavía. Impórtelas con la herramienta de "
                "importación (scripts/import_tickets.py)."
            )
        return

    pages = math.ceil(page.total / page.page_size)
    if page.page > pages:
        state.set_page(pages)
        st.rerun()
    _pagination(page, pages)
    _table(page)
