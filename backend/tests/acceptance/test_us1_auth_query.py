"""Aceptación de US1 (identificarse y consultar incidencias) sobre la API (spec.md US1-AS1…AS6).

Un test por escenario sobre PostgreSQL real, con tickets importados por la CLI de 001 con
`EMBEDDING_PROVIDER=none` (la importación no se mezcla con la captura de las consultas) y un
usuario de demostración ficticio. Ningún test llama a proveedores de IA.
"""

import hashlib
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.cli.import_tickets import main as import_main
from tests.support.auth import (
    API,
    DEFAULT_DISPLAY_NAME,
    DEFAULT_PASSWORD,
    DEFAULT_USERNAME,
    bearer,
    create_user,
    error_body,
    login,
    make_client,
    set_user_active,
)
from tests.support.builders import build_history_entry, build_resolution, build_ticket
from tests.support.db_snapshot import take_snapshot
from tests.support.importing import write_json_batch
from tests.support.indexing import confirm_resolution
from tests.support.sql_capture import captured_sql

pytestmark = pytest.mark.req("002:FR-001", "002:FR-005", "002:FR-006", "002:FR-007", "MVP-15")

EXISTING_TABLES = (
    "tickets",
    "ticket_journal_entries",
    "ticket_resolutions",
    "ticket_resolution_versions",
    "index_documents",
    "index_chunks",
)
LATER_TABLES = ("agent_runs", "tool_calls")
# Desde T029 el listado y la ficha leen `analyses` (`has_analysis`, `latest_analysis`): lectura.
READ_ONLY_TABLES = ("analyses",)
AI_EVENTS = {"llm_call", "embedding_call"}


def tickets_to_import() -> list[dict[str, Any]]:
    return [
        build_ticket(
            "INC0000001",
            status="In Progress",
            short_description="VPN no conecta desde casa",
            category="Red",
            priority="2 - High",
            assignment_group="Network Support",
            opened_at="2026-11-03 09:00:00",
            history=[
                build_history_entry("J-1", content="Se solicita captura del error."),
                build_history_entry(
                    "J-2", content="Se reinicia el cliente.", entry_at="2025-03-01T09:00:00Z"
                ),
            ],
            resolutions=[build_resolution("RES-1", solution="Reinstalar el cliente VPN.")],
        ),
        build_ticket(
            "INC0000002",
            status="Resolved",
            short_description="Outlook no arranca",
            category="Software",
            priority="3 - Moderate",
            assignment_group="Service Desk L2",
            opened_at="2026-11-02 09:00:00",
            resolutions=[build_resolution("RES-2", solution="Reparar el perfil de Outlook.")],
        ),
        build_ticket(
            "INC0000003",
            status="New",
            short_description="Impresora de planta 2 no imprime",
            category="Hardware",
            priority="4 - Low",
            assignment_group="Service Desk L2",
            opened_at="2026-11-01 09:00:00",
        ),
        build_ticket(
            "INC0000004",
            status="Closed",
            short_description="Cuenta bloqueada tras cambio de contraseña",
            category="Accesos",
            priority="2 - High",
            assignment_group="Network Support",
            opened_at="2026-10-31 09:00:00",
        ),
        build_ticket(
            "INC0000005",
            status="On Hold",
            short_description="VPN lenta en horas punta",
            category="Red",
            priority="3 - Moderate",
            assignment_group="Network Support",
            opened_at="2026-10-30 09:00:00",
        ),
    ]


@pytest.fixture
def system(deps: AppDependencies, tmp_path: Path) -> Iterator[TestClient]:
    """API sobre tickets importados con la CLI de 001 y un usuario de demostración."""
    create_user(deps)
    batch = write_json_batch(tmp_path, tickets_to_import())
    assert import_main(["--file", str(batch)], deps) == 0
    confirm_resolution(deps, "INC0000002")
    yield make_client(deps)


