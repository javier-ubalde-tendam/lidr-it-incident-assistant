"""Captura de las sentencias SQL ejecutadas, para verificar qué tablas toca una operación."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, event


@contextmanager
def captured_sql(engine: Engine) -> Iterator[list[str]]:
    """Sentencias (en minúsculas) enviadas por `engine` mientras dura el bloque."""
    statements: list[str] = []

    def record(_connection: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)
