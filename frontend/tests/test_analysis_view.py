"""Vista del análisis (T029; FR-038, FR-040; MVP-01; R-17) con `AppTest` y una API simulada."""

from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from fake_api import (
    FakeApi,
    analysis_detail_json,
    error_response,
    latest_analysis_json,
    login,
    new_app,
    ticket_detail,
    ticket_record,
    visible_text,
)

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-038", "002:FR-040", "002:MVP-01", "R-17")]

ANALYZE = "analyze_ticket"


def open_ticket(*analyses: dict[str, Any], **fake_options: Any) -> tuple[AppTest, FakeApi]:
    record = ticket_record(1)
    detail = ticket_detail(record)
    if analyses:
        detail["latest_analysis"] = latest_analysis_json(max(analyses, key=lambda a: a["id"]))
    fake = FakeApi(
        records=[record],
        details={1: detail},
        analyses={a["id"]: a for a in analyses},
        **fake_options,
    )
    app = login(new_app(fake))
    app.button(key="open_1").click()
    app.run()
    return app, fake


def respond_with(fake: FakeApi, analysis: dict[str, Any]) -> None:
    """`POST analyze` crea el análisis en la API simulada y responde `201` con su detalle."""

    def handler(_request: httpx.Request) -> httpx.Response:
        fake.analyses[analysis["id"]] = analysis
        fake.details[1]["latest_analysis"] = latest_analysis_json(analysis)
        return httpx.Response(201, json=analysis)

    fake.analyze_handler = handler


def test_a_ticket_without_analysis_offers_the_analyze_button() -> None:
    app, fake = open_ticket()

    text = visible_text(app)
    assert "Todavía no hay análisis automático" in text
    assert app.button(key=ANALYZE).label == "Analizar incidencia"
    assert app.button(key=ANALYZE).disabled is False
    assert not fake.calls("POST", "/tickets/1/analyze")
    assert [h.value for h in app.subheader].count("Resultados de IA") == 1


def test_analyze_runs_once_and_shows_the_result_with_the_progress_phase_closed() -> None:
    app, fake = open_ticket()
    respond_with(fake, analysis_detail_json())

    app.button(key=ANALYZE).click()
    app.run()

    assert len(fake.calls("POST", "/tickets/1/analyze")) == 1
    text = visible_text(app)
    assert "La VPN no conecta desde la oficina." in text
    assert "Análisis en curso" not in text
    assert not app.exception


def test_ai_results_are_visibly_separated_from_the_original_data() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    assert "Generado por IA" in text
    assert [h.value for h in app.subheader] == [
        "Datos originales",
        "Resoluciones históricas",
        "Resultados de IA",
        "Decisión humana",
        "Resolución confirmada por el técnico",
    ]
    assert "Triage" in text and "Investigador" in text


def test_triage_shows_justifications_uncertainties_and_precedents() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    for expected in (
        "Network Support",
        "Antecedente similar.",
        "2 - High",
        "Afecta a varios usuarios.",
        "No consta la versión del cliente VPN.",
        "Hora exacta del primer fallo.",
        "demo:INC0041",
    ):
        assert expected in text


def test_precedents_show_similarity_and_excerpt() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    assert "0.81" in text
    assert "La VPN no conecta tras el cambio de contraseña." in text
    assert "Mismo fallo." in text


def test_resolutions_show_version_provenance_and_explicit_synthetic_origin() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    assert "Texto histórico de la solución sintética." in text
    assert "Versión 1" in text
    assert "versión histórica" in text.lower()
    assert "Sintética sin revisar" in text
    assert "no es una solución confirmada por un técnico" in text
    assert "Solución confirmada por el técnico." in text
    assert "Confirmada por técnico" in text


def test_causes_and_steps_carry_their_citations() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    assert "Caché DNS obsoleta." in text
    assert "Vaciar la caché DNS del equipo." in text
    assert "demo:INC0041" in text
    assert "resolución 5" in text and "resolución 6" in text


def test_quoted_reference_is_a_historical_reference_never_a_command() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    assert "Referencia histórica citada" in text
    assert "ipconfig /flushdns" in text
    assert "no es una instrucción" in text.lower()
    assert not app.code


def test_evidence_situation_is_explained() -> None:
    app, _ = open_ticket(analysis_detail_json())

    text = visible_text(app)
    assert "Situación de la evidencia" in text
    assert "antecedentes relevantes con resoluciones" in text.lower()


def test_partial_results_explain_the_failed_stage_without_hiding_the_triage() -> None:
    partial = analysis_detail_json(status="partially_completed", investigation_ok=False)

    app, _ = open_ticket(partial)

    text = visible_text(app)
    assert "La VPN no conecta desde la oficina." in text
    assert "parcial" in text.lower()
    assert "no se ha completado" in text.lower()
    assert "proveedor de IA no está disponible" in text
    assert "relevant_with_resolutions" not in text


