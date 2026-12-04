"""Fuga de etiquetas y datos sensibles en lo enviado al proveedor (T026; SC-010, D-12, R-06, R-11).

Ejecuta el orquestador completo con un modelo simulado que registra **cada** petición y comprueba,
sobre su serialización íntegra (instrucciones, elementos, continuación, herramientas y esquema):

- **Fuga de etiquetas** (D-12): la categoría, prioridad y equipo reales del ticket analizado no
  aparecen —ni como clave ni como valor— en el contexto de ningún agente, en su `get_ticket`, en el
  historial ni en el resumen del Triage que recibe el Investigador. Se distingue de la presencia
  **legítima** de los mismos valores en el catálogo o en antecedentes históricos, que sí debe
  aparecer: el almacén simulado devolvería las etiquetas del ticket analizado si alguien lo leyera
  como antecedente.
- **Datos sensibles**: ningún secreto ni dato personal ficticio llega al proveedor, ni en el
  contexto inicial, ni en los resultados de herramientas (ticket, historial, antecedentes y
  resoluciones), ni en el resultado del Triage que se reenvía al Investigador, ni en los argumentos
  que genera el propio modelo.
"""

import dataclasses
import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from incident_assistant.llm.base import LLMRequest
from incident_assistant.tickets.views import HistoricalLabels, HistoricalTicket
from tests.support.analysis_scripts import SEARCH, investigator_output, triage_output
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRET_VALUES, FICTITIOUS_SECRETS
from tests.support.fake_llm_provider import final_output, tool_call
from tests.support.fake_tool_services import FakeTickets, resolution_view, similar
from tests.support.orchestrator_rig import OrchestratorRig
from tests.support.tool_harness import ANALYZED

pytestmark = pytest.mark.req(
    "002:FR-011",
    "002:FR-027",
    "002:FR-028",
    "SC-010",
    "AC-01",
    "AC-06",
    "002:D-12",
    "002:R-06",
    "002:R-11",
)

# Etiquetas reales del ticket analizado con valores únicos: cualquier aparición es una fuga.
UNIQUE_LABELS = {
    "category": "ETIQUETA-CATEGORIA-ANALIZADO",
    "priority": "ETIQUETA-PRIORIDAD-ANALIZADO",
    "assignment_group": "ETIQUETA-EQUIPO-ANALIZADO",
}
# Etiquetas reales iguales a valores legítimos del catálogo y de los antecedentes.
SHARED_LABELS = {"category": "Red", "priority": "2 - High", "assignment_group": "Network Support"}
LABEL_KEYS = ("category", "priority", "assignment_group", "team")
SENSITIVE_TEXT = f"Datos: {' '.join(FICTITIOUS_PII.values())}\n" + "\n".join(
    FICTITIOUS_SECRETS.values()
)
SENSITIVE_VALUES = (*FICTITIOUS_SECRET_VALUES, *FICTITIOUS_PII.values())


@dataclass
class LabelledTickets(FakeTickets):
    """El almacén tiene etiquetas reales del ticket analizado: solo aparecerían si se leyera como
    un antecedente (`get_historical_*`) en lugar de como `TicketSnapshot`."""

    labels: dict[str, str] = field(default_factory=dict)

    def get_historical_ticket(
        self, ticket_id: int, *, statement_budget: Any = None
    ) -> HistoricalTicket:
        ticket = super().get_historical_ticket(ticket_id, statement_budget=statement_budget)
        if ticket_id != ANALYZED:
            return ticket
        return dataclasses.replace(ticket, **self.labels)

    def get_historical_labels(
        self, ticket_ids: list[int], *, statement_budget: Any = None
    ) -> dict[int, HistoricalLabels]:
        found = super().get_historical_labels(ticket_ids, statement_budget=statement_budget)
        if ANALYZED in found:
            found[ANALYZED] = HistoricalLabels(ANALYZED, "new", **self.labels)
        return found


def full_text(request: LLMRequest) -> str:
    return json.dumps(dataclasses.asdict(request), ensure_ascii=False, default=str)


def script() -> list[Any]:
    """Recorrido completo con el ticket analizado consultado por sus vías y datos sensibles."""
    leaky_summary = f"VPN caída. Contacto {FICTITIOUS_PII['email']} {FICTITIOUS_SECRETS['api_key']}"
    return [
        tool_call("get_ticket", {"ticket_id": ANALYZED}, call_id="t-ticket"),
        tool_call("get_ticket_history", {"ticket_id": ANALYZED, "limit": 5}, call_id="t-history"),
        tool_call("search_similar_tickets", SEARCH, call_id="t-search"),
        tool_call("get_catalog", call_id="t-catalog"),
        final_output(triage_output(summary=leaky_summary)),
        tool_call("get_ticket", {"ticket_id": ANALYZED}, call_id="i-ticket"),
        tool_call("search_similar_tickets", SEARCH, call_id="i-search"),
        tool_call("get_ticket_resolutions", {"ticket_id": 11}, call_id="i-res"),
        final_output(investigator_output()),
    ]


