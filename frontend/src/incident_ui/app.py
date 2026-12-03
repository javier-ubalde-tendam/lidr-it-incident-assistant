import contextlib

import streamlit as st

from incident_ui import state
from incident_ui.api_client import (
    SESSION_ENDED_MESSAGE,
    ApiClient,
    ApiClientError,
    NotAuthenticated,
)
from incident_ui.config import ConfigurationError
from incident_ui.formatting import escape_markdown, format_datetime
from incident_ui.state import AuthSession
from incident_ui.views import detail, login, tickets

LOGGED_OUT_NOTICE = "Ha cerrado la sesión correctamente."


def _sidebar(client: ApiClient, session: AuthSession) -> None:
    with st.sidebar:
        st.markdown(f"**{escape_markdown(session.user.display_name)}**")
        st.caption(f"Sesión válida hasta {format_datetime(session.expires_at)}")
        if st.button("Cerrar sesión", key="logout"):
            # La sesión local se descarta aunque la API no responda.
            with contextlib.suppress(ApiClientError):
                client.logout(session.token)
            state.end_session(LOGGED_OUT_NOTICE)
            st.rerun()


def main() -> None:
    st.set_page_config(page_title="Asistente de incidencias IT", layout="wide")
    st.title("Asistente de incidencias IT")
    try:
        client = state.get_client()
    except ConfigurationError as exc:
        st.error(f"Configuración no válida: {exc}")
        st.stop()

    session = state.current_session()
    if session is None:
        login.render(client)
        return

    _sidebar(client, session)
    try:
        ticket_id = state.selected_ticket()
        if ticket_id is None:
            tickets.render(client, session)
        else:
            detail.render(client, session, ticket_id)
    except NotAuthenticated:
        state.end_session(SESSION_ENDED_MESSAGE)
        st.rerun()


main()
