"""Verifica la migración 0003 sobre una COPIA de la BD de desarrollo (I2-A, T015).

Ejecutar dentro del contenedor `test` (montaje `/specs`), con `DATABASE_URL` apuntando al servidor de
Compose; la base de datos de trabajo se indica en `COPY_DATABASE` (nunca la de desarrollo). Comprueba
que `upgrade`/`downgrade` no alteran los datos de Mendeley (recuentos y huella de contenido) y que
las tablas nuevas quedan vacías. No imprime credenciales ni datos de tickets.
"""

import hashlib
import json
import os
import sys

from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from incident_assistant.db.migrations import alembic_config

NEW_TABLES = {"analyses", "agent_runs", "tool_calls", "analysis_sources"}
TABLES = (
    "tickets",
    "ticket_journal_entries",
    "ticket_resolutions",
    "ticket_resolution_versions",
    "index_documents",
    "index_chunks",
    "users",
)
# Huella de contenido de las tablas de datos originales (sin los vectores de índice).
FINGERPRINTS = {
    "tickets": "SELECT id, source_system, external_id, short_description, description, status, "
    "source_fingerprint FROM tickets ORDER BY id",
    "ticket_journal_entries": "SELECT id, ticket_id, content_hash FROM ticket_journal_entries "
    "ORDER BY id",
    "ticket_resolutions": "SELECT id, ticket_id, provenance, validation_status "
    "FROM ticket_resolutions ORDER BY id",
    "ticket_resolution_versions": "SELECT id, resolution_id, version_no, content_hash, "
    "source_validation_status FROM ticket_resolution_versions ORDER BY id",
}


def snapshot(engine) -> dict[str, object]:  # type: ignore[no-untyped-def]
    with engine.connect() as connection:
        counts = {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in TABLES
        }
        digests = {
            name: hashlib.sha256(
                repr(connection.execute(text(query)).all()).encode("utf-8")
            ).hexdigest()[:16]
            for name, query in FINGERPRINTS.items()
        }
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        tables = set(inspect(connection).get_table_names())
    return {"counts": counts, "digests": digests, "revision": revision, "new_tables": sorted(NEW_TABLES & tables)}


def main() -> int:
    copy_name = os.environ["COPY_DATABASE"]
    url = make_url(os.environ["DATABASE_URL"])
    if copy_name == url.database:
        print("La base de datos de trabajo no puede ser la de desarrollo", file=sys.stderr)
        return 2
    copy_url = url.set(database=copy_name).render_as_string(hide_password=False)
    engine = create_engine(copy_url)
    config = alembic_config(copy_url)

    before = snapshot(engine)
    command.upgrade(config, "0003")
    upgraded = snapshot(engine)
    with engine.connect() as connection:
        new_rows = {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in sorted(NEW_TABLES)
        }
    command.downgrade(config, "0002")
    downgraded = snapshot(engine)
    command.upgrade(config, "0003")
    final = snapshot(engine)
    engine.dispose()

    unchanged = (
        before["counts"] == upgraded["counts"] == downgraded["counts"] == final["counts"]
        and before["digests"] == upgraded["digests"] == downgraded["digests"] == final["digests"]
    )
    result = {
        "before": before,
        "after_upgrade_0003": upgraded,
        "new_table_rows_after_upgrade": new_rows,
        "after_downgrade_0002": downgraded,
        "after_second_upgrade_0003": final,
        "original_data_unchanged": unchanged,
        "ok": unchanged
        and upgraded["revision"] == "0003"
        and downgraded["revision"] == "0002"
        and upgraded["new_tables"] == sorted(NEW_TABLES)
        and downgraded["new_tables"] == []
        and all(rows == 0 for rows in new_rows.values()),
    }
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