def rig(labels: dict[str, str] | None = None) -> OrchestratorRig:
    tickets = LabelledTickets(
        description=SENSITIVE_TEXT,
        history_contents=[SENSITIVE_TEXT],
        labels=labels if labels is not None else UNIQUE_LABELS,
    )
    subject = OrchestratorRig(
        script(), triage_max_iterations=8, investigator_max_iterations=8, tickets=tickets
    )
    subject.retrieval.results = [similar(11, excerpt=SENSITIVE_TEXT), similar(12)]
    subject.resolutions.by_ticket[11] = [resolution_view(5, solution_text=SENSITIVE_TEXT)]
    return subject


def sent(subject: OrchestratorRig) -> str:
    return "\n".join(full_text(r) for r in subject.provider.requests)


def test_the_real_labels_of_the_analyzed_ticket_never_reach_the_provider() -> None:
    subject = rig()

    detail = subject.analyze()

    assert detail.status == "completed"
    assert subject.provider.calls == 9
    for value in UNIQUE_LABELS.values():
        assert value not in sent(subject)


@pytest.mark.parametrize("labels", [UNIQUE_LABELS, SHARED_LABELS], ids=["unique", "shared"])
def test_the_analyzed_ticket_is_never_sent_with_label_keys(labels: dict[str, str]) -> None:
    subject = rig(labels)

    subject.analyze()

    checked = 0
    for request in subject.provider.requests:
        context = json.loads(request.items[0]["content"])["DATOS_NO_CONFIABLES"]["ticket"]
        assert not set(context) & set(LABEL_KEYS)
        for item in request.items[1:]:
            if item.get("type") != "function_call_output":
                continue
            ticket = json.loads(item["output"]).get("ticket")
            if isinstance(ticket, dict) and ticket.get("ticket_id") == ANALYZED:
                assert not set(ticket) & set(LABEL_KEYS)
                checked += 1
    assert checked >= 2  # el `get_ticket` del ticket analizado del Triage y del Investigador


def test_equal_values_in_the_catalog_and_in_precedents_are_legitimate_not_a_leak() -> None:
    subject = rig(SHARED_LABELS)

    subject.analyze()

    text = sent(subject)
    first = json.loads(subject.provider.requests[0].items[0]["content"])["DATOS_NO_CONFIABLES"]
    assert [e["value"] for e in first["catalog"]["categories"]] == ["Red"]  # valor del catálogo
    assert "Network Support" in text  # asignación histórica de los antecedentes
    # El ticket analizado, aun con esas mismas etiquetas, no las aporta por ninguna vía propia.
    assert "Network Support" not in json.dumps(first["ticket"])
    assert "Red" not in first["ticket"].values()


def test_a_label_leak_would_be_visible_to_the_unique_value_check() -> None:
    subject = rig()

    # Control negativo: leer el ticket analizado como antecedente expondría sus etiquetas.
    leaked = subject.tickets.get_historical_ticket(ANALYZED)

    assert leaked.category == UNIQUE_LABELS["category"]
    assert leaked.assignment_group == UNIQUE_LABELS["assignment_group"]


def test_no_secret_or_personal_data_reaches_the_provider_in_any_request() -> None:
    subject = rig()

    detail = subject.analyze()

    assert detail.status == "completed"
    for request in subject.provider.requests:
        text = full_text(request)
        for value in SENSITIVE_VALUES:
            assert value not in text


def test_the_triage_result_forwarded_to_the_investigator_is_protected() -> None:
    subject = rig()

    subject.analyze()

    first = next(
        r for r in subject.provider.requests if r.output_schema.name == "investigator_output"
    )
    triage = json.loads(first.items[0]["content"])["DATOS_NO_CONFIABLES"]["triage"]
    assert "[EMAIL]" in triage["summary"] and "[SECRET:" in triage["summary"]
    for value in SENSITIVE_VALUES:
        assert value not in json.dumps(triage)


def test_the_persisted_results_hold_no_original_labels() -> None:
    subject = rig()

    subject.analyze()

    row = subject.store.only()
    stored = json.dumps([row.triage_result, row.investigation_result])
    assert not any(value in stored for value in UNIQUE_LABELS.values())
