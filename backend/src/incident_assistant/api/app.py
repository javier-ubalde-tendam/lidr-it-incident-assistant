import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Literal

from alembic.runtime.migration import MigrationContext
from fastapi import FastAPI, Response, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.api.deps import DependencyProvider
from incident_assistant.api.errors import register_error_handlers
from incident_assistant.api.middleware import RequestLoggingMiddleware
from incident_assistant.api.routers import (
    analyses,
    auth,
    catalog,
    decisions,
    resolutions,
    tickets,
)
from incident_assistant.bootstrap import AppDependencies
from incident_assistant.config import Settings
from incident_assistant.db.migrations import head_revision
from incident_assistant.db.session import create_db_engine
from incident_assistant.logging_setup import unexpected_error_fields

APP_TITLE = "Incident Assistant"
logger = logging.getLogger(__name__)


class HealthStatus(BaseModel):
    """Estado técnico del servicio; nunca incluye datos de tickets (FR-038)."""

    status: Literal["ok", "error"]
    database: Literal["ok", "unavailable", "unconfigured"]
    migration: Literal["up_to_date", "outdated", "not_migrated", "unknown"]
    revision: str | None
    head: str


def health_status(engine: Engine) -> HealthStatus:
    head = head_revision()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            revision = MigrationContext.configure(connection).get_current_revision()
    except SQLAlchemyError:
        return HealthStatus(
            status="error", database="unavailable", migration="unknown", revision=None, head=head
        )

    if revision is None:
        migration: Literal["up_to_date", "outdated", "not_migrated"] = "not_migrated"
    elif revision == head:
        migration = "up_to_date"
    else:
        migration = "outdated"
    return HealthStatus(
        status="ok" if migration == "up_to_date" else "error",
        database="ok",
        migration=migration,
        revision=revision,
        head=head,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return create_db_engine(Settings().database_url.get_secret_value())  # type: ignore[call-arg]


def health(response: Response) -> HealthStatus:
    try:
        report = health_status(get_engine())
    except ValidationError:
        report = HealthStatus(
            status="error",
            database="unconfigured",
            migration="unknown",
            revision=None,
            head=head_revision(),
        )
    if report.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report


def recover_interrupted_analyses(provider: DependencyProvider) -> None:
    """Cierra como `failed`/`interrupted` los análisis `running` caducados al arrancar (R-05).

    Es una operación de mantenimiento que nunca impide arrancar: sin configuración o sin base de
    datos (p. ej. al generar el esquema OpenAPI) solo se registra el motivo.
    """
    try:
        recovered = provider.get().analysis_repository.recover_interrupted()
    except Exception as error:  # noqa: BLE001 - el arranque no depende de la recuperación
        logger.warning("analysis_recovery_skipped", extra=unexpected_error_fields(error))
        return
    if recovered:
        logger.info("analyses_recovered", extra={"count": recovered})


def create_app(dependencies: AppDependencies | None = None) -> FastAPI:
    """Aplicación FastAPI; los tests inyectan `dependencies`, la ejecución normal las compone
    al primer uso a partir de las variables de entorno."""
    provider = DependencyProvider(dependencies)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        recover_interrupted_analyses(provider)
        yield
        provider.close()

    application = FastAPI(title=APP_TITLE, lifespan=lifespan)
    application.state.dependency_provider = provider
    register_error_handlers(application)
    application.add_middleware(RequestLoggingMiddleware)
    application.add_api_route("/health", health, methods=["GET"])
    for router in (
        auth.router,
        catalog.router,
        tickets.router,
        analyses.router,
        decisions.router,
        resolutions.router,
    ):
        application.include_router(router)
    return application


app = create_app()
