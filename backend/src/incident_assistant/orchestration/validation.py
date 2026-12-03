"""`ValidationService`: reglas deterministas sobre la salida de los agentes (T022; R-12).

Por ahora solo el Triage (`validate_triage`, reglas 1–5 de agents-and-tools.md §4); la validación
de la evidencia del Investigador (`validate_investigation`) llega en I2-C. El servicio es puro: no
modifica la salida del modelo (devuelve una copia saneada), no accede a la base de datos y no
escribe nada; las etiquetas originales del ticket no intervienen.

Códigos fijos de fallo (sin texto sensible) para la reparación y el motivo de la etapa:
`value_out_of_catalog`, `null_without_reason` y `tools_not_used`.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from incident_assistant.agents.spec import ValidationReport
from incident_assistant.agents.triage import TriageOutput
from incident_assistant.orchestration.run import AnalysisRun
from incident_assistant.tickets.catalog import Catalog, without_sensitive_values

TRIAGE_AGENT = "triage"


@dataclass(frozen=True)
class TriageValidation(ValidationReport):
    # `analyses.has_valid_team_proposal`: solo con un equipo del catálogo del análisis.
    has_valid_team_proposal: bool = False


class ValidationService:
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
