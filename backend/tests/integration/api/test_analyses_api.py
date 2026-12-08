"""API de análisis y trazas con `TestClient` y PostgreSQL real (api-rest.md §4–§5; T028).

Los análisis se siembran en la base de datos (sin orquestador ni proveedor): aquí se comprueba la
lectura (detalle con fuentes y versión exacta, traza sin textos libres), los estados `409`/`503`,
la detección de cambios del ticket, el filtro `has_analysis`, la recuperación al arrancar y que
las rutas del incremento 1 no crean filas de análisis (002:US1-AS5, 002:FR-007).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from incident_assistant.api.app import create_app
from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import AgentRun, Analysis, ToolCall
from incident_assistant.db.models.tickets import Ticket, TicketJournalEntry
from tests.support.analysis_api_seed import (
    CURRENT_TEXT,
    HISTORIC_TEXT,
    SeededApiAnalysis,
    seed_full_analysis,
)
from tests.support.auth import API, bearer, create_user, error_body, login, make_client
from tests.support.builders import seed_ticket
from tests.support.route_whitelist import INCREMENT_4, ROUTE_WHITELIST

pytestmark = pytest.mark.req(
    "002:FR-008",
    "002:FR-010",
    "002:FR-012",
    "002:FR-029",
    "002:FR-041",
    "002:FR-042",
    "002:FR-043",
    "002:US1-AS5",
    "002:FR-007",
    "RA-02",
)


@pytest.fixture
def user_id(deps: AppDependencies) -> int:
    return create_user(deps)


@pytest.fixture
def client(deps: AppDependencies, user_id: int) -> TestClient:
    return make_client(deps)


@pytest.fixture
def headers(client: TestClient) -> dict[str, str]:
    return bearer(login(client))


@pytest.fixture
def seeded(deps: AppDependencies, user_id: int) -> SeededApiAnalysis:
    return seed_full_analysis(deps, user_id)


def test_incident_2_routes_are_whitelisted() -> None:
    assert ("POST", "/api/v1/tickets/{ticket_id}/analyze") in ROUTE_WHITELIST
    assert ("GET", "/api/v1/tickets/{ticket_id}/analyses") in ROUTE_WHITELIST
    assert ("GET", "/api/v1/analyses/{analysis_id}") in ROUTE_WHITELIST
    assert ("GET", "/api/v1/analyses/{analysis_id}/trace") in ROUTE_WHITELIST
    # Las rutas de resolución solo las añade el incremento 4 (api-rest.md §9).
    assert {pair for pair in ROUTE_WHITELIST if "resolution" in pair[1]} == INCREMENT_4


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/tickets/1/analyze"),
        ("GET", "/tickets/1/analyses"),
        ("GET", "/analyses/1"),
        ("GET", "/analyses/1/trace"),
    ],
)
def test_analysis_routes_require_a_valid_session(
    client: TestClient, method: str, path: str
) -> None:
    response = client.request(method, f"{API}{path}")

    assert error_body(response, 401, "not_authenticated")


def test_detail_has_sources_exact_versions_and_provenance(
    client: TestClient, headers: dict[str, str], seeded: SeededApiAnalysis, user_id: int
) -> None:
    body = client.get(f"{API}/analyses/{seeded.analysis_id}", headers=headers).json()

    assert body["id"] == seeded.analysis_id
    assert body["ticket_id"] == seeded.ticket_id
    assert body["status"] == "partially_completed"
    assert body["requested_by"] == {"id": user_id, "display_name": "Ana Técnica"}
    assert body["duration_ms"] == 41230
    assert body["ticket_changed_since_analysis"] is False
    assert body["triage"]["status"] == "completed"
    assert body["triage"]["has_valid_team_proposal"] is True
    assert body["triage"]["result"]["team"]["value"] == "Network Support"
    assert body["investigation"] == {
        "status": "failed",
        "reason": "llm_unavailable",
        "result": None,
        "evidence_situation": None,
        "evidence_level": None,
    }
    assert body["decision"] is None
    assert body["usage"] == {
        "input_tokens": 9120,
        "output_tokens": 1430,
        "estimated_cost_usd": None,
    }
    precedent = next(s for s in body["sources"] if s["source_kind"] == "precedent")
    assert precedent["ticket_id"] == seeded.precedent_id
    assert precedent["similarity"] == pytest.approx(0.8123)
    assert precedent["delivered_to"] == ["triage", "investigator"]
    assert precedent["cited"] is True
    resolutions = {
        s["resolution_id"]: s for s in body["sources"] if s["source_kind"] == "resolution"
    }
    imported = resolutions[seeded.imported_resolution_id]
    assert imported["version_no"] == 1
    assert imported["is_current_version"] is False
    assert imported["version"]["solution_text"] == HISTORIC_TEXT
    assert CURRENT_TEXT not in str(imported)
    assert imported["provenance"] == "imported"
    assert imported["validation_status"] == "not_validated_by_technician"
    assert imported["origin"] == "synthetic_unreviewed"
    confirmed = resolutions[seeded.confirmed_resolution_id]
    assert confirmed["provenance"] == "technician_confirmed"
    assert confirmed["origin"] == "technician_confirmed"
    assert confirmed["is_current_version"] is True


def test_completed_detail_includes_the_validated_investigation(
    deps: AppDependencies, client: TestClient, headers: dict[str, str], user_id: int
) -> None:
    done = seed_full_analysis(deps, user_id, status="completed", investigation_ok=True)

    body = client.get(f"{API}/analyses/{done.analysis_id}", headers=headers).json()

    investigation = body["investigation"]
    assert investigation["evidence_situation"] == "relevant_with_resolutions"
    assert investigation["evidence_level"] == "sufficient"
    step = investigation["result"]["steps"][0]
    assert step["quoted_reference"] == "ipconfig /flushdns"
    assert {c["origin"] for c in step["citations"]} == {
        "synthetic_unreviewed",
        "technician_confirmed",
    }


def test_unknown_analysis_and_ticket_are_404(
    client: TestClient, headers: dict[str, str], seeded: SeededApiAnalysis
) -> None:
    assert error_body(
        client.get(f"{API}/analyses/999999", headers=headers), 404, "analysis_not_found"
    )
    assert error_body(
        client.get(f"{API}/analyses/999999/trace", headers=headers), 404, "analysis_not_found"
    )
    assert error_body(
        client.get(f"{API}/tickets/999999/analyses", headers=headers), 404, "ticket_not_found"
    )
    assert error_body(
        client.post(f"{API}/tickets/999999/analyze", headers=headers), 404, "ticket_not_found"
    )


def test_trace_has_stages_calls_and_no_free_text(
    client: TestClient, headers: dict[str, str], seeded: SeededApiAnalysis
) -> None:
    response = client.get(f"{API}/analyses/{seeded.analysis_id}/trace", headers=headers)

    body = response.json()
    assert body["analysis_id"] == seeded.analysis_id
    assert body["config"]["agents"]["triage"]["model"] == "gpt-6-luna"
    assert body["config"]["prompt_versions"] == {
        "triage": "0123456789ab",
        "investigator": "ba9876543210",
    }
    assert body["config"]["embedding_model"] == "openai:text-embedding-3-small@1536"
    triage, investigator = body["stages"]
    assert (triage["agent"], investigator["agent"]) == ("triage", "investigator")
    assert triage["llm_calls"][0]["input_tokens"] == 2100
    assert triage["tool_calls"] == [
        {
            "seq": 1,
            "tool_name": "search_similar_tickets",
            "outcome": "executed",
            "result_status": "results",
            "arguments": {"query_source": "analyzed_ticket", "top_k": 5},
            "result_count": 5,
            "cache_hit": False,
            "embedding_requests": 1,
            "duration_ms": 420,
            "error_code": None,
        }
    ]
    assert investigator["status"] == "failed"
    assert investigator["reason"] == "llm_unavailable"
    assert investigator["llm_calls"][0]["error_code"] == "llm_unavailable"
    for forbidden in ("excerpt", "solution_text", "justification", "relevance_reason"):
        assert forbidden not in response.text


def test_list_returns_newest_first_and_latest_returns_one(
    deps: AppDependencies,
    client: TestClient,
    headers: dict[str, str],
    seeded: SeededApiAnalysis,
    user_id: int,
) -> None:
    with deps.session_factory.begin() as session:
        session.add(
            Analysis(
                ticket_id=seeded.ticket_id,
                requested_by_user_id=user_id,
                status="failed",
                status_reason="llm_unavailable",
                requested_at=datetime(2026, 12, 4, tzinfo=UTC),
                finished_at=datetime(2026, 12, 4, 0, 1, tzinfo=UTC),
                duration_ms=100,
                execution_token=uuid.uuid4(),
                ticket_fingerprint="a" * 64,
                history_fingerprint="a" * 64,
                triage_status="failed",
                investigation_status="skipped",
                config_snapshot={},
            )
        )

    everything = client.get(f"{API}/tickets/{seeded.ticket_id}/analyses", headers=headers).json()
    latest = client.get(
        f"{API}/tickets/{seeded.ticket_id}/analyses?latest=true", headers=headers
    ).json()

    assert [item["status"] for item in everything] == ["failed", "partially_completed"]
    assert len(latest) == 1 and latest[0]["status"] == "failed"
    assert {"id", "status", "requested_at", "triage_status", "investigation_status"} <= set(
        latest[0]
    )
    assert (
        client.get(
            f"{API}/tickets/{seeded.ticket_id}/analyses?latest=maybe", headers=headers
        ).status_code
        == 422
    )


def test_running_analysis_returns_409_with_its_id(
    deps: AppDependencies, client: TestClient, headers: dict[str, str], user_id: int
) -> None:
    with deps.session_factory.begin() as session:
        ticket = seed_ticket(session, "INC0000100")
        running = Analysis(
            ticket_id=ticket.id,
            requested_by_user_id=user_id,
            status="running",
            requested_at=datetime.now(UTC),
            execution_token=uuid.uuid4(),
            ticket_fingerprint="a" * 64,
            history_fingerprint="a" * 64,
            triage_status="running",
            investigation_status="pending",
            config_snapshot={},
        )
        session.add(running)
        session.flush()
        running_id, ticket_id = running.id, ticket.id

    response = client.post(f"{API}/tickets/{ticket_id}/analyze", headers=headers)

    error = error_body(response, 409, "analysis_in_progress")
    assert {"analysis_id": running_id} in error["details"]
    with deps.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Analysis)) == 1


def test_llm_not_configured_is_503_and_creates_nothing(
    make_deps: Callable[..., Any], user_id: int
) -> None:
    deps_none = make_deps(None, llm_provider="none", embedding_provider="none")
    with deps_none.session_factory.begin() as session:
        ticket_id = seed_ticket(session, "INC0000200").id
    client = make_client(deps_none)

    response = client.post(f"{API}/tickets/{ticket_id}/analyze", headers=bearer(login(client)))

    assert error_body(response, 503, "llm_not_configured")
    with deps_none.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Analysis)) == 0


def test_ticket_changed_after_reimport_is_reported(
    deps: AppDependencies, client: TestClient, headers: dict[str, str], seeded: SeededApiAnalysis
) -> None:
    detail_url = f"{API}/analyses/{seeded.analysis_id}"
    ticket_url = f"{API}/tickets/{seeded.ticket_id}"
    assert client.get(detail_url, headers=headers).json()["ticket_changed_since_analysis"] is False

    with deps.session_factory.begin() as session:
        session.execute(
            update(Ticket).where(Ticket.id == seeded.ticket_id).values(source_fingerprint="c" * 64)
        )
    after_ticket = client.get(detail_url, headers=headers).json()
    assert after_ticket["ticket_changed_since_analysis"] is True
    assert after_ticket["changed_parts"] == ["ticket"]
    latest = client.get(ticket_url, headers=headers).json()["latest_analysis"]
    assert latest["ticket_changed_since_analysis"] is True
    assert latest["changed_parts"] == ["ticket"]

    with deps.session_factory.begin() as session:
        session.add(
            TicketJournalEntry(
                ticket_id=seeded.ticket_id,
                entry_type="work_note",
                entry_at=datetime(2026, 12, 5, tzinfo=UTC),
                content="Nota nueva",
                content_hash="d" * 64,
            )
        )
    both = client.get(detail_url, headers=headers).json()
    assert both["changed_parts"] == ["ticket", "history"]


def test_ticket_detail_exposes_the_latest_analysis(
    client: TestClient, headers: dict[str, str], seeded: SeededApiAnalysis
) -> None:
    body = client.get(f"{API}/tickets/{seeded.ticket_id}", headers=headers).json()

    assert body["latest_analysis"] == {
        "id": seeded.analysis_id,
        "status": "partially_completed",
        "requested_at": "2026-12-03T10:00:00Z",
        "triage_status": "completed",
        "investigation_status": "failed",
        "evidence_situation": None,
        "ticket_changed_since_analysis": False,
        "changed_parts": [],
    }
    assert (
        client.get(f"{API}/tickets/{seeded.precedent_id}", headers=headers).json()[
            "latest_analysis"
        ]
        is None
    )


def test_has_analysis_filter_and_flag_use_real_analyses(
    client: TestClient, headers: dict[str, str], seeded: SeededApiAnalysis
) -> None:
    with_analysis = client.get(f"{API}/tickets?has_analysis=true", headers=headers).json()
    without = client.get(f"{API}/tickets?has_analysis=false", headers=headers).json()

    assert [item["id"] for item in with_analysis["items"]] == [seeded.ticket_id]
    assert with_analysis["total"] == 1
    assert with_analysis["items"][0]["has_analysis"] is True
    assert [item["id"] for item in without["items"]] == [seeded.precedent_id]
    assert without["items"][0]["has_analysis"] is False


def test_interrupted_analysis_is_recovered_on_startup(deps: AppDependencies, user_id: int) -> None:
    long_ago = datetime.now(UTC) - timedelta(days=1)
    with deps.session_factory.begin() as session:
        ticket = seed_ticket(session, "INC0000300")
        stale = Analysis(
            ticket_id=ticket.id,
            requested_by_user_id=user_id,
            status="running",
            requested_at=long_ago,
            execution_token=uuid.uuid4(),
            ticket_fingerprint="a" * 64,
            history_fingerprint="a" * 64,
            triage_status="running",
            investigation_status="pending",
            config_snapshot={},
        )
        session.add(stale)
        session.flush()
        stale_id = stale.id

    with TestClient(create_app(deps)):
        pass

    with deps.session_factory() as session:
        analysis = session.get_one(Analysis, stale_id)
        assert (analysis.status, analysis.status_reason) == ("failed", "interrupted")
        assert analysis.triage_status == "failed"


def test_startup_recovery_never_closes_an_active_analysis(
    deps: AppDependencies, user_id: int
) -> None:
    with deps.session_factory.begin() as session:
        ticket = seed_ticket(session, "INC0000310")
        active = Analysis(
            ticket_id=ticket.id,
            requested_by_user_id=user_id,
            status="running",
            requested_at=datetime.now(UTC) - timedelta(seconds=5),
            execution_token=uuid.uuid4(),
            ticket_fingerprint="a" * 64,
            history_fingerprint="a" * 64,
            triage_status="running",
            investigation_status="pending",
            config_snapshot={},
        )
        session.add(active)
        session.flush()
        active_id = active.id

    with TestClient(create_app(deps)):
        pass

    with deps.session_factory() as session:
        analysis = session.get_one(Analysis, active_id)
        assert (analysis.status, analysis.status_reason) == ("running", None)
        assert analysis.triage_status == "running"


def test_trace_protects_sensitive_values_not_only_keys(
    deps: AppDependencies,
    client: TestClient,
    headers: dict[str, str],
    seeded: SeededApiAnalysis,
) -> None:
    secret = "sk-proj-AbCdEf123456SECRETO"
    person = "juan.perez@empresa.example 12345678Z"
    with deps.session_factory.begin() as session:
        call = session.execute(select(ToolCall)).scalar_one()
        call.arguments = {"query_source": person, "top_k": 5, "query": secret}
        call.error_code = secret + " " + person
        run = session.execute(select(AgentRun).where(AgentRun.agent == "triage")).scalar_one()
        run.model_returned = person
        run.llm_calls = [{"seq": 1, "error_code": person, "model_returned": secret + " x"}]
        run.context_composition = [{"section": person, "chars": 10, "items": 1}]

    response = client.get(f"{API}/analyses/{seeded.analysis_id}/trace", headers=headers)

    assert response.status_code == 200
    for sensitive in ("juan.perez", "12345678Z", "SECRETO", "sk-proj"):
        assert sensitive not in response.text
    triage = response.json()["stages"][0]
    assert triage["tool_calls"][0]["arguments"] == {"query_source": None, "top_k": 5}
    assert triage["tool_calls"][0]["error_code"] is None
    assert triage["model_returned"] is None


def test_incident_1_routes_do_not_create_analysis_rows(
    deps: AppDependencies, client: TestClient, user_id: int
) -> None:
    with deps.session_factory.begin() as session:
        ticket_id = seed_ticket(session, "INC0000400").id

    def counts() -> tuple[int, int, int]:
        with deps.session_factory() as session:
            return tuple(  # type: ignore[return-value]
                int(session.scalar(select(func.count()).select_from(model)) or 0)
                for model in (Analysis, AgentRun, ToolCall)
            )

    before = counts()
    headers = bearer(login(client))
    for path in ("/auth/me", "/catalog", "/tickets", f"/tickets/{ticket_id}"):
        assert client.get(f"{API}{path}", headers=headers).status_code == 200
    client.post(f"{API}/auth/logout", headers=headers)

    assert counts() == before == (0, 0, 0)
