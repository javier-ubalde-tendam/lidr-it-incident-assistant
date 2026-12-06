"""Siembra de análisis terminados, con fuentes y trazas, para las pruebas de la API (T028).

Se insertan con el ORM (sin orquestador ni proveedor): un análisis `partially_completed` con el
Triage completado y el Investigador fallido, o `completed` con ambos resultados; un antecedente y
dos resoluciones citadas (una sintética en su versión histórica y una confirmada por técnico).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import null, select, update
from sqlalchemy.orm import Session

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import AgentRun, Analysis, AnalysisSource, Ticket, ToolCall
from incident_assistant.db.models.resolutions import TicketResolutionVersion
from tests.support.builders import seed_confirmed_resolution, seed_imported_resolution, seed_ticket

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
FINGERPRINT = "a" * 64
SYNTHETIC = "synthetic_unreviewed"
HISTORIC_TEXT = "Texto histórico de la versión 1."
CURRENT_TEXT = "Texto vigente de la versión 2."


@dataclass(frozen=True)
class SeededApiAnalysis:
    ticket_id: int
    precedent_id: int
    analysis_id: int
    imported_resolution_id: int
    confirmed_resolution_id: int


def triage_result(precedent_id: int) -> dict[str, Any]:
    return {
        "summary": "La VPN no conecta desde la oficina.",
        "category": {"value": "Red", "justification": "Síntomas de red."},
        "priority": {"value": "2 - High", "justification": "Afecta a varios usuarios."},
        "team": {"value": "Network Support", "justification": "Antecedente similar."},
        "precedent_ticket_ids": [precedent_id],
        "uncertainties": ["No consta la versión del cliente VPN."],
        "missing_information": [],
    }


def investigation_result(precedent_id: int, imported_id: int, confirmed_id: int) -> dict[str, Any]:
    imported = {
        "kind": "resolution",
        "ticket_id": precedent_id,
        "resolution_id": imported_id,
        "version_no": 1,
        "provenance": "imported",
        "validation_status": "not_validated_by_technician",
        "source_validation_status": SYNTHETIC,
        "origin": SYNTHETIC,
    }
    confirmed = imported | {
        "resolution_id": confirmed_id,
        "provenance": "technician_confirmed",
        "validation_status": "technician_confirmed",
        "source_validation_status": None,
        "origin": "technician_confirmed",
    }
    return {
        "evidence_situation": "relevant_with_resolutions",
        "evidence_level": "sufficient",
        "precedents": [
            {"ticket_id": precedent_id, "relevance": "relevant", "relevance_reason": "Mismo fallo."}
        ],
        "possible_causes": [
            {
                "description": "Caché DNS obsoleta.",
                "citations": [{"kind": "ticket", "ticket_id": precedent_id}],
            }
        ],
        "steps": [
            {
                "description": "Vaciar la caché DNS.",
                "citations": [imported, confirmed],
                "quoted_reference": "ipconfig /flushdns",
            }
        ],
        "insufficient_evidence_explanation": None,
    }


def _agent_run(analysis_id: int, agent: str, status: str, reason: str | None) -> AgentRun:
    failed = status == "failed"
    returned = None if failed else "gpt-6-luna-2026-11"
    return AgentRun(
        analysis_id=analysis_id,
        agent=agent,
        status=status,
        reason=reason,
        started_at=NOW,
        finished_at=NOW + timedelta(seconds=9),
        duration_ms=9100,
        iterations=2,
        tool_calls_count=1 if agent == "triage" else 0,
        repair_attempts=0,
        model_requested="gpt-6-luna",
        model_returned=returned,
        reasoning_effort="low",
        prompt_version="0123456789ab",
        limits={"max_iterations": 4},
        context_composition=[{"section": "ticket", "chars": 1840, "items": 1, "truncated": False}],
        llm_calls=[
            {
                "seq": 1,
                "attempt": 1,
                "model_returned": returned,
                "status": "error" if failed else "ok",
                "latency_ms": 2100,
                "input_tokens": 2100,
                "cached_input_tokens": 0,
                "output_tokens": 120,
                "reasoning_tokens": 64,
                "error_code": "llm_unavailable" if failed else None,
            }
        ],
        validation_summary={"invalid_citations": 0, "out_of_catalog": 0},
        input_tokens=2100,
        output_tokens=120,
    )


def _source_fingerprint(session: Session, ticket_id: int) -> str:
    return str(
        session.execute(
            select(Ticket.source_fingerprint).where(Ticket.id == ticket_id)
        ).scalar_one()
    )


def seed_full_analysis(
    deps: AppDependencies,
    user_id: int,
    *,
    ticket_external_id: str = "INC0000001",
    status: str = "partially_completed",
    investigation_ok: bool = False,
    ticket_fingerprint: str | None = None,
    history_fingerprint: str | None = None,
    requested_at: datetime = NOW,
) -> SeededApiAnalysis:
    with deps.session_factory.begin() as session:
        ticket = seed_ticket(session, ticket_external_id)
        precedent = seed_ticket(session, f"{ticket_external_id}P")
        imported = seed_imported_resolution(session, precedent, external_id="RES-1")
        session.execute(
            update(TicketResolutionVersion)
            .where(TicketResolutionVersion.resolution_id == imported.id)
            .values(
                source_validation_status=SYNTHETIC,
                is_current=False,
                superseded_at=NOW,
                solution_text=HISTORIC_TEXT,
            )
        )
        session.add(
            TicketResolutionVersion(
                resolution_id=imported.id,
                version_no=2,
                solution_text=CURRENT_TEXT,
                content_hash="b" * 64,
                is_current=True,
            )
        )
        confirmed = seed_confirmed_resolution(session, precedent, confirmed_by_user_id=user_id)
        analysis = Analysis(
            ticket_id=ticket.id,
            requested_by_user_id=user_id,
            status=status,
            requested_at=requested_at,
            finished_at=requested_at + timedelta(seconds=41),
            duration_ms=41230,
            execution_token=uuid.uuid4(),
            ticket_fingerprint=ticket_fingerprint or _source_fingerprint(session, ticket.id),
            history_fingerprint=history_fingerprint or _empty_history(),
            triage_status="completed",
            triage_result=triage_result(precedent.id),
            has_valid_team_proposal=True,
            investigation_status="completed" if investigation_ok else "failed",
            investigation_reason=None if investigation_ok else "llm_unavailable",
            investigation_result=(
                investigation_result(precedent.id, imported.id, confirmed.id)
                if investigation_ok
                else null()
            ),
            evidence_situation="relevant_with_resolutions" if investigation_ok else None,
            config_snapshot={
                "triage": {
                    "model": "gpt-6-luna",
                    "reasoning_effort": "low",
                    "prompt_version": "0123456789ab",
                    "limits": {},
                },
                "investigator": {
                    "model": "gpt-6-luna",
                    "reasoning_effort": "low",
                    "prompt_version": "ba9876543210",
                    "limits": {},
                },
                "embedding_model": "openai:text-embedding-3-small@1536",
                "app_version": "0.2.0",
            },
            input_tokens=9120,
            output_tokens=1430,
        )
        session.add(analysis)
        session.flush()
        triage_run = _agent_run(analysis.id, "triage", "completed", None)
        session.add(triage_run)
        session.add(
            _agent_run(
                analysis.id,
                "investigator",
                "completed" if investigation_ok else "failed",
                None if investigation_ok else "llm_unavailable",
            )
        )
        session.flush()
        session.add(
            ToolCall(
                agent_run_id=triage_run.id,
                seq=1,
                tool_name="search_similar_tickets",
                outcome="executed",
                result_status="results",
                arguments={"query_source": "analyzed_ticket", "top_k": 5},
                result_count=5,
                cache_hit=False,
                embedding_requests=1,
                started_at=NOW,
                duration_ms=420,
            )
        )
        session.add(
            AnalysisSource(
                analysis_id=analysis.id,
                source_kind="precedent",
                ticket_id=precedent.id,
                delivered_to=["triage", "investigator"],
                delivered_truncated=False,
                similarity=0.8123,
                matched_unit_type="description",
                excerpt="La VPN no conecta tras el cambio de contraseña.",
                relevance="relevant",
                cited=True,
            )
        )
        session.flush()
        for resolution_id, provenance, validation in (
            (imported.id, "imported", "not_validated_by_technician"),
            (confirmed.id, "technician_confirmed", "technician_confirmed"),
        ):
            version_id = session.execute(
                select(TicketResolutionVersion.id).where(
                    TicketResolutionVersion.resolution_id == resolution_id,
                    TicketResolutionVersion.version_no == 1,
                )
            ).scalar_one()
            session.add(
                AnalysisSource(
                    analysis_id=analysis.id,
                    source_kind="resolution",
                    ticket_id=precedent.id,
                    resolution_id=resolution_id,
                    resolution_version_id=version_id,
                    version_no=1,
                    provenance=provenance,
                    validation_status=validation,
                    delivered_to=["investigator"],
                    delivered_truncated=False,
                    cited=True,
                )
            )
        return SeededApiAnalysis(ticket.id, precedent.id, analysis.id, imported.id, confirmed.id)


def _empty_history() -> str:
    from incident_assistant.domain.fingerprints import history_fingerprint

    return history_fingerprint([])
