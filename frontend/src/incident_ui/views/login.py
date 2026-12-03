"""Pantalla de identificación (FR-001). El nombre de usuario se envía tal como se escribe."""

import re

import streamlit as st

from incident_ui import state
from incident_ui.api_client import ApiClient, ApiClientError

USERNAME_FORMAT = re.compile(r"[a-z0-9._-]{3,64}")
PASSWORD_MAX_LENGTH = 256

USERNAME_HINT = (
    "Nombre de usuario: de 3–64 caracteres, solo minúsculas (a-z), dígitos (0-9), "
    "punto, guion y guion bajo (. - _). Se envía tal como lo escribe, sin cambiarlo."
)
USERNAME_FORMAT_ERROR = "El nombre de usuario no cumple el formato permitido. " + USERNAME_HINT
PASSWORD_REQUIRED_ERROR = "Introduzca la contraseña."
PASSWORD_TOO_LONG_ERROR = f"La contraseña no puede superar los {PASSWORD_MAX_LENGTH} caracteres."


def _validation_error(username: str, password: str) -> str | None:
    if USERNAME_FORMAT.fullmatch(username) is None:
        return USERNAME_FORMAT_ERROR
    if not password:
        return PASSWORD_REQUIRED_ERROR
    if len(password) > PASSWORD_MAX_LENGTH:
        return PASSWORD_TOO_LONG_ERROR
    return None


def render(client: ApiClient) -> None:
    st.subheader("Identificación")
    if notice := state.pop_notice():
        st.warning(notice)

    with st.form("login_form"):
        username = st.text_input("Nombre de usuario", key="login_username")
        st.caption(USERNAME_HINT)
        password = st.text_input("Contraseña", type="password", key="login_password")
        submitted = st.form_submit_button("Acceder", key="login_submit", type="primary")

    if not submitted:
        return
    if error := _validation_error(username, password):
        st.error(error)
        return
    try:
        result = client.login(username, password)
    except ApiClientError as exc:
        st.error(exc.user_message)
        return
    state.start_session(result)
    st.rerun()
