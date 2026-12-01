from functools import lru_cache
from typing import Literal

from alembic.runtime.migration import MigrationContext
from fastapi import FastAPI, Response, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.config import Settings
from incident_assistant.db.migrations import head_revision
from incident_assistant.db.session import create_db_engine

app = FastAPI(title="Incident Assistant")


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


@app.get("/health")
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
