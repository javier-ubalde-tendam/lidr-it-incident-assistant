"""Siembra de un análisis `running` con sus etapas para las pruebas de trazas (T019).

La creación real de análisis y etapas es del orquestador (T026): aquí se insertan con el ORM un
usuario, el ticket analizado, un ticket antecedente, el análisis y las etapas de ambos agentes.
"""

import uuid
from datetime import UTC, datetime

from incident_assistant.bootstrap import AppDependencies
from incident_assistant.db.models import AgentRun, Analysis
from tests.support.builders import seed_ticket, seed_user

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
FINGERPRINT = "a" * 64


class SeededAnalysis:
    def __init__(self, deps: AppDependencies, **ticket_fields: object) -> None:
        self.token = uuid.uuid4()
        with deps.session_factory.begin() as session:
            user = seed_user(session)
            self.ticket = seed_ticket(session, "INC0000001", **ticket_fields).id
            self.precedent = seed_ticket(session, "INC0000002").id
            analysis = Analysis(
                ticket_id=self.ticket,
                requested_by_user_id=user.id,
                status="running",
                requested_at=NOW,
                execution_token=self.token,
                ticket_fingerprint=FINGERPRINT,
                history_fingerprint=FINGERPRINT,
                triage_status="running",
                investigation_status="pending",
                config_snapshot={},
            )
            session.add(analysis)
            session.flush()
            self.analysis = analysis.id
            for agent in ("triage", "investigator"):
                session.add(
                    AgentRun(
                        analysis_id=analysis.id,
                        agent=agent,
                        status="running",
                        started_at=NOW,
                        iterations=0,
                        tool_calls_count=0,
                        repair_attempts=0,
                        model_requested="gpt-6-luna",
                        reasoning_effort="low",
                        prompt_version="0123456789ab",
                        limits={},
                        context_composition=[],
                        llm_calls=[],
                        input_tokens=0,
                        output_tokens=0,
                    )
                )
