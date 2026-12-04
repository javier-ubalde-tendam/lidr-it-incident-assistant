"""`ValidationService`: reglas deterministas sobre la salida de los agentes (T022, T025; R-08).

`validate_triage` aplica las reglas 1–5 de agents-and-tools.md §4 y `validate_investigation` las
del Investigador (§5: P1–P4, citas, situación de evidencia, referencias literales y comandos; véase
`investigation_validation`). El servicio no modifica la salida del modelo (devuelve una copia
saneada) y no escribe nada: la única lectura es la comprobación de citas a resoluciones contra la
base de datos, mediante el lector inyectado. Las etiquetas originales del ticket no intervienen.

Códigos fijos de fallo (sin texto sensible) para la reparación y el motivo de la etapa:
`value_out_of_catalog`, `null_without_reason` y `tools_not_used` (Triage); `search_not_executed`,
`relevance_verdicts_missing`, `resolution_lookup_pending`, `invalid_citations`,
`quote_not_literal`, `generated_command` y `explanation_required` (Investigador).
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from incident_assistant.agents.investigator import InvestigatorOutput
from incident_assistant.agents.spec import ValidationReport
from incident_assistant.agents.triage import TriageOutput
from incident_assistant.db.session import StatementBudget
from incident_assistant.orchestration.investigation_validation import (
    INVESTIGATOR_AGENT,
    InvestigationValidation,
    InvestigationValidator,
    InvestigatorEvidence,
    ResolutionReader,
)
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.tickets.catalog import Catalog, without_sensitive_values

__all__ = [
    "InvestigationValidation",
    "InvestigatorEvidence",
    "ResolutionReader",
    "TriageValidation",
    "ValidationService",
]

TRIAGE_AGENT = "triage"


@dataclass(frozen=True)
class TriageValidation(ValidationReport):
    # `analyses.has_valid_team_proposal`: solo con un equipo del catálogo del análisis.
    has_valid_team_proposal: bool = False


class ValidationService:
    def __init__(self, resolutions: ResolutionReader | None = None) -> None:
        """`resolutions` es obligatorio solo para validar al Investigador (citas a resoluciones)."""
        self._investigation = InvestigationValidator(resolutions)

    def validate_investigation(
        self,
        output: InvestigatorOutput,
        *,
        evidence: InvestigatorEvidence,
        repairable: bool,
        statement_budget: StatementBudget | None = None,
    ) -> InvestigationValidation:
        """P1–P4, citas y situación de evidencia; `ok` con un `InvestigationResult` saneado.

        `repairable` indica si aún cabe la reparación única: con ella, los problemas de citas,
        referencias o comandos la solicitan; sin ella, esos elementos se descartan y se cuentan.
        """
        return self._investigation.validate(
            output, evidence, repairable=repairable, statement_budget=statement_budget
        )

    def investigator_validator(
        self,
        run: AnalysisRun,
        *,
        max_repair_attempts: int = 1,
        statement_budget: StatementBudget | None = None,
    ) -> Callable[[BaseModel], ValidationReport]:
        """Validador del `AgentRunner`: la evidencia entregada, lo ejecutado y las reparaciones ya
        consumidas se leen de la ejecución en el momento de validar."""

        def validate(output: BaseModel) -> ValidationReport:
            if not isinstance(output, InvestigatorOutput):
                raise TypeError("La salida no es la del Investigador.")
            return self.validate_investigation(
                output,
                evidence=InvestigatorEvidence.from_run(run),
                repairable=run.stage(INVESTIGATOR_AGENT).repairs < max_repair_attempts,
                statement_budget=statement_budget,
            )

        return validate

    def validate_triage(
        self,
        output: TriageOutput,
        *,
        catalog: Catalog,
        delivered_ticket_ids: frozenset[int],
        executed_tool_calls: int,
    ) -> TriageValidation:
        """Aplica las reglas 1–5; el resultado saneado va en `output` solo si `ok`.

        Los valores válidos son los del catálogo transmisible (`without_sensitive_values`): uno
        retirado por contener datos sensibles no pudo ofrecerse al modelo y nunca es válido.
        """
        catalog = without_sensitive_values(catalog)
        cited = list(
            dict.fromkeys(i for i in output.precedent_ticket_ids if i in delivered_ticket_ids)
        )
        proposals = (
            (output.category, catalog.categories),
            (output.priority, catalog.priorities),
            (output.team, catalog.teams),
        )
        out_of_catalog = sum(
            1
            for proposal, entries in proposals
            if proposal.value is not None and proposal.value not in {e.value for e in entries}
        )
        summary = {
            "out_of_catalog": out_of_catalog,
            "precedents_removed": len(output.precedent_ticket_ids) - len(cited),
        }
        if executed_tool_calls < 1:
            return TriageValidation(
                False, "tools_not_used", summary, failure_reason="tools_not_used"
            )
        if out_of_catalog:
            return TriageValidation(False, "value_out_of_catalog", summary)
        has_null = any(proposal.value is None for proposal, _ in proposals)
        if has_null and not (output.uncertainties or output.missing_information):
            return TriageValidation(False, "null_without_reason", summary)
        sanitized = output.model_copy(update={"precedent_ticket_ids": cited})
        return TriageValidation(
            True,
            None,
            summary,
            sanitized,
            has_valid_team_proposal=output.team.value is not None,
        )

    def triage_validator(
        self, catalog: Catalog, run: AnalysisRun
    ) -> Callable[[BaseModel], ValidationReport]:
        """Validador del `AgentRunner`: los antecedentes entregados y las herramientas ejecutadas
        se leen de la ejecución en el momento de validar."""

        def validate(output: BaseModel) -> ValidationReport:
            if not isinstance(output, TriageOutput):
                raise TypeError("La salida no es la del Triage.")
            return self.validate_triage(
                output,
                catalog=catalog,
                delivered_ticket_ids=run.registry.delivered_ticket_ids(TRIAGE_AGENT),
                executed_tool_calls=run.stage(TRIAGE_AGENT).executed,
            )

        return validate
