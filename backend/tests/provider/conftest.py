"""Tests opt-in con el proveedor real de embeddings (`pytest -m provider`).

Se omiten salvo que se seleccione el marcador `provider` **y** exista `OPENAI_API_KEY` en el
entorno del contenedor de tests (Compose no la propaga: se pasa con `-e OPENAI_API_KEY`). Realizan
llamadas reales de pago a la API (Constitution IV).
"""

import json
import os
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import Settings
from tests.conftest import _reports_dir, truncate_all_tables
from tests.provider import i2d2_harness as h

SELECTED_PROVIDER = re.compile(r"(?<!not )\bprovider\b")


def ensure_opt_in(config: pytest.Config) -> None:
    """Omite salvo `-m provider` y clave presente; vale también para fixtures de sesión."""
    if not SELECTED_PROVIDER.search(config.getoption("markexpr") or ""):
        pytest.skip("Test opt-in: ejecútalo con `-m provider`.")
    if not os.environ.get("OPENAI_API_KEY"):
        pytest.skip("Falta OPENAI_API_KEY en el entorno.")


@pytest.fixture(autouse=True)
def require_explicit_opt_in(request: pytest.FixtureRequest) -> None:
    ensure_opt_in(request.config)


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


# --- Mundos de I2-D2 (T030/T031): bases aisladas compartidas por toda la sesión -------------


class Registry:
    """Mundos creados y consumo de embeddings; se vuelca a `provider-consumption.json` al final."""

    def __init__(self, logs: h.LogCapture) -> None:
        self.logs = logs
        self.worlds: list[h.World] = []
        self.embedding_phases: list[dict[str, object]] = []
        self.checks: dict[str, object] = {}

    def embedding_phase(self, phase: str, calls: int, tokens: int) -> None:
        self.embedding_phases.append({"phase": phase, "calls": calls, "input_tokens": tokens})


@pytest.fixture(scope="session")
def i2d2_registry(request: pytest.FixtureRequest) -> Iterator[Registry]:
    ensure_opt_in(request.config)
    with h.capture_logs() as logs:
        registry = Registry(logs)
        yield registry
    calls, tokens = logs.embedding_tokens()
    document = {
        "date_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "llm_models": {
            "triage": os.environ.get("TRIAGE_LLM_MODEL") or "(por defecto)",
            "investigator": os.environ.get("INVESTIGATOR_LLM_MODEL") or "(por defecto)",
        },
        "embeddings": {
            "model": "text-embedding-3-small@1536",
            "total_calls": calls,
            "total_input_tokens": tokens,
            "phases": registry.embedding_phases,
        },
        "checks": registry.checks,
        "analyses": [row for world in registry.worlds for row in world.consumption],
    }
    directory = Path(_reports_dir())
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "provider-consumption.json").write_text(
        json.dumps(document, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _indexed_world(
    registry: Registry,
    database_factory: Callable[[], str],
    samples_dir: Path,
    name: str,
    file_name: str,
    expected_indexed: int,
) -> h.World:
    world = h.build_world(
        name,
        database_factory,
        api_key=h.api_key(),
        logs=registry.logs,
    )
    registry.worlds.append(world)
    calls_before, tokens_before = registry.logs.embedding_tokens()
    report = h.import_fixture(world, samples_dir, file_name, index=True)
    calls_after, tokens_after = registry.logs.embedding_tokens()
    registry.embedding_phase(
        f"index:{name}", calls_after - calls_before, tokens_after - tokens_before
    )
    assert report.exit_code == 0, f"importación fallida: {report.fatal_error}"
    indexed = world._scalar(
        "SELECT count(DISTINCT ticket_id) FROM index_documents WHERE status = 'indexed'"
    )
    assert indexed == expected_indexed, (
        f"{name}: {indexed} indexados, se esperaban {expected_indexed}"
    )
    return world


@pytest.fixture(scope="session")
def i2d2_main(
    i2d2_registry: Registry, database_factory: Callable[[], str], samples_dir: Path
) -> h.World:
    """`batch-v2.json` completo, 20 cerrados elegibles indexados con embeddings reales."""
    return _indexed_world(i2d2_registry, database_factory, samples_dir, "main", h.BATCH, 20)


@pytest.fixture(scope="session")
def i2d2_synth(
    i2d2_registry: Registry, database_factory: Callable[[], str], samples_dir: Path
) -> h.World:
    """Escenario `synthetic_only` en una base **independiente** (2 elegibles indexados)."""
    return _indexed_world(i2d2_registry, database_factory, samples_dir, "synth", h.SYNTH_BATCH, 2)


@pytest.fixture(scope="session")
def i2d2_closed_embeddings(i2d2_registry: Registry, i2d2_main: h.World) -> h.World:
    """Misma base del lote principal con embeddings de agentes inalcanzables y LLM operativo."""
    world = h.build_world(
        "main-embeddings-unreachable",
        lambda: i2d2_main.url,
        api_key=h.api_key(),
        logs=i2d2_registry.logs,
        embedding_provider=h.closed_embedding_provider(),
        url=i2d2_main.url,
    )
    i2d2_registry.worlds.append(world)
    return world
