"""Tests opt-in con el proveedor real de embeddings (`pytest -m provider`).

Se omiten salvo que se seleccione el marcador `provider` **y** exista `OPENAI_API_KEY` en el
entorno del contenedor de tests (Compose no la propaga: se pasa con `-e OPENAI_API_KEY`). Realizan
llamadas reales de pago a la API (Constitution IV).
"""

import os
import re
from collections.abc import Iterator

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import Settings
from tests.conftest import truncate_all_tables

SELECTED_PROVIDER = re.compile(r"(?<!not )\bprovider\b")


@pytest.fixture(autouse=True)
def require_explicit_opt_in(request: pytest.FixtureRequest) -> None:
    if not SELECTED_PROVIDER.search(request.config.getoption("markexpr") or ""):
        pytest.skip("Test opt-in: ejecútalo con `-m provider`.")
    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("Falta OPENAI_API_KEY en el entorno.")


@pytest.fixture
def real_deps(db_engine: Engine, migrated_database_url: str) -> Iterator[AppDependencies]:
    settings = Settings(
        database_url=SecretStr(migrated_database_url),
        embedding_provider="openai",
        openai_api_key=SecretStr(os.environ["OPENAI_API_KEY"]),
    )
    dependencies = build_dependencies(settings)
    try:
        yield dependencies
    finally:
        dependencies.close()
        truncate_all_tables(db_engine)