def existing_tables(engine: Engine) -> dict[str, tuple[str, ...]]:
    tables = take_snapshot(engine).tables
    return {name: tables[name] for name in EXISTING_TABLES}


def listing(client: TestClient, headers: dict[str, str], **params: str | int) -> dict[str, Any]:
    response = client.get(f"{API}/tickets", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def external_ids(page: dict[str, Any]) -> list[str]:
    return [item["external_id"] for item in page["items"]]


@pytest.mark.req("002:US1-AS1")
def test_us1_as1_valid_credentials_give_access_and_invalid_ones_a_generic_denial(
    system: TestClient,
) -> None:
    ok = system.post(
        f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": DEFAULT_PASSWORD}
    )
    wrong_password = system.post(
        f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": "clave-erronea-001"}
    )
    unknown_user = system.post(
        f"{API}/auth/login", json={"username": "nadie.registrado", "password": DEFAULT_PASSWORD}
    )

    assert ok.status_code == 200
    me = system.get(f"{API}/auth/me", headers=bearer(ok.json()["access_token"]))
    assert me.json()["display_name"] == DEFAULT_DISPLAY_NAME
    denied = error_body(wrong_password, 401, "invalid_credentials")
    assert error_body(unknown_user, 401, "invalid_credentials") == denied
    assert DEFAULT_USERNAME not in wrong_password.text


@pytest.mark.req("002:US1-AS2")
def test_us1_as2_unauthenticated_expired_or_revoked_sessions_are_rejected_everywhere(
    deps: AppDependencies, system: TestClient
) -> None:
    expired = login(system)
    revoked = login(system)
    system.post(f"{API}/auth/logout", headers=bearer(revoked))
    with deps.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE user_sessions SET created_at = now() - interval '9 hours', "
                "expires_at = now() - interval '1 hour' WHERE token_hash = :hash"
            ),
            {"hash": hashlib.sha256(expired.encode()).hexdigest()},
        )

    for headers in ({}, bearer(expired), bearer(revoked)):
        for path in ("/auth/me", "/catalog", "/tickets", "/tickets/1"):
            response = system.get(f"{API}{path}", headers=headers)
            error = error_body(response, 401, "not_authenticated")
            assert error["message"] == "Debes identificarte para continuar."


@pytest.mark.req("002:US1-AS3")
def test_us1_as3_the_list_is_filtered_and_paginated_with_the_stored_data(
    system: TestClient,
) -> None:
    headers = bearer(login(system))

    everything = listing(system, headers, page_size=100)
    assert everything["total"] == 5
    assert external_ids(everything) == [f"INC000000{n}" for n in (1, 2, 3, 4, 5)]
    first = everything["items"][0]
    assert (first["external_id"], first["short_description"], first["status"]) == (
        "INC0000001",
        "VPN no conecta desde casa",
        "in_progress",
    )
    assert (first["priority"], first["assignment_group"], first["has_analysis"]) == (
        "2 - High",
        "Network Support",
        False,
    )
    assert external_ids(listing(system, headers, q="vpn")) == ["INC0000001", "INC0000005"]
    assert external_ids(listing(system, headers, q="INC0000003")) == ["INC0000003"]
    assert external_ids(listing(system, headers, status="closed")) == ["INC0000004"]
    assert external_ids(listing(system, headers, priority="2 - High")) == [
        "INC0000001",
        "INC0000004",
    ]
    assert external_ids(listing(system, headers, category="Red")) == ["INC0000001", "INC0000005"]
    assert external_ids(listing(system, headers, team="Service Desk L2")) == [
        "INC0000002",
        "INC0000003",
    ]
    paged = [listing(system, headers, page_size=2, page=n) for n in (1, 2, 3)]
    assert [external_ids(page) for page in paged] == [
        ["INC0000001", "INC0000002"],
        ["INC0000003", "INC0000004"],
        ["INC0000005"],
    ]
    assert {page["total"] for page in paged} == {5}
    assert listing(system, headers, has_analysis="true")["total"] == 0


