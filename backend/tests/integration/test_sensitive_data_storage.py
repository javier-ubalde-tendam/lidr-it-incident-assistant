"""Ningún secreto se almacena y los datos personales se conservan localmente (FR-019, FR-019a).

Cita `data-model.md` `tickets.data_protection_applied` y `tickets.protection_categories`: solo
categorías (`secret:*`, `pii:*`), nunca valores. La anonimización de datos personales para
embeddings se verifica en E2 (T101).
"""

import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.ingestion.service import ImportRequest
from tests.support.builders import (
    FICTITIOUS_PII,
    FICTITIOUS_SECRET_VALUES,
    FICTITIOUS_SECRETS,
    build_history_entry,
    build_resolution,
    build_ticket,
    ticket_with_sensitive_data,
)
from tests.support.importing import counts_of, import_csv, import_json, rows, tables_containing

TEXT_TABLES = ("tickets", "ticket_journal_entries", "ticket_resolution_versions")
CATEGORY = re.compile(r"^(secret|pii):[a-z_]+$")
EXPECTED_SECRET_CATEGORIES = {
    "secret:password",
    "secret:api_key",
    "secret:bearer_token",
    "secret:jwt",
    "secret:private_key",
    "secret:connection_string",
}


def secret_in_every_text_field() -> dict[str, Any]:
    """Un secreto distinto en cada campo de texto libre de ticket, historial y resolución."""
    secrets = FICTITIOUS_SECRETS
    email = FICTITIOUS_PII["email"]
    return ticket_with_sensitive_data("INC-SENS") | {
        "short_description": f"Fallo de acceso {secrets['password']}",
        "summary": f"Resumen con {secrets['api_key']} y contacto {email}",
        "history": [
            build_history_entry("J-1", content=f"Se probó {secrets['bearer']} sin éxito. {email}")
        ],
        "resolutions": [
            build_resolution(
                "RES-1",
                solution=f"Rotar la clave {secrets['jwt']} y avisar a {email}",
                diagnosis=f"Credencial expuesta: {secrets['connection_string']}",
                notes=secrets["private_key"],
            )
        ],
    }


def text_values(engine: Engine, table: str) -> list[str]:
    return [
        value
        for row in rows(engine, f"SELECT * FROM {table}")
        for value in row.values()
        if isinstance(value, str)
    ]


@pytest.mark.req("FR-019", "FR-020", "SC-008", "IMP-04")
@pytest.mark.parametrize("importer", [import_json, import_csv], ids=["json", "csv"])
def test_no_secret_is_stored_in_any_text_column(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path, importer: Any
) -> None:
    report = importer(deps, tmp_path, [secret_in_every_text_field()])

    assert report.exit_code == 0
    for table in TEXT_TABLES:
        stored = "\n".join(text_values(db_engine, table))
        assert [s for s in FICTITIOUS_SECRET_VALUES if s in stored] == [], table
    assert tables_containing(db_engine, FICTITIOUS_SECRET_VALUES) == []


@pytest.mark.req("FR-019", "SC-008")
def test_secrets_are_replaced_by_category_markers_in_every_protected_field(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [secret_in_every_text_field()])

    [ticket] = rows(db_engine, "SELECT * FROM tickets")
    assert "[SECRET:password]" in ticket["short_description"]
    assert "[SECRET:api_key]" in ticket["summary"]
    assert "[SECRET:private_key]" in ticket["description"]
    [entry] = rows(db_engine, "SELECT content FROM ticket_journal_entries")
    assert "[SECRET:bearer_token]" in entry["content"]
    [version] = rows(db_engine, "SELECT * FROM ticket_resolution_versions")
    assert "[SECRET:jwt]" in version["solution_text"]
    assert "[SECRET:connection_string]" in version["diagnosis"]
    assert version["notes"] == "[SECRET:private_key]"


@pytest.mark.req("FR-019a", "SC-008")
def test_personal_data_is_kept_in_the_original_local_text(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [secret_in_every_text_field()])

    [ticket] = rows(db_engine, "SELECT description, summary FROM tickets")
    assert all(value in ticket["description"] for value in FICTITIOUS_PII.values())
    assert FICTITIOUS_PII["email"] in ticket["summary"]
    [entry] = rows(db_engine, "SELECT content FROM ticket_journal_entries")
    assert FICTITIOUS_PII["email"] in entry["content"]
    [version] = rows(db_engine, "SELECT solution_text FROM ticket_resolution_versions")
    assert FICTITIOUS_PII["email"] in version["solution_text"]


@pytest.mark.req("FR-019", "FR-019a", "FR-020", "SC-008")
def test_protection_marks_hold_only_categories_never_values(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [secret_in_every_text_field()])

    [ticket] = rows(db_engine, "SELECT * FROM tickets")
    categories = set(ticket["protection_categories"])
    assert ticket["data_protection_applied"] is True
    assert all(CATEGORY.match(category) for category in categories)
    assert categories >= EXPECTED_SECRET_CATEGORIES | {"pii:email", "pii:phone", "pii:iban"}
    marks = " ".join(categories) + str(ticket["data_protection_applied"])
    assert [v for v in (*FICTITIOUS_SECRET_VALUES, *FICTITIOUS_PII.values()) if v in marks] == []


@pytest.mark.req("FR-019", "FR-009", "IMP-03")
def test_reimporting_the_sensitive_ticket_is_idempotent_and_still_stores_no_secret(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    ticket = secret_in_every_text_field()
    import_json(deps, tmp_path, [ticket])
    stored = rows(db_engine, "SELECT * FROM tickets")

    repeated = import_json(deps, tmp_path, [ticket])

    assert counts_of(repeated) == {
        "tickets": (0, 0, 1, 0),
        "history": (0, 0, 1, 0),
        "resolutions": (0, 0, 1, 0),
    }
    assert rows(db_engine, "SELECT * FROM tickets") == stored
    assert tables_containing(db_engine, FICTITIOUS_SECRET_VALUES) == []


@pytest.mark.req("FR-019", "FR-002b", "SC-008")
def test_secrets_in_children_of_an_already_stored_ticket_are_masked_too(
    deps: AppDependencies, db_engine: Engine, tmp_path: Path
) -> None:
    import_json(deps, tmp_path, [build_ticket("INC-1")])
    history = tmp_path / "history.csv"
    resolutions = tmp_path / "resolutions.csv"
    history.write_text(
        "source_system,ticket_external_id,external_id,entry_at,author,entry_type,content\n"
        f"demo,INC-1,J-1,2025-03-01T08:20:00Z,Agente,comment,{FICTITIOUS_SECRETS['password']}\n",
        encoding="utf-8",
    )
    resolutions.write_text(
        "source_system,ticket_external_id,external_id,solution\n"
        f"demo,INC-1,RES-1,{FICTITIOUS_SECRETS['api_key']}\n",
        encoding="utf-8",
    )

    report = deps.ingestion_service.run(
        ImportRequest(history_file=history, resolutions_file=resolutions)
    )

    assert report.exit_code == 0
    assert tables_containing(db_engine, FICTITIOUS_SECRET_VALUES) == []
    [ticket] = rows(db_engine, "SELECT protection_categories FROM tickets")
    assert set(ticket["protection_categories"]) >= {"secret:password", "secret:api_key"}
