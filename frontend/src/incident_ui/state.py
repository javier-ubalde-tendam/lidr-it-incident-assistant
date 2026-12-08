"""Estado de la sesión de Streamlit: token, usuario y selección viven solo en `st.session_state`.

Nunca se usan cachés compartidas (`st.cache_*`) para datos de sesión, credenciales o tokens.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import streamlit as st

from incident_ui.api_client import SESSION_ENDED_MESSAGE, ApiClient
from incident_ui.config import load_settings
from incident_ui.models import LoginResult, UserInfo

CLIENT_KEY = "api_client"
SESSION_KEY = "auth_session"
NOTICE_KEY = "login_notice"
SELECTED_TICKET_KEY = "selected_ticket_id"
FILTERS_KEY = "ticket_filters"
PAGE_KEY = "ticket_page"
ANALYSIS_NOTICE_KEY = "analysis_notice"
DECISION_NOTICE_KEY = "decision_notice"
RESOLUTION_NOTICE_KEY = "resolution_notice"

# Todo el estado que pertenece a una sesión autenticada y debe descartarse al cerrarla.
_SESSION_SCOPED_KEYS = (
    SESSION_KEY,
    SELECTED_TICKET_KEY,
    FILTERS_KEY,
    PAGE_KEY,
    ANALYSIS_NOTICE_KEY,
    DECISION_NOTICE_KEY,
)
_FILTER_WIDGET_PREFIX = "filter_"


@dataclass(frozen=True)
class AuthSession:
    token: str = field(repr=False)
    user: UserInfo
    expires_at: datetime


def get_client() -> ApiClient:
    """Cliente de esta sesión del navegador; sin estado de autenticación propio."""
    if CLIENT_KEY not in st.session_state:
        st.session_state[CLIENT_KEY] = ApiClient(load_settings())
    client: ApiClient = st.session_state[CLIENT_KEY]
    return client


def start_session(result: LoginResult) -> None:
    st.session_state[SESSION_KEY] = AuthSession(result.access_token, result.user, result.expires_at)


def current_session() -> AuthSession | None:
    """Sesión vigente; si ha pasado su caducidad se descarta antes de cualquier petición."""
    session: AuthSession | None = st.session_state.get(SESSION_KEY)
    if session is not None and session.expires_at <= datetime.now(UTC):
        end_session(SESSION_ENDED_MESSAGE)
        return None
    return session


def end_session(notice: str | None = None) -> None:
    for key in _SESSION_SCOPED_KEYS:
        st.session_state.pop(key, None)
    for key in [k for k in st.session_state if str(k).startswith(_FILTER_WIDGET_PREFIX)]:
        del st.session_state[key]
    if notice:
        st.session_state[NOTICE_KEY] = notice


def pop_notice() -> str | None:
    notice: str | None = st.session_state.pop(NOTICE_KEY, None)
    return notice


def set_analysis_notice(kind: str, message: str) -> None:
    """Aviso (`info`, `warning` o `error`) que sobrevive al `st.rerun()` tras analizar."""
    st.session_state[ANALYSIS_NOTICE_KEY] = (kind, message)


def pop_analysis_notice() -> tuple[str, str] | None:
    notice: tuple[str, str] | None = st.session_state.pop(ANALYSIS_NOTICE_KEY, None)
    return notice


def set_decision_notice(kind: str, message: str) -> None:
    """Aviso (`success`, `info`, `warning` o `error`) que sobrevive al `st.rerun()` tras decidir."""
    st.session_state[DECISION_NOTICE_KEY] = (kind, message)


def pop_decision_notice() -> tuple[str, str] | None:
    notice: tuple[str, str] | None = st.session_state.pop(DECISION_NOTICE_KEY, None)
    return notice


def set_resolution_notice(kind: str, message: str) -> None:
    """Aviso que sobrevive al `st.rerun()` tras registrar o corregir una resolución."""
    st.session_state[RESOLUTION_NOTICE_KEY] = (kind, message)


def pop_resolution_notice() -> tuple[str, str] | None:
    notice: tuple[str, str] | None = st.session_state.pop(RESOLUTION_NOTICE_KEY, None)
    return notice


def selected_ticket() -> int | None:
    selected: int | None = st.session_state.get(SELECTED_TICKET_KEY)
    return selected


def select_ticket(ticket_id: int) -> None:
    st.session_state.pop(ANALYSIS_NOTICE_KEY, None)
    st.session_state.pop(DECISION_NOTICE_KEY, None)
    st.session_state[SELECTED_TICKET_KEY] = ticket_id


def clear_selection() -> None:
    st.session_state.pop(SELECTED_TICKET_KEY, None)


def get_page() -> int:
    page: int = st.session_state.get(PAGE_KEY, 1)
    return page


def set_page(page: int) -> None:
    st.session_state[PAGE_KEY] = page


def saved_filters() -> dict[str, Any]:
    filters: dict[str, Any] = st.session_state.get(FILTERS_KEY, {})
    return filters


def save_filters(filters: dict[str, Any]) -> None:
    st.session_state[FILTERS_KEY] = filters
