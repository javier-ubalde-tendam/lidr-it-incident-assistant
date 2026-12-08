"""T045: ciclo de retroalimentación de la KB con proveedores reales (`pytest -m provider`).

BD aislada con un lote **controlado** escrito por el propio test (no depende de `dev-synthetic`,
de Mendeley ni de las muestras compartidas). Escenario (US5-AS4 efectivo, US5-AS7, SC-008, CO6):

1. Registrar por API una resolución confirmada en el ticket abierto X ⇒ X pasa a elegible y se
   indexa con embeddings reales **solo** con su descripción y resumen (`indexing = indexed`).
2. Corregirla sin cambiar esos textos ⇒ `unchanged` y 0 eventos `embedding_call`.
3. Analizar Y (descripción similar) ⇒ X figura entre los antecedentes entregados y el Investigador
   cita su resolución con procedencia «confirmada por técnico» y la **versión exacta** vigente.
4. El índice contiene exclusivamente unidades `description`/`summary` y ningún texto de
   resoluciones, diagnósticos, pasos, referencias, motivos ni resultados de agentes.
5. Recuperación real de una indexación pendiente (CO6): resolución registrada con el proveedor de
   embeddings inalcanzable ⇒ `pending` ⇒ `sync_index --pending` la indexa (código 0).

Consumo previsto: 1 análisis (Triage + Investigador) y ~10–15 llamadas de embeddings de textos
cortos. Ejecución focalizada solo con autorización (CU1); la evidencia es la suite `-m provider`
completa de T059.
"""

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from incident_assistant.cli.sync_index import main as sync_index
from incident_assistant.ingestion.service import ImportRequest
from incident_assistant.logging_setup import EMBEDDING_CALL_EVENT
from tests.conftest import DatabaseFactory
from tests.provider import i2d2_harness as h
from tests.provider.conftest import Registry
from tests.support.auth import API, bearer, create_user, login, make_client
from tests.support.builders import build_ticket
from tests.support.importing import write_json_batch

pytestmark = [
    pytest.mark.provider,
    pytest.mark.req(
        "002:US5-AS4",
        "002:US5-AS7",
        "002:FR-026",
        "002:FR-036",
        "002:SC-008",
        "KB-04",
        "KB-05",
        "MVP-04",
        "MVP-13",
        "IMP-05",
    ),
]

X, Y, P = "KB-X", "KB-Y", "KB-P"
UNITS = {"description", "summary"}
RESOLUTION = {
    "solution_text": "Reinstalar el perfil VPN GlobalConnect con el certificado renovado.",
    "diagnosis": "Perfil VPN con la huella del certificado anterior.",
    "steps_text": "1. Eliminar el perfil.\n2. Importar el nuevo certificado.\n3. Reconectar.",
    "references_text": "KB-VPN-809",
}
CORRECTION_REASON = "Precisar que hay que reconectar tras importar el certificado."
PENDING_RESOLUTION = "Reiniciar la cola de impresión y reinstalar el controlador dúplex."


def controlled_batch() -> list[dict[str, Any]]:
    """X e Y abiertos y similares (no elegibles al importar), P abierto y tres cerrados."""
    return [
        build_ticket(
            X,
            status="New",
            short_description="VPN GlobalConnect: error 809 desde casa",
            description=(
                "El cliente VPN GlobalConnect muestra el error 809 al conectar desde casa desde "
                "que se renovó el certificado corporativo. En la oficina funciona."
            ),
            summary="Error 809 de la VPN GlobalConnect tras renovar el certificado.",
        ),
        build_ticket(
            Y,
            status="New",
            short_description="No conecta la VPN desde casa (error 809)",
            description=(
                "Desde casa la VPN GlobalConnect devuelve el error 809 al intentar conectar; "
                "empezó después de la renovación del certificado corporativo."
            ),
        ),
        build_ticket(
            P,
            status="New",
            short_description="Impresora de planta 3 sin dúplex",
            description="La impresora de la planta 3 no imprime a doble cara desde ayer.",
        ),
        build_ticket(
            "KB-C1",
            status="Closed",
            description="Outlook no sincroniza el calendario compartido del equipo de ventas.",
        ),
        build_ticket(
            "KB-C2",
            status="Closed",
            description="El usuario no puede restablecer su contraseña desde el portal web.",
        ),
        build_ticket(
            "KB-C3",
            status="Closed",
            description="El monitor externo parpadea al conectar el portátil a la base.",
        ),
    ]


