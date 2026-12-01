"""Snapshot de todas las tablas y secuencias de una BD, para igualdad exacta (SC-003)."""

from dataclasses import dataclass

from sqlalchemy import Connection, Engine, text


@dataclass(frozen=True)
class DbSnapshot:
    tables: dict[str, tuple[str, ...]]
    sequences: dict[str, int | None]

    def diff(self, other: DbSnapshot) -> list[str]:
        """Nombres de tablas/secuencias que difieren; vacío si los snapshots son idénticos."""
        changed = [
            f"table:{name}"
            for name in sorted(self.tables.keys() | other.tables.keys())
            if self.tables.get(name) != other.tables.get(name)
        ]
        changed += [
            f"sequence:{name}"
            for name in sorted(self.sequences.keys() | other.sequences.keys())
            if self.sequences.get(name) != other.sequences.get(name)
        ]
        return changed


def _public_tables(connection: Connection) -> list[str]:
    rows = connection.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
    )
    return [row[0] for row in rows]


def take_snapshot(engine: Engine) -> DbSnapshot:
    """Filas (JSON, ordenadas) de las tablas de `public` y `last_value` de cada secuencia."""
    with engine.connect() as connection:
        tables = {
            name: tuple(
                row[0]
                for row in connection.execute(
                    text(f'SELECT to_jsonb(t)::text FROM "{name}" t ORDER BY 1')
                )
            )
            for name in _public_tables(connection)
        }
        sequences = {
            row[0]: row[1]
            for row in connection.execute(
                text(
                    "SELECT sequencename, last_value FROM pg_sequences "
                    "WHERE schemaname = 'public' ORDER BY sequencename"
                )
            )
        }
    return DbSnapshot(tables=tables, sequences=sequences)
