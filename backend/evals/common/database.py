"""BD aislada y temporal por escenario de evaluación (contracts/evaluation.md §2; research R-20).

Por escenario: crea una base `ia_eval_<run>_<escenario>` en el servidor de Compose, la migra a
`head`, importa el corpus (transformado si el escenario lo declara) y los tickets de consulta **con
la CLI de 001** (`import_tickets.main`), crea el usuario de evaluación y compone los proveedores
del escenario: en `search_down` el proveedor de embeddings de agentes es un cliente `OpenAI` real
con `base_url` a un puerto cerrado (T017), sin tocar `OPENAI_BASE_URL` del proceso y con el LLM
operativo.

Guardas: solo se crean, usan o eliminan bases con el prefijo `ia_eval_`; la BD de `DATABASE_URL`
nunca se escribe (solo se consulta para detectar un entorno persistente con datos). Las bases se
conservan al terminar para la revisión humana del juez (D-08) y se eliminan explícitamente con
`python -m evals.common.database --drop-run <run_id>`.

"""

import argparse
import contextlib
import io
import json
import re
import secrets
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from alembic import command
from openai import OpenAI
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from evals.common.dataset import Dataset, transform_corpus
from evals.common.preflight import Problem, check_scenario_database
from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.cli import import_tickets
from incident_assistant.config import Settings
from incident_assistant.db.migrations import alembic_config
from incident_assistant.embeddings.providers.base import EmbeddingProvider
from incident_assistant.embeddings.providers.factory import build_agent_embedding_provider
from incident_assistant.resolutions.service import ResolutionDraft
from incident_assistant.tickets.views import UserRef

EVAL_DB_PREFIX = "ia_eval_"
_EVAL_DB_NAME = re.compile(r"^ia_eval_[a-z0-9_]{1,54}$")
# Puerto local sin servicio (mismo criterio que T017/T031): fallo inmediato, local y sin coste.
CLOSED_BASE_URL = "http://127.0.0.1:9/v1"
EVAL_USER_DISPLAY_NAME = "Usuario de evaluación (synthetic-v1)"
IMPORT_OK = 0


class UnsafeDatabaseName(ValueError):
    """Nombre fuera del espacio `ia_eval_*`: nunca se crea, usa ni elimina."""


def require_eval_name(name: str) -> str:
    if not _EVAL_DB_NAME.match(name):
        raise UnsafeDatabaseName("solo se admiten bases de evaluación ia_eval_*")
    return name


def database_name(run_id: str, scenario: str) -> str:
    return require_eval_name(f"{EVAL_DB_PREFIX}{run_id[:12].lower()}_{scenario}")


class EvalDatabaseServer:
    """Crea y elimina bases `ia_eval_*` con la conexión administrativa de los tests."""

    def __init__(self, settings: Settings) -> None:
        self._base_url = make_url(settings.database_url.get_secret_value())
        self._admin = create_engine(
            settings.test_database_admin_url.get_secret_value(), isolation_level="AUTOCOMMIT"
        )
        self._app_url = settings.database_url.get_secret_value()

    def url(self, name: str) -> str:
        return self._base_url.set(database=require_eval_name(name)).render_as_string(
            hide_password=False
        )

    def create(self, name: str) -> str:
        require_eval_name(name)
        with self._admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        return self.url(name)

    def drop(self, name: str) -> None:
        require_eval_name(name)
        with self._admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))

    def list_eval_databases(self) -> list[str]:
        with self._admin.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT datname FROM pg_database WHERE datname LIKE 'ia\\_eval\\_%' ORDER BY 1"
                )
            )
            return [row[0] for row in rows]

    def app_engine(self) -> Engine:
        """Motor de solo consulta sobre `DATABASE_URL` (detección de entorno persistente)."""
        return create_engine(self._app_url)

    def close(self) -> None:
        self._admin.dispose()


@dataclass
class ScenarioWorld:
    scenario: str
    database: str
    url: str
    engine: Engine
    deps: AppDependencies
    user: UserRef
    ids: dict[str, int]
    import_exit_codes: dict[str, int]
    problems: list[Problem] = field(default_factory=list)
    writes: list[dict[str, Any]] = field(default_factory=list)

    def ticket_id(self, external_id: str) -> int:
        return self.ids[external_id]

    def external_id(self, ticket_id: int) -> str | None:
        return next((e for e, i in self.ids.items() if i == ticket_id), None)

    def close(self) -> None:
        self.deps.close()
        self.engine.dispose()


def scenario_settings(settings: Settings, url: str) -> Settings:
    return settings.model_copy(update={"database_url": SecretStr(url)})