def test_insufficient_evidence_is_shown_with_its_explanation() -> None:
    insufficient = analysis_detail_json()
    insufficient["investigation"]["result"] = {
        "evidence_situation": "insufficient_relevance",
        "evidence_level": "insufficient",
        "precedents": [],
        "possible_causes": [],
        "steps": [],
        "insufficient_evidence_explanation": "Los antecedentes no son comparables.",
    }
    insufficient["investigation"]["evidence_situation"] = "insufficient_relevance"
    insufficient["investigation"]["evidence_level"] = "insufficient"

    app, _ = open_ticket(insufficient)

    text = visible_text(app)
    assert "Los antecedentes no son comparables." in text
    assert "evidencia insuficiente" in text.lower()


def test_a_changed_ticket_is_flagged() -> None:
    app, _ = open_ticket(analysis_detail_json(changed_parts=["ticket", "history"]))

    warnings = " ".join(w.value for w in app.warning)
    assert "ha cambiado desde este análisis" in warnings
    assert "historial" in warnings


def test_an_unchanged_ticket_has_no_change_notice() -> None:
    app, _ = open_ticket(analysis_detail_json())

    assert "ha cambiado desde este análisis" not in " ".join(w.value for w in app.warning)


def test_a_running_analysis_disables_the_button_and_can_be_refreshed() -> None:
    app, fake = open_ticket(analysis_detail_json(status="running"))

    assert app.button(key=ANALYZE).disabled is True
    assert "Análisis en curso" in visible_text(app)
    fake.analyses[9] = analysis_detail_json()
    fake.details[1]["latest_analysis"] = latest_analysis_json(fake.analyses[9])
    app.button(key="analysis_refresh").click()
    app.run()

    assert app.button(key=ANALYZE).disabled is False
    assert "La VPN no conecta desde la oficina." in visible_text(app)


def test_a_connection_cut_recovers_a_finished_analysis_with_latest_true() -> None:
    app, fake = open_ticket()
    finished = analysis_detail_json()

    def cut(_request: httpx.Request) -> httpx.Response:
        fake.analyses[9] = finished
        fake.details[1]["latest_analysis"] = latest_analysis_json(finished)
        raise httpx.ReadTimeout("tiempo agotado")

    fake.analyze_handler = cut
    app.button(key=ANALYZE).click()
    app.run()

    recovery = [q for q in fake.calls("GET", "/tickets/1/analyses") if q.url.params["latest"]]
    assert recovery and recovery[0].url.params["latest"] == "true"
    assert "La VPN no conecta desde la oficina." in visible_text(app)
    assert not app.exception


def test_a_timeout_while_the_analysis_keeps_running_asks_to_refresh() -> None:
    app, fake = open_ticket()
    running = analysis_detail_json(status="running")

    def cut(_request: httpx.Request) -> httpx.Response:
        fake.analyses[9] = running
        fake.details[1]["latest_analysis"] = latest_analysis_json(running)
        raise httpx.ReadTimeout("tiempo agotado")

    fake.analyze_handler = cut
    app.button(key=ANALYZE).click()
    app.run()

    assert "sigue en curso" in visible_text(app)
    assert app.button(key=ANALYZE).disabled is True
    assert app.button(key="analysis_refresh") is not None


def test_a_conflict_reports_the_analysis_in_progress() -> None:
    app, fake = open_ticket()
    fake.analyze_handler = lambda _r: httpx.Response(
        409,
        json={
            "error": {
                "code": "analysis_in_progress",
                "message": "Ya hay un análisis en curso para el ticket.",
                "details": [{"analysis_id": 9}],
            }
        },
    )

    app.button(key=ANALYZE).click()
    app.run()

    assert "Ya hay un análisis en curso" in visible_text(app)
    assert not app.exception


def test_an_unconfigured_model_is_reported_as_unavailable() -> None:
    app, fake = open_ticket()
    fake.analyze_handler = lambda _r: error_response(
        503, "llm_not_configured", "El análisis no está disponible."
    )

    app.button(key=ANALYZE).click()
    app.run()

    assert any(
        "servicio ha tenido un problema" in e.value or "no está disponible" in e.value
        for e in app.error
    )
    assert fake.calls("POST", "/tickets/1/analyze")


def test_generated_text_is_displayed_without_markdown_formatting() -> None:
    hostile = analysis_detail_json()
    hostile["triage"]["result"] = {
        **hostile["triage"]["result"],
        "summary": "**negrita** [enlace](http://malicioso.example)",
    }

    app, _ = open_ticket(hostile)

    text = visible_text(app)
    assert "\\*\\*negrita\\*\\*" in text
    assert "\\[enlace\\]" in text


def test_a_failed_analysis_without_results_is_explained() -> None:
    failed = analysis_detail_json(status="failed", investigation_ok=False)
    failed["status_reason"] = "llm_unavailable"
    failed["triage"] = {
        "status": "failed",
        "reason": "llm_unavailable",
        "result": None,
        "has_valid_team_proposal": False,
    }
    failed["sources"] = []

    app, _ = open_ticket(failed)

    text = visible_text(app)
    assert "proveedor de IA no está disponible" in text
    assert "fallido" in text.lower() or "no se ha completado" in text.lower()
    assert app.button(key=ANALYZE).disabled is False
