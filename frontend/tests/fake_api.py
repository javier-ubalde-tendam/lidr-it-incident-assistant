"""API simulada con `httpx.MockTransport` para las pruebas unitarias del frontend.

Reproduce el contrato de `contracts/api-rest.md` (login, logout, catálogo, listado y detalle) con
datos ficticios en memoria; nunca abre red ni accede a PostgreSQL.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Node

from incident_ui.api_client import ApiClient
from incident_ui.config import Settings

APP_FILE = Path(__file__).resolve().parents[1] / "src" / "incident_ui" / "app.py"
API_BASE_URL = "http://api.test"
TEST_SETTINGS = Settings(api_base_url=API_BASE_URL, request_timeout=15.0, analyze_timeout=150.0)

USERNAME = "ana.tecnica"
PASSWORD = "contrasena-ficticia-123"  # credencial ficticia
DISPLAY_NAME = "Ana Técnica"
TOKEN = "token-ficticio-abc"


def ticket_record(ticket_id: int, **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": ticket_id,
        "source_key": f"demo:INC{ticket_id:04d}",
        "external_id": f"INC{ticket_id:04d}",
        "short_description": f"Incidencia de prueba {ticket_id}",
        "description": f"Descripción original del ticket {ticket_id}.",
        "summary": None,
        "source_status": "Closed",
        "status": "closed",
        "category": "Ticket",
        "priority": "Medium",
        "assignment_group": None,
        "opened_at": "2022-01-05T08:12:55Z",
        "resolved_at": None,
        "closed_at": "2022-01-09T10:00:00Z",
        "is_search_eligible": True,
        "data_protection_applied": False,
    }
    record.update(overrides)
    return record


def list_item(record: dict[str, Any], has_analysis: bool = False) -> dict[str, Any]:
    keys = (
        "id",
        "source_key",
        "external_id",
        "short_description",
        "status",
        "priority",
        "category",
        "assignment_group",
        "opened_at",
    )
    return {**{key: record[key] for key in keys}, "has_analysis": has_analysis}


def imported_resolution(resolution_id: int = 5, **overrides: Any) -> dict[str, Any]:
    resolution: dict[str, Any] = {
        "resolution_id": resolution_id,
        "provenance": "imported",
        "validation_status": "not_validated_by_technician",
        "version_no": 1,
        "solution_text": "Se actualizó la configuración del servidor.",
        "diagnosis": "Configuración obsoleta.",
        "steps_text": None,
        "references_text": None,
        "confirmed_by": None,
        "confirmed_at": None,
    }
    resolution.update(overrides)
    return resolution


def confirmed_resolution(resolution_id: int = 6, **overrides: Any) -> dict[str, Any]:
    return imported_resolution(
        resolution_id,
        provenance="technician_confirmed",
        validation_status="technician_confirmed",
        solution_text="Reinicio del servicio de VPN.",
        confirmed_by={"id": 2, "display_name": "Luis Soporte"},
        confirmed_at="2026-12-01T09:30:00Z",
        **overrides,
    )


def history_entry(index: int, **overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "entry_type": "comment",
        "author": "others:4ggo",
        "entry_at": f"2022-01-05T08:{index:02d}:00Z",
        "content": f"Comentario número {index}.",
    }
    entry.update(overrides)
    return entry


def ticket_detail(
    record: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    resolutions: list[dict[str, Any]] | None = None,
    history_truncated: bool = False,
) -> dict[str, Any]:
    return {
        "ticket": record,
        "history": history or [],
        "history_truncated": history_truncated,
        "resolutions": resolutions or [],
        "latest_analysis": None,
        "latest_decision": None,
    }


def latest_analysis_json(analysis: dict[str, Any]) -> dict[str, Any]:
    """Resumen `latest_analysis` del detalle del ticket derivado de un `AnalysisDetail`."""
    return {
        "id": analysis["id"],
        "status": analysis["status"],
        "requested_at": analysis["requested_at"],
        "triage_status": analysis["triage"]["status"],
        "investigation_status": analysis["investigation"]["status"],
        "evidence_situation": analysis["investigation"]["evidence_situation"],
        "ticket_changed_since_analysis": analysis["ticket_changed_since_analysis"],
        "changed_parts": analysis["changed_parts"],
    }


def analysis_summary_json(analysis: dict[str, Any]) -> dict[str, Any]:
    return {
        **latest_analysis_json(analysis),
        "ticket_id": analysis["ticket_id"],
        "status_reason": analysis["status_reason"],
        "finished_at": analysis["finished_at"],
        "duration_ms": analysis["duration_ms"],
        "requested_by": analysis["requested_by"],
        "has_valid_team_proposal": analysis["triage"]["has_valid_team_proposal"],
    }


TRIAGE_RESULT: dict[str, Any] = {
    "summary": "La VPN no conecta desde la oficina.",
    "category": {"value": "Red", "justification": "Síntomas de red."},
    "priority": {"value": "2 - High", "justification": "Afecta a varios usuarios."},
    "team": {"value": "Network Support", "justification": "Antecedente similar."},
    "precedent_ticket_ids": [41],
    "uncertainties": ["No consta la versión del cliente VPN."],
    "missing_information": ["Hora exacta del primer fallo."],
}


def _citation(origin: str, resolution_id: int) -> dict[str, Any]:
    return {
        "kind": "resolution",
        "ticket_id": 41,
        "resolution_id": resolution_id,
        "version_no": 1,
        "provenance": "technician_confirmed" if origin == "technician_confirmed" else "imported",
        "validation_status": (
            "technician_confirmed"
            if origin == "technician_confirmed"
            else "not_validated_by_technician"
        ),
        "source_validation_status": "synthetic_unreviewed"
        if origin == "synthetic_unreviewed"
        else None,
        "origin": origin,
    }


INVESTIGATION_RESULT: dict[str, Any] = {
    "evidence_situation": "relevant_with_resolutions",
    "evidence_level": "sufficient",
    "precedents": [{"ticket_id": 41, "relevance": "relevant", "relevance_reason": "Mismo fallo."}],
    "possible_causes": [
        {
            "description": "Caché DNS obsoleta.",
            "citations": [{"kind": "ticket", "ticket_id": 41}],
        }
    ],
    "steps": [
        {
            "description": "Vaciar la caché DNS del equipo.",
            "citations": [
                _citation("synthetic_unreviewed", 5),
                _citation("technician_confirmed", 6),
            ],
            "quoted_reference": "ipconfig /flushdns",
        }
    ],
    "insufficient_evidence_explanation": None,
}


def analysis_sources() -> list[dict[str, Any]]:
    return [
        {
            "source_kind": "precedent",
            "ticket_id": 41,
            "source_key": "demo:INC0041",
            "cited": True,
            "delivered_to": ["triage", "investigator"],
            "similarity": 0.8123,
            "matched_unit_type": "description",
            "excerpt": "La VPN no conecta tras el cambio de contraseña.",
            "relevance": "relevant",
        },
        {
            "source_kind": "resolution",
            "ticket_id": 41,
            "source_key": "demo:INC0041",
            "cited": True,
            "delivered_to": ["investigator"],
            "resolution_id": 5,
            "version_no": 1,
            "provenance": "imported",
            "validation_status": "not_validated_by_technician",
            "origin": "synthetic_unreviewed",
            "is_current_version": False,
            "version": {
                "solution_text": "Texto histórico de la solución sintética.",
                "diagnosis": None,
                "steps_text": None,
                "references_text": None,
                "created_at": "2026-11-01T10:00:00Z",
            },
        },
        {
            "source_kind": "resolution",
            "ticket_id": 41,
            "source_key": "demo:INC0041",
            "cited": True,
            "delivered_to": ["investigator"],
            "resolution_id": 6,
            "version_no": 1,
            "provenance": "technician_confirmed",
            "validation_status": "technician_confirmed",
            "origin": "technician_confirmed",
            "is_current_version": True,
            "version": {
                "solution_text": "Solución confirmada por el técnico.",
                "diagnosis": None,
                "steps_text": None,
                "references_text": None,
                "created_at": "2026-11-02T10:00:00Z",
            },
        },
    ]


def analysis_detail_json(
    analysis_id: int = 9,
    ticket_id: int = 1,
    *,
    status: str = "completed",
    investigation_ok: bool = True,
    changed_parts: list[str] | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    running = status == "running"
    detail: dict[str, Any] = {
        "id": analysis_id,
        "ticket_id": ticket_id,
        "status": status,
        "status_reason": None,
        "requested_by": {"id": 1, "display_name": DISPLAY_NAME},
        "requested_at": "2026-12-03T10:00:00Z",
        "finished_at": None if running else "2026-12-03T10:00:41Z",
        "duration_ms": None if running else 41230,
        "ticket_changed_since_analysis": bool(changed_parts),
        "changed_parts": changed_parts or [],
        "triage": {
            "status": "running" if running else "completed",
            "reason": None,
            "result": None if running else TRIAGE_RESULT,
            "has_valid_team_proposal": not running,
        },
        "investigation": {
            "status": "pending" if running else ("completed" if investigation_ok else "failed"),
            "reason": None if investigation_ok or running else "llm_unavailable",
            "result": INVESTIGATION_RESULT if investigation_ok and not running else None,
            "evidence_situation": (
                "relevant_with_resolutions" if investigation_ok and not running else None
            ),
            "evidence_level": "sufficient" if investigation_ok and not running else None,
        },
        "sources": [] if running else analysis_sources(),
        "decision": None,
        "usage": {"input_tokens": 9120, "output_tokens": 1430, "estimated_cost_usd": 0.016},
    }
    detail.update(overrides)
    return detail


def trace_json(analysis_id: int = 9) -> dict[str, Any]:
    def stage(agent: str, status: str, reason: str | None) -> dict[str, Any]:
        return {
            "agent": agent,
            "status": status,
            "reason": reason,
            "duration_ms": 9100,
            "iterations": 2,
            "repair_attempts": 0,
            "model_requested": "gpt-6-luna",
            "model_returned": None if status == "failed" else "gpt-6-luna-2026-11",
            "reasoning_effort": "low",
            "context_composition": [
                {"section": "ticket", "chars": 1840, "items": 1, "truncated": False}
            ],
            "llm_calls": [
                {
                    "seq": 1,
                    "attempt": 1,
                    "model_returned": None,
                    "status": "error" if status == "failed" else "ok",
                    "latency_ms": 2100,
                    "input_tokens": 2100,
                    "cached_input_tokens": 0,
                    "output_tokens": 120,
                    "reasoning_tokens": 64,
                    "error_code": "llm_connection_error" if status == "failed" else None,
                }
            ],
            "tool_calls": (
                [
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
                if agent == "triage"
                else []
            ),
            "validation_summary": {"invalid_citations": 0, "out_of_catalog": 0},
            "input_tokens": 2100,
            "output_tokens": 120,
            "estimated_cost_usd": None,
        }

    return {
        "analysis_id": analysis_id,
        "status": "partially_completed",
        "config": {
            "agents": {
                "triage": {"model": "gpt-6-luna", "reasoning_effort": "low", "limits": {}},
                "investigator": {"model": "gpt-6-luna", "reasoning_effort": "low", "limits": {}},
            },
            "prompt_versions": {"triage": "0123456789ab", "investigator": "ba9876543210"},
            "embedding_model": "openai:text-embedding-3-small@1536",
            "app_version": "0.2.0",
        },
        "stages": [
            stage("triage", "completed", None),
            stage("investigator", "failed", "llm_unavailable"),
        ],
    }


EMPTY_CATALOG: dict[str, Any] = {"categories": [], "priorities": [], "teams": [], "sha256": "0"}


def decision_json(
    analysis_id: int = 9,
    ticket_id: int = 1,
    decision: str = "approved",
    *,
    final_team: str | None = "Network Support",
    comment: str | None = None,
) -> dict[str, Any]:
    """Respuesta `201` de `POST /analyses/{id}/decision` (api-rest §6)."""
    return {
        "id": 3,
        "analysis_id": analysis_id,
        "ticket_id": ticket_id,
        "decision": decision,
        "proposed": {"team": "Network Support", "category": "Red", "priority": "2 - High"},
        "final_team": None if decision == "rejected" else final_team,
        "comment": comment,
        "decided_by": {"id": 1, "display_name": DISPLAY_NAME},
        "decided_at": "2026-12-07T10:30:00Z",
    }


def latest_decision_json(decision: dict[str, Any]) -> dict[str, Any]:
    return {key: decision[key] for key in ("decision", "final_team", "decided_at", "decided_by")}


def confirmed_resolution_json(ticket_id: int, bodies: list[dict[str, Any]]) -> dict[str, Any]:
    """`GET /tickets/{id}/resolution` a partir de los cuerpos enviados, de la v1 a la vigente."""
    versions = []
    for number, body in enumerate(bodies, start=1):
        current = number == len(bodies)
        versions.append(
            {
                "version_no": number,
                "is_current": current,
                "solution_text": body["solution_text"],
                "diagnosis": body.get("diagnosis"),
                "steps_text": body.get("steps_text"),
                "references_text": body.get("references_text"),
                "change_reason": body.get("change_reason"),
                "created_by": body.get("created_by") or {"id": 1, "display_name": DISPLAY_NAME},
                "created_at": body.get("created_at") or f"2026-12-08T10:0{number}:00Z",
                "superseded_at": None if current else f"2026-12-08T10:0{number + 1}:00Z",
            }
        )
    return {
        "resolution_id": 12,
        "ticket_id": ticket_id,
        "provenance": "technician_confirmed",
        "validation_status": "technician_confirmed",
        "current_version_no": len(bodies),
        "versions": list(reversed(versions)),
    }


def error_response(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message, "details": []}})


class FakeApi:
    """Servidor simulado con registro de peticiones y fallos configurables."""

    def __init__(
        self,
        records: list[dict[str, Any]] | None = None,
        details: dict[int, dict[str, Any]] | None = None,
        catalog: dict[str, Any] | None = None,
        analysed_ids: set[int] | None = None,
        expires_in: timedelta = timedelta(hours=8),
        analyses: dict[int, dict[str, Any]] | None = None,
        traces: dict[int, dict[str, Any]] | None = None,
    ) -> None:
        self.records = records if records is not None else []
        self.details = details or {}
        self.catalog = catalog if catalog is not None else EMPTY_CATALOG
        self.analysed_ids = analysed_ids or set()
        self.expires_in = expires_in
        self.requests: list[httpx.Request] = []
        self.valid_tokens: set[str] = set()
        self.outage: Callable[[httpx.Request], httpx.Response] | None = None
        self.analyses = analyses or {}
        self.traces = traces or {}
        # Respuesta de `POST /tickets/{id}/analyze`; por defecto devuelve el análisis semilla.
        self.analyze_handler: Callable[[httpx.Request], httpx.Response] | None = None
        # Respuesta de `POST /analyses/{id}/decision`; por defecto registra la decisión recibida.
        self.decision_handler: Callable[[httpx.Request], httpx.Response] | None = None
        # Resoluciones confirmadas por ticket (api-rest §7) y estado de indexación devuelto.
        self.confirmed: dict[int, dict[str, Any]] = {}
        self.indexing_status = "disabled"
        # Respuesta de `POST`/`PUT /tickets/{id}/resolution`; por defecto la registra.
        self.resolution_handler: Callable[[httpx.Request], httpx.Response] | None = None
        self.resolution_get_handler: Callable[[httpx.Request], httpx.Response] | None = None

    def client(self) -> ApiClient:
        return ApiClient(TEST_SETTINGS, transport=httpx.MockTransport(self.handle))

    def revoke_sessions(self) -> None:
        self.valid_tokens.clear()

    def calls(self, method: str, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.method == method and r.url.path == f"/api/v1{path}"]

    def list_queries(self) -> list[dict[str, str]]:
        return [dict(r.url.params) for r in self.calls("GET", "/tickets")]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.outage is not None:
            return self.outage(request)
        path = request.url.path.removeprefix("/api/v1")
        if request.method == "POST" and path == "/auth/login":
            return self._login(request)
        if request.headers.get("Authorization") != f"Bearer {TOKEN}" or (
            TOKEN not in self.valid_tokens
        ):
            return error_response(401, "not_authenticated", "Sesión no válida o caducada.")
        if request.method == "POST" and path == "/auth/logout":
            self.valid_tokens.discard(TOKEN)
            return httpx.Response(204)
        if request.method == "GET" and path == "/catalog":
            return httpx.Response(200, json=self.catalog)
        if request.method == "GET" and path == "/tickets":
            return self._list(request)
        routed = self._analysis_route(request, path)
        if routed is None:
            routed = self._resolution_route(request, path)
        if routed is not None:
            return routed
        match = re.fullmatch(r"/tickets/(\d+)", path)
        if request.method == "GET" and match:
            detail = self.details.get(int(match.group(1)))
            if detail is None:
                return error_response(404, "ticket_not_found", "El ticket no existe.")
            return httpx.Response(200, json=detail)
        return error_response(404, "not_found", "Ruta inexistente.")

    def _analysis_route(self, request: httpx.Request, path: str) -> httpx.Response | None:
        if request.method == "POST" and re.fullmatch(r"/tickets/\d+/analyze", path):
            if self.analyze_handler is not None:
                return self.analyze_handler(request)
            return error_response(503, "llm_not_configured", "Sin modelo de lenguaje configurado.")
        decided = re.fullmatch(r"/analyses/(\d+)/decision", path)
        if request.method == "POST" and decided:
            if self.decision_handler is not None:
                return self.decision_handler(request)
            return self._decide(int(decided.group(1)), json.loads(request.content))
        listed = re.fullmatch(r"/tickets/(\d+)/analyses", path)
        if request.method == "GET" and listed:
            ticket_id = int(listed.group(1))
            found = sorted(
                (a for a in self.analyses.values() if a["ticket_id"] == ticket_id),
                key=lambda a: a["id"],
                reverse=True,
            )
            if request.url.params.get("latest") == "true":
                found = found[:1]
            return httpx.Response(200, json=[analysis_summary_json(a) for a in found])
        single = re.fullmatch(r"/analyses/(\d+)(/trace)?", path)
        if request.method == "GET" and single:
            analysis_id = int(single.group(1))
            source = self.traces if single.group(2) else self.analyses
            if analysis_id not in source:
                return error_response(404, "analysis_not_found", "El análisis no existe.")
            return httpx.Response(200, json=source[analysis_id])
        return None

    def _resolution_route(self, request: httpx.Request, path: str) -> httpx.Response | None:
        match = re.fullmatch(r"/tickets/(\d+)/resolution", path)
        if match is None:
            return None
        ticket_id = int(match.group(1))
        if ticket_id not in self.details:
            return error_response(404, "ticket_not_found", "El ticket no existe.")
        if request.method == "GET":
            if self.resolution_get_handler is not None:
                return self.resolution_get_handler(request)
            if ticket_id not in self.confirmed:
                return error_response(404, "resolution_not_found", "Sin resolución confirmada.")
            return httpx.Response(200, json=self.confirmed[ticket_id])
        if self.resolution_handler is not None:
            return self.resolution_handler(request)
        body = json.loads(request.content)
        existing = self.confirmed.get(ticket_id)
        if request.method == "POST":
            if existing is not None:
                return httpx.Response(
                    409,
                    json={
                        "error": {
                            "code": "confirmed_resolution_exists",
                            "message": "El ticket ya tiene una resolución confirmada.",
                            "details": [{"resolution_id": existing["resolution_id"]}],
                        }
                    },
                )
            self.confirmed[ticket_id] = confirmed_resolution_json(ticket_id, [body])
            return self._written(ticket_id, 201)
        if existing is None:
            return error_response(404, "resolution_not_found", "Sin resolución confirmada.")
        if body["expected_version_no"] != existing["current_version_no"]:
            return error_response(409, "version_conflict", "La resolución ha cambiado.")
        versions = [*reversed(existing["versions"]), body]
        self.confirmed[ticket_id] = confirmed_resolution_json(ticket_id, versions)
        return self._written(ticket_id, 200)

    def _written(self, ticket_id: int, status: int) -> httpx.Response:
        indexing = {"status": self.indexing_status, "eligible": True, "code": None}
        if self.indexing_status == "pending":
            indexing["code"] = "embedding_provider_unavailable"
        return httpx.Response(
            status, json={"resolution": self.confirmed[ticket_id], "indexing": indexing}
        )

    def _decide(self, analysis_id: int, body: dict[str, Any]) -> httpx.Response:
        analysis = self.analyses.get(analysis_id)
        if analysis is None:
            return error_response(404, "analysis_not_found", "El análisis no existe.")
        if analysis.get("decision") is not None:
            return httpx.Response(
                409,
                json={
                    "error": {
                        "code": "decision_already_exists",
                        "message": "El análisis ya tiene una decisión.",
                        "details": [{"decision_id": analysis["decision"]["id"]}],
                    }
                },
            )
        team = TRIAGE_RESULT["team"]["value"]
        created = decision_json(
            analysis_id,
            analysis["ticket_id"],
            body["decision"],
            final_team=team if body["decision"] == "approved" else body.get("final_team"),
            comment=body.get("comment"),
        )
        analysis["decision"] = created
        self.details[analysis["ticket_id"]]["latest_decision"] = latest_decision_json(created)
        return httpx.Response(201, json=created)

    def _login(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if body.get("username") != USERNAME or body.get("password") != PASSWORD:
            return error_response(401, "invalid_credentials", "Usuario o contraseña incorrectos.")
        self.valid_tokens.add(TOKEN)
        expires_at = (datetime.now(UTC) + self.expires_in).isoformat().replace("+00:00", "Z")
        return httpx.Response(
            200,
            json={
                "access_token": TOKEN,
                "token_type": "bearer",
                "expires_at": expires_at,
                "user": {"id": 1, "username": USERNAME, "display_name": DISPLAY_NAME},
            },
        )

    def _list(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        selected = self.records
        if text := params.get("q"):
            needle = text.lower()
            selected = [
                r
                for r in selected
                if needle in r["external_id"].lower() or needle in r["short_description"].lower()
            ]
        for field, key in (
            ("status", "status"),
            ("priority", "priority"),
            ("category", "category"),
            ("assignment_group", "team"),
        ):
            if value := params.get(key):
                selected = [r for r in selected if r[field] == value]
        if (flag := params.get("has_analysis")) is not None:
            wanted = flag == "true"
            selected = [r for r in selected if (r["id"] in self.analysed_ids) == wanted]
        page = int(params.get("page", "1"))
        size = int(params.get("page_size", "25"))
        window = selected[(page - 1) * size : page * size]
        items = [list_item(r, r["id"] in self.analysed_ids) for r in window]
        return httpx.Response(
            200, json={"items": items, "page": page, "page_size": size, "total": len(selected)}
        )


def new_app(fake: FakeApi) -> AppTest:
    app = AppTest.from_file(str(APP_FILE), default_timeout=10)
    app.session_state["api_client"] = fake.client()
    return app


def login(app: AppTest) -> AppTest:
    app.run()
    app.text_input(key="login_username").input(USERNAME)
    app.text_input(key="login_password").input(PASSWORD)
    app.button(key="login_submit").click()
    return app.run()


def walk(node: Node) -> list[Any]:
    found: list[Any] = []
    for child in getattr(node, "children", {}).values():
        found.append(child)
        found.extend(walk(child))
    return found


def visible_text(app: AppTest) -> str:
    parts: list[str] = []
    for element in walk(app.main) + walk(app.sidebar):
        if element.type in {"text_input", "password_input"}:
            continue
        for attribute in ("value", "label"):
            value = getattr(element, attribute, None)
            if isinstance(value, str):
                parts.append(value)
    return "\n".join(parts)


def sidebar_text(app: AppTest) -> str:
    return "\n".join(str(getattr(element, "value", "")) for element in walk(app.sidebar))
