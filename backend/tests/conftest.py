import json
import os
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from incident_assistant.config import Settings
from incident_assistant.db import Base
from incident_assistant.db.migrations import alembic_config

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
TEST_LAYERS = ("unit", "integration", "acceptance", "regression", "provider")
# Puerto local sin servicio: cualquier llamada accidental al proveedor falla en local y sin coste.
CLOSED_PORT_BASE_URL = "http://127.0.0.1:9/v1"

DatabaseFactory = Callable[[], str]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Asigna el marcador de capa según el directorio del test (tests/<capa>/...)."""
    for item in items:
        relative = Path(str(item.path)).resolve().relative_to(BACKEND_DIR / "tests")
        if relative.parts and relative.parts[0] in TEST_LAYERS:
            item.add_marker(getattr(pytest.mark, relative.parts[0]))


@pytest.fixture(autouse=True)
def offline_api_guard(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fuera de la capa `provider` impide el consumo accidental de la API real (T016)."""
    if request.node.get_closest_marker("provider") is not None:
        return
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", CLOSED_PORT_BASE_URL)


# --- Trazabilidad requisito → tests → resultado (Constitution VII) -----------------------


def _reports_dir() -> Path:
    configured = os.environ.get("REPORTS_DIR")
    if configured:
        return Path(configured)
    container_dir = Path("/reports")
    return container_dir if container_dir.is_dir() else REPO_ROOT / "reports"


class TraceabilityPlugin:
    def __init__(self) -> None:
        self._requirements: dict[str, list[str]] = {}
        self._outcomes: dict[str, str] = {}

    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> None:
        for item in items:
            ids = [str(arg) for mark in item.iter_markers("req") for arg in mark.args]
            self._requirements[item.nodeid] = ids

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed:
            self._outcomes[report.nodeid] = "failed"
        elif report.when == "call" or (report.when == "setup" and report.skipped):
            self._outcomes[report.nodeid] = "skipped" if report.skipped else "passed"

    def build_report(self) -> dict[str, object]:
        by_requirement: dict[str, list[dict[str, str]]] = defaultdict(list)
        without_requirement: list[str] = []
        for nodeid, ids in self._requirements.items():
            outcome = self._outcomes.get(nodeid, "not_run")
            if not ids:
                without_requirement.append(nodeid)
            for requirement in ids:
                by_requirement[requirement].append({"test": nodeid, "outcome": outcome})
        return {
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "requirements": {key: by_requirement[key] for key in sorted(by_requirement)},
            "tests_without_requirement": sorted(without_requirement),
        }

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if session.config.option.collectonly:
            return
        directory = _reports_dir()
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "traceability.json").write_text(
            json.dumps(self.build_report(), indent=2, ensure_ascii=False), encoding="utf-8"
        )


def pytest_configure(config: pytest.Config) -> None:
    config.pluginmanager.register(TraceabilityPlugin(), "traceability")


# --- Base de datos temporal sobre PostgreSQL + pgvector reales ----------------------------


@pytest.fixture(scope="session")
def database_factory() -> Iterator[DatabaseFactory]:
    """Crea bases `ia_test_<uuid>` vacías en el servidor de Compose y las elimina al final."""
    if not os.environ.get("DATABASE_URL"):
        pytest.fail("DATABASE_URL no está definida: los tests de integración requieren PostgreSQL")
    settings = Settings()  # type: ignore[call-arg]
    admin_url = settings.test_database_admin_url.get_secret_value()
    base_url = make_url(settings.database_url.get_secret_value())
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    created: list[str] = []

    def create_database() -> str:
        name = f"ia_test_{uuid.uuid4().hex}"
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        created.append(name)
        return base_url.set(database=name).render_as_string(hide_password=False)

    yield create_database

    with admin_engine.connect() as connection:
        for name in created:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin_engine.dispose()


@pytest.fixture(scope="session")
def migrated_database_url(database_factory: DatabaseFactory) -> str:
    url = database_factory()
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture(scope="session")
def db_engine(migrated_database_url: str) -> Iterator[Engine]:
    engine = create_engine(migrated_database_url)
    yield engine
    engine.dispose()


def truncate_all_tables(engine: Engine) -> None:
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """Sesión sobre la BD migrada compartida; vacía las tablas del modelo al terminar."""
    session = Session(db_engine)
    try:
        yield session
    finally:
        session.close()
        truncate_all_tables(db_engine)


# --- Datasets sintéticos -------------------------------------------------------------------


@pytest.fixture
def deps(db_engine: Engine, migrated_database_url: str) -> Iterator[Any]:
    """Dependencias de la aplicación sobre la BD de pruebas; vacía las tablas al terminar."""
    from incident_assistant.bootstrap import build_dependencies

    settings = Settings(database_url=migrated_database_url, embedding_provider="none")  # type: ignore[call-arg]
    dependencies = build_dependencies(settings)
    try:
        yield dependencies
    finally:
        dependencies.close()
        truncate_all_tables(db_engine)


@pytest.fixture
def fake_provider() -> Any:
    """Proveedor de embeddings determinista que registra llamadas y textos recibidos."""
    from tests.support.fake_embedding_provider import FakeEmbeddingProvider

    return FakeEmbeddingProvider()


@pytest.fixture
def make_deps(
    db_engine: Engine, migrated_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., Any]]:
    """Fábrica de dependencias con indexación sobre la BD de pruebas (sin llamadas a OpenAI).

    `make_deps(provider, **ajustes)` inyecta el proveedor indicado; los ajustes (p. ej.
    `embedding_batch_size=2`) sobrescriben la configuración. Un `AGENT_SEARCH_MAX_TOP_K` heredado
    de `.env` vía Compose no debe interferir con los límites de búsqueda que fija cada test.
    """
    monkeypatch.delenv("AGENT_SEARCH_MAX_TOP_K", raising=False)
    from pydantic import SecretStr

    from incident_assistant.bootstrap import build_dependencies

    created: list[Any] = []

    def make(provider: Any, **overrides: Any) -> Any:
        values: dict[str, Any] = {
            "database_url": migrated_database_url,
            "embedding_provider": "openai",
            "openai_api_key": SecretStr("sk-no-real-key"),
        }
        settings = Settings(**(values | overrides))
        dependencies = build_dependencies(settings, embedding_provider=provider)
        created.append(dependencies)
        return dependencies

    yield make
    for dependencies in created:
        dependencies.close()
    truncate_all_tables(db_engine)


@pytest.fixture
def indexing_deps(make_deps: Callable[..., Any], fake_provider: Any) -> Any:
    return make_deps(fake_provider)


@pytest.fixture(scope="session")
def samples_dir() -> Path:
    container_dir = Path("/data/samples")
    return container_dir if container_dir.is_dir() else REPO_ROOT / "data" / "samples"


@pytest.fixture(scope="session")
def contracts_dir() -> Path:
    """Contratos de la feature (`specs/001-.../contracts`), montados en `/specs` en Compose."""
    container_dir = Path("/specs/001-ticket-import-indexing/contracts")
    local_dir = REPO_ROOT / "specs" / "001-ticket-import-indexing" / "contracts"
    directory = container_dir if container_dir.is_dir() else local_dir
    if not directory.is_dir():
        pytest.fail(f"No se encuentran los contratos de la feature en {directory}")
    return directory