def closed_agent_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Proveedor de embeddings de agentes inalcanzable (cliente real con `base_url` cerrado)."""
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else "sin-clave"
    client = OpenAI(api_key=key, base_url=CLOSED_BASE_URL, max_retries=0)
    provider = build_agent_embedding_provider(settings, client=client)
    if provider is None:
        raise RuntimeError("search_down exige EMBEDDING_PROVIDER=openai")
    return provider


def import_batch(deps: AppDependencies, batch: dict[str, Any], *, label: str, index: bool) -> int:
    """Importa un lote con la CLI de 001; su salida (recuentos e IDs) se descarta."""
    with tempfile.TemporaryDirectory(prefix="ia_eval_") as work:
        path = Path(work) / f"{label}.json"
        path.write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")
        argv = ["--file", str(path), "--output", "json"]
        if not index:
            argv.append("--no-index")
        with contextlib.redirect_stdout(io.StringIO()):
            return import_tickets.main(argv, deps=deps)


def create_eval_user(deps: AppDependencies, username: str) -> UserRef:
    """Usuario de evaluación con contraseña aleatoria que nunca se guarda ni se muestra."""
    user_id = deps.user_admin.create_user(
        username, EVAL_USER_DISPLAY_NAME, secrets.token_urlsafe(32)
    )
    return UserRef(id=user_id, display_name=EVAL_USER_DISPLAY_NAME)


def database_head(engine: Engine) -> str | None:
    """Revisión de Alembic aplicada en la BD aislada (`migration_head` del registro)."""
    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar()


def _ids(engine: Engine) -> dict[str, int]:
    with engine.connect() as connection:
        return {
            row[0]: int(row[1])
            for row in connection.execute(text("SELECT external_id, id FROM tickets"))
        }


def prepare_scenario(
    server: EvalDatabaseServer,
    dataset: Dataset,
    scenario: str,
    settings: Settings,
    *,
    run_id: str,
    username: str,
    allow_index: bool = True,
) -> ScenarioWorld:
    """BD nueva, migrada e importada para un escenario, con sus proveedores compuestos."""
    spec = dataset.scenario(scenario)
    name = database_name(run_id, scenario)
    url = server.create(name)
    command.upgrade(alembic_config(url), "head")
    configured = scenario_settings(settings, url)
    corpus = transform_corpus(dataset.corpus, spec.get("corpus_transform"))
    index = bool(spec.get("index")) and allow_index and configured.embedding_provider != "none"
    import_deps = build_dependencies(configured)
    try:
        codes = {
            "corpus": import_batch(import_deps, corpus, label="corpus", index=index),
            "queries": import_batch(import_deps, dataset.queries, label="queries", index=False),
        }
        user = create_eval_user(import_deps, username)
    finally:
        import_deps.close()
    if spec.get("agent_embeddings") == "unreachable":
        deps = build_dependencies(
            configured, embedding_provider=closed_agent_embedding_provider(configured)
        )
    else:
        deps = build_dependencies(configured)
    engine = create_engine(url)
    problems = [Problem("import_failed", f"{scenario}:{k}") for k, c in codes.items() if c]
    problems += check_scenario_database(engine, dataset, scenario)
    return ScenarioWorld(
        scenario=scenario,
        database=name,
        url=url,
        engine=engine,
        deps=deps,
        user=user,
        ids=_ids(engine),
        import_exit_codes=codes,
        problems=problems,
    )


class DraftNotReviewed(Exception):
    """El texto de la resolución confirmada no está adoptado por una persona (FR-037)."""


def apply_writes(world: ScenarioWorld, dataset: Dataset) -> list[dict[str, Any]]:
    """Escrituras declaradas del escenario (solo `kb_cycle`) con los servicios de I4-A."""
    results: list[dict[str, Any]] = []
    for write in dataset.scenario(world.scenario).get("writes") or []:
        if (write.get("draft_review") or {}).get("status") != "approved":
            raise DraftNotReviewed(world.scenario)
        draft = write["draft"]
        outcome = world.deps.resolution_service.register_confirmed(
            world.ticket_id(write["ticket_external_id"]),
            ResolutionDraft(
                solution_text=draft["solution_text"],
                diagnosis=draft.get("diagnosis"),
                steps_text=draft.get("steps_text"),
                references_text=draft.get("references_text"),
            ),
            author=world.user,
        )
        results.append(
            {
                "action": write["action"],
                "ticket_external_id": write["ticket_external_id"],
                "resolution_id": outcome.resolution.resolution_id,
                "version_no": outcome.resolution.current_version_no,
                "indexing": outcome.indexing.status,
            }
        )
    world.writes = results
    return results


# --- CLI de mantenimiento (consulta y limpieza explícita) --------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.common.database",
        description="Lista o elimina bases de evaluación ia_eval_* (nunca otras).",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="Lista las bases ia_eval_*.")
    group.add_argument("--drop-run", metavar="RUN_ID", help="Elimina las bases de una ejecución.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else 2
    server = EvalDatabaseServer(Settings())  # type: ignore[call-arg]
    try:
        names = server.list_eval_databases()
        if args.list:
            print(json.dumps({"databases": names}, indent=2))
            return 0
        prefix = f"{EVAL_DB_PREFIX}{str(args.drop_run)[:12].lower()}_"
        dropped = [name for name in names if name.startswith(prefix)]
        for name in dropped:
            server.drop(name)
        print(json.dumps({"dropped": dropped}, indent=2))
        return 0
    finally:
        server.close()


if __name__ == "__main__":
    sys.exit(main())
