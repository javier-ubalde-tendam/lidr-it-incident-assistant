"""BD aislada por escenario del arnés de evaluación (T048) sobre PostgreSQL real y sin proveedores.

Importa synthetic-v1 con la CLI de 001 **sin indexar** (sin embeddings ni LLM): verifica la
preparación, el *preflight* de la BD, el usuario de evaluación, la composición `search_down` con un
cliente real hacia un puerto cerrado, el registro controlado de `kb_cycle` y las guardas de nombres.
"""

import json
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from evals.common.database import (
    DraftNotReviewed,
    EvalDatabaseServer,
    ScenarioWorld,
    UnsafeDatabaseName,
    apply_writes,
    database_name,
    prepare_scenario,
)
from evals.common.dataset import Dataset, load_dataset
from evals.common.preflight import check_environment
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from incident_assistant.config import Settings
from incident_assistant.db.migrations import alembic_config
from incident_assistant.embeddings.providers.base import EmbeddingProviderError
from incident_assistant.retrieval.models import SearchRequest

pytestmark = pytest.mark.req("FR-045", "FR-047", "RA-05")

DATASET_DIR = Path(__file__).resolve().parents[3] / "evals" / "datasets" / "synthetic-v1"


@pytest.fixture
def eval_settings(migrated_database_url: str) -> Settings:
    # Embeddings «openai» con clave ficticia solo para componer `search_down`: no se indexa.
    return Settings(  # type: ignore[call-arg]
        database_url=SecretStr(migrated_database_url),
        embedding_provider="openai",
        openai_api_key=SecretStr("clave-ficticia-sin-valor"),
        llm_provider="none",
    )


@pytest.fixture
def server(eval_settings: Settings) -> Iterator[EvalDatabaseServer]:
    instance = EvalDatabaseServer(eval_settings)
    created_before = set(instance.list_eval_databases())
    yield instance
    for name in set(instance.list_eval_databases()) - created_before:
        instance.drop(name)
    instance.close()


def prepare(
    server: EvalDatabaseServer, settings: Settings, scenario: str, dataset: Dataset | None = None
) -> ScenarioWorld:
    run_id = uuid.uuid4().hex
    return prepare_scenario(
        server,
        dataset or load_dataset(DATASET_DIR),
        scenario,
        settings,
        run_id=run_id,
        username=f"evaluacion.{run_id[:8]}",
        allow_index=False,
    )


def scalar(world: ScenarioWorld, sql: str) -> Any:
    with world.engine.connect() as connection:
        return connection.execute(text(sql)).scalar()


def test_main_scenario_is_imported_with_the_001_cli_and_passes_the_db_preflight(
    server: EvalDatabaseServer, eval_settings: Settings
) -> None:
    world = prepare(server, eval_settings, "main")
    try:
        assert world.database.startswith("ia_eval_") and world.database.endswith("_main")
        assert world.import_exit_codes == {"corpus": 0, "queries": 0}
        assert world.problems == []
        assert scalar(world, "SELECT count(*) FROM tickets") == 71
        assert scalar(world, "SELECT count(*) FROM tickets WHERE is_search_eligible") == 40
        assert scalar(world, "SELECT count(*) FROM ticket_resolutions") == 27
        assert (
            scalar(
                world,
                "SELECT count(*) FROM tickets WHERE external_id LIKE 'EVAL-Q-%' AND "
                "(category IS NOT NULL OR priority IS NOT NULL OR assignment_group IS NOT NULL)",
            )
            == 0
        )
        assert scalar(world, "SELECT count(*) FROM index_chunks") == 0  # sin indexar
        assert scalar(world, "SELECT count(*) FROM users") == 1
        assert world.user.display_name.startswith("Usuario de evaluación")
        assert world.ticket_id("EVAL-Q-001") > 0
    finally:
        world.close()


def test_empty_index_has_catalog_but_no_eligible_ticket(
    server: EvalDatabaseServer, eval_settings: Settings
) -> None:
    world = prepare(server, eval_settings, "empty_index")
    try:
        assert world.problems == []
        assert scalar(world, "SELECT count(*) FROM tickets WHERE is_search_eligible") == 0
        assert scalar(world, "SELECT count(*) FROM ticket_resolutions") == 0
        assert scalar(world, "SELECT count(DISTINCT assignment_group) FROM tickets") == 6
    finally:
        world.close()


def test_search_down_composes_an_unreachable_agent_embedding_provider(
    server: EvalDatabaseServer, eval_settings: Settings
) -> None:
    world = prepare(server, eval_settings, "search_down")
    try:
        assert world.problems == []
        with pytest.raises(EmbeddingProviderError):
            world.deps.agent_retrieval_service.search(SearchRequest(text="VPN de tienda"))
    finally:
        world.close()


def test_kb_cycle_write_requires_a_human_reviewed_draft(
    server: EvalDatabaseServer, eval_settings: Settings, tmp_path: Path
) -> None:
    # Copia sin revisar (estado previo a T047): el registro se bloquea y no escribe nada.
    copy = tmp_path / "synthetic-v1"
    shutil.copytree(DATASET_DIR, copy)
    scenarios = json.loads((copy / "scenarios.json").read_text(encoding="utf-8"))
    scenarios["scenarios"]["kb_cycle"]["writes"][0]["draft_review"]["status"] = "pending"
    (copy / "scenarios.json").write_text(json.dumps(scenarios), encoding="utf-8")
    unreviewed = load_dataset(copy)
    world = prepare(server, eval_settings, "kb_cycle", unreviewed)
    try:
        with pytest.raises(DraftNotReviewed):
            apply_writes(world, unreviewed)
        assert scalar(world, "SELECT count(*) FROM ticket_resolutions") == 27
    finally:
        world.close()

    # Dataset real, con el texto adoptado por el responsable en T047: `register_confirmed` (I4-A).
    reviewed = load_dataset(DATASET_DIR)
    world = prepare(server, eval_settings, "kb_cycle", reviewed)
    try:
        [write] = apply_writes(world, reviewed)
        with world.engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT provenance, confirmed_by_user_id FROM ticket_resolutions WHERE id = :i"
                ),
                {"i": write["resolution_id"]},
            ).one()
        assert write["ticket_external_id"] == "HIST-032"
        assert write["version_no"] == 1
        assert row.provenance == "technician_confirmed"
        assert row.confirmed_by_user_id == world.user.id
    finally:
        world.close()


def test_names_outside_ia_eval_are_never_created_or_dropped(
    server: EvalDatabaseServer,
) -> None:
    for name in ("incidents", "postgres", "ia_test_x", "ia_eval_x; DROP DATABASE incidents"):
        with pytest.raises(UnsafeDatabaseName):
            server.create(name)
        with pytest.raises(UnsafeDatabaseName):
            server.drop(name)
    assert database_name("ABCDEF0123456789", "kb_cycle") == "ia_eval_abcdef012345_kb_cycle"


def test_environment_with_tickets_is_detected_as_persistent(database_factory: Any) -> None:
    url = database_factory()
    command.upgrade(alembic_config(url), "head")
    engine = create_engine(url)
    try:
        assert check_environment(engine) == []
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO tickets (source_system, external_id, short_description, "
                    "description, source_status, status, source_fingerprint) VALUES "
                    "('x', 'x-1', 'corta', 'descripción', 'New', 'new', repeat('0', 64))"
                )
            )
        assert [p.code for p in check_environment(engine)] == ["persistent_environment_detected"]
    finally:
        engine.dispose()
