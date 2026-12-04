"""Reglas deterministas sobre la salida del Investigador (T025; agents-and-tools.md §5, R-08, R-09).

Entrada: la salida del modelo (esquema ya validado) y la **evidencia del Investigador**: lo que le
entregaron las herramientas (antecedentes y resoluciones, tras protección y truncado) y qué
invocaciones **ejecutó** con qué estado funcional. Nada de lo recuperado por otro agente ni de lo
recuperado y no entregado cuenta como evidencia citable.

1. **Precondiciones P1–P4** (R-08): P1 búsqueda ejecutada; P2 veredicto de relevancia coherente para
   cada antecedente entregado; P3 para clasificar la ausencia de resoluciones, una consulta
   **ejecutada** con `no_resolutions` de cada relevante (no consultada o fallida ≠ inexistente); P4
   solo los relevantes cuyas resoluciones se consultaron y entregaron sustentan pasos. P1–P3
   incumplidas ⇒ `ValidationReport` no válido con `failure_reason = incomplete_evidence` (una
   reparación y, si persiste, etapa `failed`), sin situación inventada. P4 descarta el elemento
   (`resolution_lookup_missing`).
2. **Situación de evidencia**, calculada solo con lo entregado y ejecutado: `no_results`
   y `search_failed` jamás se confunden; `insufficient_relevance` no es ausencia de resolución.
3. **Citas**: a contenido entregado al Investigador, con ticket y versión exactos, ≠ ticket
   analizado, a antecedentes relevantes y coherentes con la base de datos (versión, procedencia y
   estados de validación). El resultado validado lleva la procedencia verificada, no la que afirme
   el modelo. Los pasos exigen una resolución citada.
4. **Referencias literales y comandos**: `quoted_reference` literal de lo entregado de una fuente
   citada; un fragmento con apariencia de comando (heurística, sin garantía universal) debe estar
   literalmente en una fuente citada.
5. **Reparación única y descarte**: los problemas de citas, referencias o comandos piden una
   reparación mientras quede; agotada, el elemento se descarta y se contabiliza
   (`validation_summary`). Citar un antecedente irrelevante o uno sin resoluciones consultadas
   descarta el elemento sin reparación. Nunca se devuelve una cita inválida.

`synthetic_resolutions_cited` cuenta las sintéticas sin revisar citadas (solo en causas). Una
`synthetic_unreviewed` no fundamenta pasos (`synthetic_not_usable`) ni basta para
`relevant_with_resolutions`: si los relevantes solo tienen sintéticas ⇒
`relevant_without_resolutions` con un aviso fijo (`SYNTHETIC_ONLY_NOTE`); con procedencias mixtas,
solo las demás fundamentan pasos.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol

from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.agents.investigator import (
    Citation,
    DiagnosticStep,
    InvestigatorOutput,
    PossibleCause,
    PrecedentVerdict,
    ResolutionCitation,
)
from incident_assistant.agents.spec import ValidationReport, ValidationUnavailable
from incident_assistant.db.session import StatementBudget, StatementBudgetExhausted
from incident_assistant.orchestration.commands import command_like_fragments
from incident_assistant.orchestration.evidence_registry import DeliveredResolution
from incident_assistant.orchestration.investigation_result import (
    EvidenceSituation,
    InvestigationResult,
    ValidatedCause,
    ValidatedCitation,
    ValidatedResolutionCitation,
    ValidatedStep,
    ValidatedTicketCitation,
)
from incident_assistant.orchestration.run import AnalysisRun, ToolCallRecord
from incident_assistant.resolutions.views import (
    SYNTHETIC_UNREVIEWED,
    ResolutionLookup,
    ResolutionVersionView,
    resolution_origin,
)

INVESTIGATOR_AGENT = "investigator"
SEARCH_TOOL = "search_similar_tickets"
RESOLUTIONS_TOOL = "get_ticket_resolutions"
INSUFFICIENT = frozenset({"no_results", "search_failed", "insufficient_relevance"})
# Aviso fijo (no generado) cuando los relevantes solo tienen resoluciones sintéticas sin revisar.
SYNTHETIC_ONLY_NOTE = (
    "Existen resoluciones sintéticas sin revisar, pero no evidencia histórica utilizable."
)
# Problemas de elementos que justifican la reparación única; el resto se descarta sin ella.
REPAIRABLE = (
    ("invalid_citations", ("self_citations", "citations_not_delivered", "citations_inconsistent")),
    ("invalid_citations", ("steps_without_resolution", "synthetic_not_usable")),
    ("quote_not_literal", ("quotes_not_literal",)),
    ("generated_command", ("generated_commands",)),
)
CITATION_PRIORITY = (
    "self_citations",
    "citations_not_delivered",
    "citations_inconsistent",
    "cites_not_relevant",
)


class ResolutionReader(Protocol):
    def get_ticket_resolutions(
        self, ticket_id: int, *, statement_budget: StatementBudget | None = None
    ) -> ResolutionLookup: ...

    def get_resolution_version(
        self,
        resolution_id: int,
        version_no: int,
        *,
        statement_budget: StatementBudget | None = None,
    ) -> ResolutionVersionView | None: ...


@dataclass(frozen=True)
class InvestigatorEvidence:
    """Lo que el Investigador recibió y ejecutó en su etapa (nada de lo de otros agentes)."""

    analyzed_ticket_id: int
    precedents: Mapping[int, str]  # antecedente entregado → extracto entregado
    resolutions: tuple[DeliveredResolution, ...]
    calls: tuple[ToolCallRecord, ...]

    @classmethod
    def from_run(cls, run: AnalysisRun) -> InvestigatorEvidence:
        registry = run.registry
        precedents: dict[int, str] = {}
        for ticket_id in sorted(registry.delivered_ticket_ids(INVESTIGATOR_AGENT)):
            delivered = registry.delivered_precedent(INVESTIGATOR_AGENT, ticket_id)
            if delivered is not None:
                precedents[ticket_id] = delivered.excerpt
        return cls(
            analyzed_ticket_id=run.ticket_id,
            precedents=precedents,
            resolutions=tuple(registry.delivered_resolutions(INVESTIGATOR_AGENT)),
            calls=tuple(run.stage(INVESTIGATOR_AGENT).records),
        )


@dataclass(frozen=True)
class InvestigationValidation(ValidationReport):
    # `analyses.evidence_situation`: `None` si las precondiciones no se cumplen (nunca se infiere).
    evidence_situation: EvidenceSituation | None = None
    # Juicio por antecedente entregado y fuentes citadas, para `analysis_sources`.
    relevance: Mapping[int, str] = field(default_factory=dict)
    cited_ticket_ids: frozenset[int] = frozenset()
    cited_resolution_version_ids: frozenset[int] = frozenset()


LookupState = Literal["found", "synthetic", "none", "pending"]


class InvestigationValidator:
    def __init__(self, resolutions: ResolutionReader | None) -> None:
        self._resolutions = resolutions

    def validate(
        self,
        output: InvestigatorOutput,
        evidence: InvestigatorEvidence,
        *,
        repairable: bool,
        statement_budget: StatementBudget | None = None,
    ) -> InvestigationValidation:
        if self._resolutions is None:
            raise RuntimeError("El validador del Investigador requiere el lector de resoluciones.")
        counts: Counter[str] = Counter()
        searches = [c for c in evidence.calls if c.tool_name == SEARCH_TOOL and _attempted(c)]
        if not searches:  # P1: una búsqueda no ejecutada no es una búsqueda sin resultados
            return _unmet("search_not_executed", counts)
        verdicts, missing = _verdicts(output.precedents, evidence, counts)
        states: dict[int, LookupState] = {}
        if not evidence.precedents:
            situation: EvidenceSituation = (
                "search_failed" if any(c.outcome == "failed" for c in searches) else "no_results"
            )
        elif missing:  # P2
            return _unmet("relevance_verdicts_missing", counts, _ids("Sin veredicto", missing))
        else:
            relevant = [i for i, kind in verdicts.items() if kind == "relevant"]
            states = {i: _lookup_state(evidence, i) for i in relevant}
            if not relevant:
                situation = "insufficient_relevance"
            elif "found" in states.values():
                situation = "relevant_with_resolutions"
            elif all(state in ("none", "synthetic") for state in states.values()):  # P3
                situation = "relevant_without_resolutions"
            else:
                pending = [i for i, state in states.items() if state == "pending"]
                return _unmet(
                    "resolution_lookup_pending", counts, _ids("Resoluciones sin consultar", pending)
                )
        return _Assessment(
            self._resolutions, evidence, verdicts, states, counts, statement_budget
        ).finish(output, situation, repairable)


def _attempted(call: ToolCallRecord) -> bool:
    """Ejecutada o fallida en ejecución; un rechazo previo (alcance, argumentos…) no cuenta."""
    return call.outcome in ("executed", "failed")


def _unmet(code: str, counts: Counter[str], detail: str | None = None) -> InvestigationValidation:
    summary = {**counts, "preconditions_unmet": 1}
    return InvestigationValidation(
        False, code, summary, failure_reason="incomplete_evidence", detail=detail
    )


def _ids(label: str, ids: list[int] | set[int]) -> str:
    return f"{label}: {', '.join(str(i) for i in sorted(ids))}."


def _verdicts(
    precedents: list[PrecedentVerdict], evidence: InvestigatorEvidence, counts: Counter[str]
) -> tuple[dict[int, str], set[int]]:
    """Veredicto único por antecedente entregado; los demás se descartan y se contabilizan.

    Veredictos contradictorios para un mismo antecedente equivalen a no tener veredicto.
    """
    by_ticket: dict[int, list[str]] = {}
    for verdict in precedents:
        if verdict.ticket_id not in evidence.precedents:
            counts["precedents_removed"] += 1
            continue
        by_ticket.setdefault(verdict.ticket_id, []).append(verdict.relevance)
    verdicts: dict[int, str] = {}
    for ticket_id, kinds in by_ticket.items():
        if len(set(kinds)) == 1:
            verdicts[ticket_id] = kinds[0]
            counts["duplicate_verdicts"] += len(kinds) - 1
    return verdicts, set(evidence.precedents) - set(verdicts)


def _lookup_state(evidence: InvestigatorEvidence, ticket_id: int) -> LookupState:
    """`found` con consulta ejecutada y alguna resolución **utilizable** (no sintética sin revisar)
    entregada; `synthetic` si todas las entregadas son sintéticas (existen, pero no fundamentan
    pasos); `none` solo con consulta ejecutada `no_resolutions`; en otro caso `pending` (no
    consultada o fallida)."""
    executed = [
        c
        for c in evidence.calls
        if c.tool_name == RESOLUTIONS_TOOL and c.ticket_id == ticket_id and c.outcome == "executed"
    ]
    delivered = [r for r in evidence.resolutions if r.ticket_id == ticket_id]
    if any(c.result_status == "found" for c in executed) and delivered:
        return "found" if any(not _is_synthetic(r) for r in delivered) else "synthetic"
    if any(c.result_status == "no_resolutions" for c in executed):
        return "none"
    return "pending"


def _is_synthetic(delivered: DeliveredResolution) -> bool:
    data = delivered.data
    return resolution_origin(data.provenance, data.source_validation_status) == SYNTHETIC_UNREVIEWED


class _Assessment:
    """Evaluación de las causas y pasos frente a la evidencia entregada."""

    def __init__(
        self,
        resolutions: ResolutionReader,
        evidence: InvestigatorEvidence,
        verdicts: dict[int, str],
        states: dict[int, LookupState],
        counts: Counter[str],
        statement_budget: StatementBudget | None,
    ) -> None:
        self._reader = resolutions
        self._evidence = evidence
        self._verdicts = verdicts
        self._states = states
        self._counts = counts
        self._budget = statement_budget
        self._consistency: dict[tuple[int, int], bool] = {}

    def finish(
        self, output: InvestigatorOutput, situation: EvidenceSituation, repairable: bool
    ) -> InvestigationValidation:
        explanation = (output.insufficient_evidence_explanation or "").strip() or None
        sufficient = situation == "relevant_with_resolutions"
        judged: dict[int, PrecedentVerdict] = {}
        for verdict in output.precedents:
            if verdict.ticket_id in self._verdicts:
                judged.setdefault(verdict.ticket_id, verdict)
        precedents = list(judged.values())
        if not sufficient and explanation is None:
            return InvestigationValidation(
                False, "explanation_required", dict(self._counts), evidence_situation=situation
            )
        causes, steps = output.possible_causes, output.steps
        if situation in INSUFFICIENT:  # nada citable: causas y pasos se descartan
            self._counts["causes_discarded"] += len(causes)
            self._counts["steps_discarded"] += len(steps)
            causes, steps = [], []
        elif situation == "relevant_without_resolutions":  # solo causas citando antecedentes
            self._counts["steps_discarded"] += len(steps)
            steps = []
            if "synthetic" in self._states.values():
                self._counts["synthetic_only_precedents"] = sum(
                    1 for state in self._states.values() if state == "synthetic"
                )
                explanation = f"{explanation} {SYNTHETIC_ONLY_NOTE}"
        problems = self._assess(causes, steps)
        repair = self._repair_code(problems) if repairable else None
        if repair is not None:
            return InvestigationValidation(
                False,
                repair,
                dict(self._counts),
                evidence_situation=situation,
            )
        return self._result(output, situation, precedents, explanation, causes, steps, problems)

    # --- Evaluación de elementos ----------------------------------------------------------------

    def _assess(self, causes: list[PossibleCause], steps: list[DiagnosticStep]) -> dict[int, str]:
        """Problema (uno por elemento) de cada causa y paso, indexado por `id()` del elemento."""
        problems: dict[int, str] = {}
        for cause in causes:
            reason = self._problem(cause.description, cause.citations, None, is_step=False)
            if reason is not None:
                problems[id(cause)] = reason
        for step in steps:
            reason = self._problem(
                step.description, step.citations, step.quoted_reference, is_step=True
            )
            if reason is not None:
                problems[id(step)] = reason
        for reason in problems.values():
            self._counts[reason] += 1
        return problems

    def _problem(
        self,
        description: str,
        citations: list[Citation],
        quoted: str | None,
        *,
        is_step: bool,
    ) -> str | None:
        citation_problems = {r for c in citations if (r := self._citation_problem(c)) is not None}
        for reason in CITATION_PRIORITY:
            if reason in citation_problems:
                return reason
        if is_step:
            cited_tickets = {c.ticket_id for c in citations}
            if any(self._states.get(t) == "pending" for t in cited_tickets):
                return "resolution_lookup_missing"  # P4: sin resoluciones consultadas
            resolutions = [c for c in citations if isinstance(c, ResolutionCitation)]
            synthetic = [d for c in resolutions if (d := self._delivered(c)) and _is_synthetic(d)]
            if synthetic:  # una sintética sin revisar no fundamenta pasos
                return "synthetic_not_usable"
            if not resolutions:
                return "steps_without_resolution"
        texts = self._cited_texts(citations)
        if quoted is not None and quoted.strip() and not any(quoted in t for t in texts):
            return "quotes_not_literal"
        fragments = command_like_fragments(description)
        if any(not any(f in t for t in texts) for f in fragments):
            return "generated_commands"
        return None

    def _citation_problem(self, citation: Citation) -> str | None:
        if citation.ticket_id == self._evidence.analyzed_ticket_id:
            return "self_citations"
        delivered: DeliveredResolution | None = None
        if isinstance(citation, ResolutionCitation):
            delivered = self._delivered(citation)
            if delivered is None or delivered.ticket_id != citation.ticket_id:
                return "citations_not_delivered"
        elif citation.ticket_id not in self._evidence.precedents:
            return "citations_not_delivered"
        if self._verdicts.get(citation.ticket_id) != "relevant":
            return "cites_not_relevant"
        if delivered is not None and not self._is_consistent(delivered):
            return "citations_inconsistent"
        return None

    def _delivered(self, citation: ResolutionCitation) -> DeliveredResolution | None:
        for delivered in self._evidence.resolutions:
            data = delivered.data
            if (data.resolution_id, data.version_no) == (
                citation.resolution_id,
                citation.version_no,
            ):
                return delivered
        return None

    def _is_consistent(self, delivered: DeliveredResolution) -> bool:
        """Versión exacta, procedencia y estados coinciden con la base de datos (FR-021, FR-023)."""
        data = delivered.data
        key = (data.resolution_id, data.version_no)
        if key not in self._consistency:
            self._consistency[key] = self._verify(delivered)
        return self._consistency[key]

    def _verify(self, delivered: DeliveredResolution) -> bool:
        data = delivered.data
        try:
            version = self._reader.get_resolution_version(
                data.resolution_id, data.version_no, statement_budget=self._budget
            )
            lookup = self._reader.get_ticket_resolutions(
                delivered.ticket_id, statement_budget=self._budget
            )
        except SQLAlchemyError, StatementBudgetExhausted:
            raise ValidationUnavailable("database_error") from None
        if version is None or version.version_id != delivered.version_id:
            return False
        view = next((v for v in lookup.resolutions if v.resolution_id == data.resolution_id), None)
        return (
            view is not None
            and (view.provenance, view.validation_status)
            == (data.provenance, data.validation_status)
            and version.source_validation_status == data.source_validation_status
        )

    def _cited_texts(self, citations: list[Citation]) -> tuple[str, ...]:
        texts: list[str] = []
        for citation in citations:
            if isinstance(citation, ResolutionCitation):
                delivered = self._delivered(citation)
                if delivered is not None:
                    texts.extend(delivered.delivered_texts)
            else:
                texts.append(self._evidence.precedents.get(citation.ticket_id, ""))
        return tuple(t for t in texts if t)

    # --- Reparación y resultado -----------------------------------------------------------------

    def _repair_code(self, problems: dict[int, str]) -> str | None:
        reasons = set(problems.values())
        for code, group in REPAIRABLE:
            if reasons & set(group):
                return code
        return None

    def _result(
        self,
        output: InvestigatorOutput,
        situation: EvidenceSituation,
        precedents: list[PrecedentVerdict],
        explanation: str | None,
        causes: list[PossibleCause],
        steps: list[DiagnosticStep],
        problems: dict[int, str],
    ) -> InvestigationValidation:
        kept_causes = [c for c in causes if id(c) not in problems]
        kept_steps = [s for s in steps if id(s) not in problems]
        self._counts["causes_discarded"] += len(causes) - len(kept_causes)
        self._counts["steps_discarded"] += len(steps) - len(kept_steps)
        cited_tickets: set[int] = set()
        cited_versions: dict[int, DeliveredResolution] = {}
        validated_causes = [
            ValidatedCause(
                description=c.description,
                citations=self._enrich(c.citations, cited_tickets, cited_versions),
            )
            for c in kept_causes
        ]
        validated_steps = [
            ValidatedStep(
                description=s.description,
                citations=self._enrich(s.citations, cited_tickets, cited_versions),
                quoted_reference=s.quoted_reference if s.quoted_reference else None,
            )
            for s in kept_steps
        ]
        synthetic = sum(
            1
            for d in cited_versions.values()
            if resolution_origin(d.data.provenance, d.data.source_validation_status)
            == SYNTHETIC_UNREVIEWED
        )
        if synthetic:
            self._counts["synthetic_resolutions_cited"] = synthetic
        result = InvestigationResult(
            evidence_situation=situation,
            evidence_level="sufficient"
            if situation == "relevant_with_resolutions"
            else "insufficient",
            precedents=precedents,
            possible_causes=validated_causes,
            steps=validated_steps,
            insufficient_evidence_explanation=explanation,
        )
        return InvestigationValidation(
            True,
            None,
            dict(self._counts),
            result,
            evidence_situation=situation,
            relevance=dict(self._verdicts),
            cited_ticket_ids=frozenset(cited_tickets),
            cited_resolution_version_ids=frozenset(cited_versions),
        )

    def _enrich(
        self,
        citations: list[Citation],
        cited_tickets: set[int],
        cited_versions: dict[int, DeliveredResolution],
    ) -> list[ValidatedCitation]:
        enriched: list[ValidatedCitation] = []
        for citation in citations:
            cited_tickets.add(citation.ticket_id)
            if isinstance(citation, ResolutionCitation):
                delivered = self._delivered(citation)
                assert delivered is not None  # validada antes: solo se enriquecen citas válidas
                data = delivered.data
                cited_versions[delivered.version_id] = delivered
                enriched.append(
                    ValidatedResolutionCitation(
                        kind="resolution",
                        ticket_id=citation.ticket_id,
                        resolution_id=data.resolution_id,
                        version_no=data.version_no,
                        provenance=data.provenance,
                        validation_status=data.validation_status,
                        source_validation_status=data.source_validation_status,
                        origin=resolution_origin(data.provenance, data.source_validation_status),
                    )
                )
            else:
                enriched.append(
                    ValidatedTicketCitation(kind="ticket", ticket_id=citation.ticket_id)
                )
        return enriched