@pytest.mark.req("002:US1-AS4")
def test_us1_as4_the_detail_shows_original_data_history_and_resolutions_with_provenance(
    system: TestClient,
) -> None:
    headers = bearer(login(system))
    imported = system.get(f"{API}/tickets/1", headers=headers).json()
    confirmed = system.get(f"{API}/tickets/2", headers=headers).json()

    assert imported["ticket"]["short_description"] == "VPN no conecta desde casa"
    assert imported["ticket"]["description"] == "Descripción detallada de la incidencia INC0000001."
    assert imported["ticket"]["source_status"] == "In Progress"
    assert [entry["content"] for entry in imported["history"]] == [
        "Se reinicia el cliente.",
        "Se solicita captura del error.",
    ]
    (resolution,) = imported["resolutions"]
    assert (resolution["provenance"], resolution["validation_status"]) == (
        "imported",
        "not_validated_by_technician",
    )
    assert resolution["solution_text"] == "Reinstalar el cliente VPN."
    assert resolution["confirmed_by"] is None
    technician, from_import = confirmed["resolutions"]
    assert (technician["provenance"], technician["validation_status"]) == (
        "technician_confirmed",
        "technician_confirmed",
    )
    assert technician["confirmed_by"] == {"id": 1, "display_name": DEFAULT_DISPLAY_NAME}
    assert from_import["provenance"] == "imported"
    assert (imported["latest_analysis"], imported["latest_decision"]) == (None, None)


def test_us1_as5_queries_modify_nothing_and_never_invoke_ai_providers(
    deps: AppDependencies, system: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    assert deps.settings.embedding_provider == "none"
    before = existing_tables(deps.engine)
    caplog.clear()
    caplog.set_level(logging.DEBUG)

    with captured_sql(deps.engine) as statements:
        headers = bearer(login(system))
        listing(system, headers, q="vpn", category="Red", has_analysis="false")
        listing(system, headers, has_analysis="true")
        system.get(f"{API}/tickets/1", headers=headers)
        system.get(f"{API}/tickets/2", headers=headers)
        system.get(f"{API}/catalog", headers=headers)
        system.post(f"{API}/auth/logout", headers=headers)

    assert existing_tables(deps.engine) == before
    assert [r for r in caplog.records if r.getMessage() in AI_EVENTS] == []
    assert [r for r in caplog.records if r.getMessage() == "http_request"]
    assert statements
    for table in LATER_TABLES:
        assert [s for s in statements if table in s] == []
    for table in READ_ONLY_TABLES:
        assert all(s.lstrip().lower().startswith("select") for s in statements if table in s)


@pytest.mark.req("002:US1-AS6")
def test_us1_as6_an_unknown_ticket_is_reported_explicitly(system: TestClient) -> None:
    headers = bearer(login(system))

    response = system.get(f"{API}/tickets/987654", headers=headers)

    error = error_body(response, 404, "ticket_not_found")
    assert error["message"] == "El ticket no existe."


def test_edge_a_user_deactivated_with_an_open_session_is_rejected_on_the_next_operation(
    deps: AppDependencies, system: TestClient
) -> None:
    headers = bearer(login(system))
    assert system.get(f"{API}/tickets", headers=headers).status_code == 200

    set_user_active(deps, DEFAULT_USERNAME, active=False)

    error = error_body(system.get(f"{API}/tickets", headers=headers), 401, "not_authenticated")
    assert error["message"] == "Debes identificarte para continuar."
    denied = system.post(
        f"{API}/auth/login", json={"username": DEFAULT_USERNAME, "password": DEFAULT_PASSWORD}
    )
    error_body(denied, 401, "invalid_credentials")
    assert json.loads(denied.text)["error"]["message"] == "Credenciales no válidas."
