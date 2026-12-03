"""Guarda contra consumo accidental de la API real (T016; FR-044, MVP-12, R-02).

Fuera de la capa `provider`, el conftest elimina `OPENAI_API_KEY` y apunta `OPENAI_BASE_URL` a un
puerto local cerrado: cualquier llamada accidental falla en local y sin coste.
"""

import os

import openai
import pytest
from openai import OpenAI

from tests.conftest import CLOSED_PORT_BASE_URL

pytestmark = pytest.mark.req("002:FR-044", "MVP-12", "002:R-02")


def test_the_api_key_is_removed_from_the_process_environment() -> None:
    assert "OPENAI_API_KEY" not in os.environ


def test_the_base_url_points_to_a_closed_local_port() -> None:
    assert os.environ["OPENAI_BASE_URL"] == CLOSED_PORT_BASE_URL
    assert CLOSED_PORT_BASE_URL.startswith("http://127.0.0.1:")


def test_a_client_built_from_the_environment_fails_with_a_local_connection_error() -> None:
    client = OpenAI(api_key="sk-offline-guard", max_retries=0, timeout=5)

    with pytest.raises(openai.APIConnectionError):
        client.responses.create(model="gpt-6-luna", input="hola")


def test_a_client_without_an_explicit_key_cannot_even_be_built() -> None:
    with pytest.raises(openai.OpenAIError):
        OpenAI()
