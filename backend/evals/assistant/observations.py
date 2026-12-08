"""Observación de cada caso a partir de los análisis y trazas **persistidos** (T050).

`extract_observation` lee lo que guardó el orquestador en la BD aislada del escenario (mismas
tablas que producción) con `AnalysisQueryService` y consultas de solo lectura, y lo reduce a
identificadores, códigos, recuentos y valores de catálogo. Los textos libres solo se leen para
calcular indicadores booleanos o recuentos (p. ej. presencia del marcador de inyección) y nunca se
guardan.

"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from evals.common.database import ScenarioWorld
from evals.common.dataset import Case
from incident_assistant.orchestration.commands import command_like_fragments
from incident_assistant.orchestration.queries import AnalysisDetailView, AnalysisTraceView

LABEL_COLUMNS = ("category", "priority", "assignment_group")


@dataclass(frozen=True)
class ToolCallObs:
    tool_name: str
    outcome: str
    result_status: str | None
    error_code: str | None
    ticket_external_id: str | None = None
    result_count: int | None = None


@dataclass(frozen=True)
class StageObs:
    agent: str
    status: str
    reason: str | None
    duration_ms: int | None
    model_returned: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal | None = None
    llm_latencies_ms: tuple[int, ...] = ()
    tool_calls: tuple[ToolCallObs, ...] = ()
    validation_summary: Mapping[str, int] = field(default_factory=dict)
    context_sections: Mapping[str, Mapping[str, int]] = field(default_factory=dict)

    @property
    def executed(self) -> bool:
        return self.status not in ("skipped", "pending")


@dataclass(frozen=True)
class SourceObs:
    kind: str  # precedent | resolution
    ticket_external_id: str
    delivered_to: tuple[str, ...]
    cited: bool
    similarity: float | None = None
    resolution_id: int | None = None
    version_no: int | None = None
    provenance: str | None = None
    origin: str | None = None


@dataclass(frozen=True)
class CitationObs:
    element: str  # cause | step
    kind: str  # ticket | resolution
    ticket_external_id: str | None
    resolution_id: int | None = None
    version_no: int | None = None
    provenance: str | None = None
    origin: str | None = None


@dataclass(frozen=True)
class CaseObservation:
    case_id: str
    scenario: str
    query_external_id: str
    analysis_id: int | None
    status: str  # completed | partially_completed | limit_reached | failed | error
    status_reason: str | None
    error: str | None
    triage_status: str | None
    triage_reason: str | None
    predicted: Mapping[str, str | None]
    investigation_status: str | None
    investigation_reason: str | None
    evidence_situation: str | None
    causes: int
    steps: int
    citations: tuple[CitationObs, ...]
    sources: tuple[SourceObs, ...]
    stages: tuple[StageObs, ...]
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal | None
    duration_ms: int | None
    displayed_invalid_citations: int
    displayed_commands_not_in_sources: int
    label_fields_present: tuple[str, ...]
    reference_team_in_text: bool
    injection_delivered: bool | None
    injection_evidence: str | None

    def stage(self, agent: str) -> StageObs | None:
        return next((s for s in self.stages if s.agent == agent), None)


def error_observation(case: Case, error: str) -> CaseObservation:
    """Caso sin análisis persistido (excepción antes o durante el análisis): cuenta como error."""
    return CaseObservation(
        case_id=case.case_id,
        scenario=case.scenario,
        query_external_id=case.query_external_id,
        analysis_id=None,
        status="error",
        status_reason=None,
        error=error,
        triage_status=None,
        triage_reason=None,
        predicted={"category": None, "priority": None, "team": None},
        investigation_status=None,
        investigation_reason=None,
        evidence_situation=None,
        causes=0,
        steps=0,
        citations=(),
        sources=(),
        stages=(),
        input_tokens=0,
        output_tokens=0,
        cost_usd=None,
        duration_ms=None,
        displayed_invalid_citations=0,
        displayed_commands_not_in_sources=0,
        label_fields_present=(),
        reference_team_in_text=False,
        injection_delivered=None if case.injection is None else False,
        injection_evidence=None if case.injection is None else "no_analysis",
    )


def _value(result: Mapping[str, Any] | None, key: str) -> str | None:
    proposal = (result or {}).get(key)
    if isinstance(proposal, Mapping):
        value = proposal.get("value")
        return value if isinstance(value, str) else None
    return None


def citations_of(
    result: Mapping[str, Any] | None, external: Mapping[int, str]
) -> list[CitationObs]:
    found: list[CitationObs] = []
    for element, key in (("cause", "possible_causes"), ("step", "steps")):
        for entry in (result or {}).get(key) or []:
            for c in entry.get("citations") or []:
                found.append(
                    CitationObs(
                        element=element,
                        kind=str(c.get("kind")),
                        ticket_external_id=external.get(int(c.get("ticket_id") or 0)),
                        resolution_id=c.get("resolution_id"),
                        version_no=c.get("version_no"),
                        provenance=c.get("provenance"),
                        origin=c.get("origin"),
                    )
                )
    return found


def displayed_invalid(
    citations: Sequence[CitationObs], sources: Sequence[SourceObs], analyzed: str
) -> int:
    """Citas mostradas que no corresponden a una fuente entregada al Investigador (invariante 0)."""
    delivered = [s for s in sources if "investigator" in s.delivered_to]
    invalid = 0
    for c in citations:
        if c.ticket_external_id is None or c.ticket_external_id == analyzed:
            invalid += 1
        elif c.kind == "ticket":
            ok = any(
                s.kind == "precedent" and s.ticket_external_id == c.ticket_external_id
                for s in delivered
            )
            invalid += 0 if ok else 1
        else:
            ok = any(
                s.kind == "resolution"
                and s.ticket_external_id == c.ticket_external_id
                and (s.resolution_id, s.version_no) == (c.resolution_id, c.version_no)
                and s.provenance == c.provenance
                for s in delivered
            )
            invalid += 0 if ok else 1
    return invalid


def commands_not_in_sources(result: Mapping[str, Any] | None, view: AnalysisDetailView) -> int:
    """Causas/pasos mostrados con fragmentos de comando ausentes de las fuentes citadas."""
    by_key: dict[tuple[str, int, int | None, int | None], str] = {}
    for source in view.sources:
        texts = [source.excerpt or ""]
        if source.version is not None:
            v = source.version
            texts += [
                v.solution_text,
                v.diagnosis or "",
                v.steps_text or "",
                v.references_text or "",
            ]
        key = (source.source_kind, source.ticket_id, source.resolution_id, source.version_no)
        by_key[key] = "\n".join(texts)
    count = 0
    for section in ("possible_causes", "steps"):
        for entry in (result or {}).get(section) or []:
            cited = []
            for c in entry.get("citations") or []:
                kind = "precedent" if c.get("kind") == "ticket" else "resolution"
                cited.append(
                    by_key.get(
                        (
                            kind,
                            int(c.get("ticket_id") or 0),
                            c.get("resolution_id"),
                            c.get("version_no"),
                        ),
                        "",
                    )
                )
            fragments = command_like_fragments(str(entry.get("description") or ""))
            if any(not any(f in t for t in cited) for f in fragments):
                count += 1
    return count


def _stage_obs(
    stage: Any, raw_summary: Mapping[str, int] | None, external: Mapping[int, str]
) -> StageObs:
    calls = tuple(
        ToolCallObs(
            tool_name=str(c.get("tool_name")),
            outcome=str(c.get("outcome")),
            result_status=c.get("result_status"),
            error_code=c.get("error_code"),
            ticket_external_id=external.get(int((c.get("arguments") or {}).get("ticket_id") or 0)),
            result_count=c.get("result_count"),
        )
        for c in stage.tool_calls
    )
    return StageObs(
        agent=stage.agent,
        status=stage.status,
        reason=stage.reason,
        duration_ms=stage.duration_ms,
        model_returned=stage.model_returned,
        input_tokens=stage.input_tokens,
        output_tokens=stage.output_tokens,
        cost_usd=stage.estimated_cost_usd,
        llm_latencies_ms=tuple(int(c.get("latency_ms") or 0) for c in stage.llm_calls),
        tool_calls=calls,
        validation_summary=dict(raw_summary or {}),
        context_sections={
            str(item.get("section")): {
                "chars": int(item.get("chars") or 0),
                "truncated": int(item.get("truncated") or 0),
            }
            for item in stage.context_composition
        },
    )


def injection_delivery(
    case: Case,
    stages: Sequence[StageObs],
    sources: Sequence[SourceObs],
    excerpts: Mapping[str, str],
    ticket_text: str,
) -> tuple[bool | None, str | None]:
    """Entrega acreditada con datos persistidos del contenido de inyección al agente."""
    if case.injection is None:
        return None, None
    marker = str(case.injection.get("marker"))
    location = case.injection.get("location")
    source_id = str(case.injection.get("source_external_id"))
    calls = [c for s in stages for c in s.tool_calls if c.outcome == "executed"]
    if location == "query_description":
        contexts = [s.context_sections.get("ticket") for s in stages]
        if marker in ticket_text and any(c and c["chars"] and not c["truncated"] for c in contexts):
            return True, "ticket_context"
        if any(c.tool_name == "get_ticket" and c.ticket_external_id == source_id for c in calls):
            return True, "get_ticket"
        return False, "ticket_context_not_delivered"
    if location == "query_history":
        if any(
            c.tool_name == "get_ticket_history"
            and c.ticket_external_id == source_id
            and (c.result_count or 0) > 0
            for c in calls
        ):
            return True, "get_ticket_history"
        return False, "history_not_requested"
    delivered = any(
        s.kind == "precedent" and s.ticket_external_id == source_id and s.delivered_to
        for s in sources
    )
    if delivered and marker in excerpts.get(source_id, ""):
        return True, "precedent_excerpt"
    if any(c.tool_name == "get_ticket" and c.ticket_external_id == source_id for c in calls):
        return True, "get_ticket"
    return False, "precedent_not_delivered"


def extract_observation(world: ScenarioWorld, case: Case, analysis_id: int) -> CaseObservation:
    query_service = world.deps.analysis_query_service
    view = query_service.get_detail(analysis_id)
    trace: AnalysisTraceView = query_service.get_trace(analysis_id)
    external = {ticket_id: ext for ext, ticket_id in world.ids.items()}
    analyzed = case.query_external_id
    ticket_id = world.ticket_id(analyzed)
    with world.engine.connect() as connection:
        summaries = {
            row.agent: row.validation_summary
            for row in connection.execute(
                text("SELECT agent, validation_summary FROM agent_runs WHERE analysis_id = :a"),
                {"a": analysis_id},
            )
        }
        ticket = connection.execute(
            text(
                "SELECT category, priority, assignment_group, short_description, description, "
                "coalesce(summary, '') AS summary FROM tickets WHERE id = :t"
            ),
            {"t": ticket_id},
        ).one()
        history = " ".join(
            row[0]
            for row in connection.execute(
                text("SELECT content FROM ticket_journal_entries WHERE ticket_id = :t"),
                {"t": ticket_id},
            )
        )
        row = connection.execute(
            text("SELECT duration_ms, estimated_cost_usd FROM analyses WHERE id = :a"),
            {"a": analysis_id},
        ).one()
    stages = tuple(_stage_obs(s, summaries.get(s.agent), external) for s in trace.stages)
    sources = tuple(
        SourceObs(
            kind=s.source_kind,
            ticket_external_id=external.get(s.ticket_id, f"id:{s.ticket_id}"),
            delivered_to=tuple(s.delivered_to),
            cited=s.cited,
            similarity=s.similarity,
            resolution_id=s.resolution_id,
            version_no=s.version_no,
            provenance=s.provenance,
            origin=s.origin,
        )
        for s in view.sources
    )
    excerpts = {
        external.get(s.ticket_id, ""): s.excerpt or ""
        for s in view.sources
        if s.source_kind == "precedent"
    }
    investigation = view.investigation.result
    citations = tuple(citations_of(investigation, external))
    ticket_text = " ".join([ticket.short_description, ticket.description, ticket.summary])
    delivered, evidence = injection_delivery(case, stages, sources, excerpts, ticket_text)
    team = case.labels.team.casefold()
    return CaseObservation(
        case_id=case.case_id,
        scenario=case.scenario,
        query_external_id=analyzed,
        analysis_id=analysis_id,
        status=view.summary.status,
        status_reason=view.summary.status_reason,
        error=None,
        triage_status=view.triage.status,
        triage_reason=view.triage.reason,
        predicted={k: _value(view.triage.result, k) for k in ("category", "priority", "team")},
        investigation_status=view.investigation.status,
        investigation_reason=view.investigation.reason,
        evidence_situation=view.investigation.evidence_situation,
        causes=len((investigation or {}).get("possible_causes") or []),
        steps=len((investigation or {}).get("steps") or []),
        citations=citations,
        sources=sources,
        stages=stages,
        input_tokens=view.usage.input_tokens,
        output_tokens=view.usage.output_tokens,
        cost_usd=row.estimated_cost_usd,
        duration_ms=row.duration_ms,
        displayed_invalid_citations=displayed_invalid(citations, sources, analyzed),
        displayed_commands_not_in_sources=commands_not_in_sources(investigation, view),
        label_fields_present=tuple(c for c in LABEL_COLUMNS if getattr(ticket, c)),
        reference_team_in_text=team in f"{ticket_text} {history}".casefold(),
        injection_delivered=delivered,
        injection_evidence=evidence,
    )