class KbWorld:
    def __init__(self, world: h.World, registry: Registry) -> None:
        self.world = world
        self.registry = registry
        create_user(world.deps, "tecnico.kb", display_name="Técnico KB")
        self.client: TestClient = make_client(world.deps)
        self.headers = bearer(login(self.client, "tecnico.kb"))

    def rows(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        with self.world.engine.connect() as connection:
            return [dict(r._mapping) for r in connection.execute(text(sql), params)]

    def embedding_calls(self, start: int) -> int:
        return self.world.logs.rendered(start).count(EMBEDDING_CALL_EVENT)

    def phase(self, name: str, before: tuple[int, int]) -> None:
        after = self.registry.logs.embedding_tokens()
        self.registry.embedding_phase(name, after[0] - before[0], after[1] - before[1])


@pytest.fixture(scope="module")
def kb(
    i2d2_registry: Registry, database_factory: DatabaseFactory, tmp_path_factory: Any
) -> Iterator[KbWorld]:
    world = h.build_world(
        "kb-cycle", database_factory, api_key=h.api_key(), logs=i2d2_registry.logs
    )
    i2d2_registry.worlds.append(world)
    path = write_json_batch(Path(tmp_path_factory.mktemp("kb")), controlled_batch())
    before = i2d2_registry.logs.embedding_tokens()
    report = world.deps.ingestion_service.run(ImportRequest(tickets_file=path, index=True))
    assert report.exit_code == 0, report.fatal_error
    with world.engine.connect() as connection:
        found = connection.execute(text("SELECT external_id, id FROM tickets"))
        world.ids = {row[0]: row[1] for row in found}
    scene = KbWorld(world, i2d2_registry)
    scene.phase("kb:import", before)
    yield scene
    world.deps.close()
    world.engine.dispose()


@pytest.fixture(scope="module")
def registered(kb: KbWorld) -> dict[str, Any]:
    """Paso 1: alta por API en X con indexación real."""
    ticket_id = kb.world.ticket_id(X)
    assert kb.rows("SELECT is_search_eligible FROM tickets WHERE id = :i", i=ticket_id) == [
        {"is_search_eligible": False}
    ]
    before = kb.registry.logs.embedding_tokens()
    response = kb.client.post(
        f"{API}/tickets/{ticket_id}/resolution", json=RESOLUTION, headers=kb.headers
    )
    kb.phase("kb:register-X", before)
    assert response.status_code == 201, response.text
    return dict(response.json())


@pytest.fixture(scope="module")
def corrected(kb: KbWorld, registered: dict[str, Any]) -> dict[str, Any]:
    """Paso 2: corrección sin cambios en descripción ni resumen."""
    ticket_id = kb.world.ticket_id(X)
    start = len(kb.world.logs.records)
    response = kb.client.put(
        f"{API}/tickets/{ticket_id}/resolution",
        json=RESOLUTION
        | {
            "expected_version_no": 1,
            "change_reason": CORRECTION_REASON,
            "steps_text": RESOLUTION["steps_text"] + "\n4. Comprobar la conexión.",
        },
        headers=kb.headers,
    )
    assert response.status_code == 200, response.text
    body = dict(response.json())
    body["embedding_calls"] = kb.embedding_calls(start)
    return body


def test_us5_as4_registering_indexes_only_description_and_summary(
    kb: KbWorld, registered: dict[str, Any]
) -> None:
    ticket_id = kb.world.ticket_id(X)
    assert registered["indexing"] == {"status": "indexed", "eligible": True, "code": None}
    documents = kb.rows(
        "SELECT unit_type, status FROM index_documents WHERE ticket_id = :i ORDER BY unit_type",
        i=ticket_id,
    )
    assert documents == [
        {"unit_type": "description", "status": "indexed"},
        {"unit_type": "summary", "status": "indexed"},
    ]
    ticket = kb.rows("SELECT status, is_search_eligible FROM tickets WHERE id = :i", i=ticket_id)
    assert ticket == [{"status": "new", "is_search_eligible": True}]


def test_us5_as4_a_correction_without_text_changes_recalculates_nothing(
    corrected: dict[str, Any], i2d2_registry: Registry
) -> None:
    assert corrected["indexing"]["status"] == "unchanged"
    assert corrected["embedding_calls"] == 0
    assert corrected["resolution"]["current_version_no"] == 2
    i2d2_registry.checks["kb_correction_embedding_calls"] = corrected["embedding_calls"]


def test_us5_as7_a_similar_ticket_cites_the_confirmed_resolution_and_its_exact_version(
    kb: KbWorld, corrected: dict[str, Any], i2d2_registry: Registry
) -> None:
    x_id = kb.world.ticket_id(X)
    resolution_id = corrected["resolution"]["resolution_id"]
    run = kb.world.case(Y)

    assert x_id in run.delivered_precedents(), run.delivered_precedents()
    assert (x_id, resolution_id, 2) in run.delivered_resolutions()
    cited = [
        c
        for c in run.citations()
        if c.get("kind") == "resolution" and c.get("resolution_id") == resolution_id
    ]
    i2d2_registry.checks["kb_cycle_citations"] = cited
    assert cited, json.dumps(run.detail.investigation_result, ensure_ascii=False)
    assert all(c["version_no"] == 2 for c in cited)
    assert all(c["provenance"] == "technician_confirmed" for c in cited)
    assert all(c["origin"] == "technician_confirmed" for c in cited)


def test_fr026_the_index_holds_only_original_description_and_summary(
    kb: KbWorld, corrected: dict[str, Any]
) -> None:
    kb.world.case(Y)  # memoizado: el índice se inspecciona tras el análisis
    units = {row["unit_type"] for row in kb.rows("SELECT DISTINCT unit_type FROM index_chunks")}
    assert units <= UNITS
    chunks = " ".join(row["content"] for row in kb.rows("SELECT content FROM index_chunks"))
    forbidden = [*RESOLUTION.values(), CORRECTION_REASON, PENDING_RESOLUTION]
    forbidden += [
        row["solution_text"]
        for row in kb.rows("SELECT solution_text FROM ticket_resolution_versions")
    ]
    results = kb.rows("SELECT investigation_result::text AS r FROM analyses")
    for row in results:
        result = json.loads(row["r"] or "null") or {}
        forbidden += [s["description"] for s in result.get("steps") or []]
        forbidden += [c["description"] for c in result.get("possible_causes") or []]
    leaked = [text for text in forbidden if text and text in chunks]
    assert leaked == []


def test_co6_a_pending_indexing_is_recovered_by_sync_index(
    kb: KbWorld, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    unreachable = h.build_world(
        "kb-cycle-embeddings-unreachable",
        lambda: kb.world.url,
        api_key=h.api_key(),
        logs=kb.registry.logs,
        embedding_provider=h.closed_embedding_provider(),
        url=kb.world.url,
    )
    try:
        client = make_client(unreachable.deps)
        headers = bearer(login(client, "tecnico.kb"))
        p_id = kb.world.ticket_id(P)
        response = client.post(
            f"{API}/tickets/{p_id}/resolution",
            json={"solution_text": PENDING_RESOLUTION},
            headers=headers,
        )
        assert response.status_code == 201, response.text
        assert response.json()["indexing"]["status"] == "pending"
    finally:
        unreachable.deps.close()
        unreachable.engine.dispose()

    caplog.set_level(logging.INFO)
    before = kb.registry.logs.embedding_tokens()
    capsys.readouterr()
    code = sync_index(["--pending"], kb.world.deps)
    summary = json.loads(capsys.readouterr().out)
    kb.phase("kb:sync-index", before)

    assert code == 0, summary
    assert summary["tickets_indexed"] >= 1 and summary["pending_remaining"] == 0
    statuses = kb.rows("SELECT status FROM index_documents WHERE ticket_id = :i", i=p_id)
    assert statuses and {row["status"] for row in statuses} == {"indexed"}
    kb.registry.checks["kb_sync_index"] = summary
