import math

import psycopg.errors
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(database_url: str | URL) -> Engine:
    """Engine síncrono `postgresql+psycopg`; el pool valida la conexión antes de usarla."""
    return create_engine(database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def apply_statement_timeout(session: Session, seconds: float) -> None:
    """`SET LOCAL statement_timeout` en la transacción actual (R-05, FR-043).

    Las consultas de herramientas y contexto reciben `min(TOOL_DB_TIMEOUT_SECONDS, restante)`. Sin
    presupuesto no se inicia ninguna consulta: 0 significaría «sin límite» en PostgreSQL.
    """
    if seconds <= 0:
        raise ValueError("El plazo de la consulta debe ser un número positivo de segundos")
    milliseconds = max(1, math.ceil(seconds * 1000))
    session.execute(text(f"SET LOCAL statement_timeout = {milliseconds}"))


def is_statement_timeout(error: DBAPIError) -> bool:
    """¿La consulta fue cancelada por `statement_timeout`?"""
    return isinstance(error.orig, psycopg.errors.QueryCanceled)
