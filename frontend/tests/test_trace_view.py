"""Vista de trazas, métricas y consumo (T029; FR-038, FR-042; R-17) con `AppTest`."""

from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from fake_api import (
    FakeApi,
    analysis_detail_json,
    latest_analysis_json,
    login,
    new_app,
    ticket_detail,
    ticket_record,
    trace_json,
    visible_text,
)

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-038", "002:FR-042", "R-17")]


def open_trace(
    analysis: dict[str, Any] | None = None, trace: dict[str, Any] | None = None
) -> tuple[AppTest, FakeApi]:
    analysis = analysis or analysis_detail_json(
        status="partially_completed", investigation_ok=False
    )
    record = ticket_record(1)
    detail = ticket_detail(record)
    detail["latest_analysis"] = latest_analysis_json(analysis)
    fake = FakeApi(
        records=[record],
        details={1: detail},
        analyses={analysis["id"]: analysis},
        traces={} if trace is None and analysis["id"] != 9 else {9: trace or trace_json()},
    )
    app = login(new_app(fake))
    app.button(key="open_1").click()
    app.run()
    return app, fake


def test_the_trace_is_offered_in_its_own_section() -> None:
    app, fake = open_trace()

    assert [e.label for e in app.expander if "Traza" in e.label]
    assert fake.calls("GET", "/analyses/9/trace")


def test_the_trace_shows_stage_status_models_and_reasons() -> None:
    app, _ = open_trace()

    text = visible_text(app)
    for expected in ("gpt-6-luna", "0123456789ab", "ba9876543210", "llm_unavailable"):
        assert expected in text
    assert "openai:text-embedding-3-small@1536" in text
    assert "0.2.0" in text


def test_the_trace_shows_llm_attempts_and_tool_calls() -> None:
    app, _ = open_trace()

    text = visible_text(app)
    assert "search_similar_tickets" in text
    assert "llm_connection_error" in text
    assert "2100" in text


def test_the_trace_shows_metrics_and_consumption_with_unknown_cost_explained() -> None:
    app, _ = open_trace()

    text = visible_text(app)
    assert "9120" in text and "1430" in text  # consumo total del análisis
    assert "0.016" in text  # coste estimado del análisis
    assert "No disponible" in text  # coste de etapa desconocido, no inventado
    assert "41" in text  # duración


def test_the_trace_never_shows_free_text_from_the_analysis() -> None:
    app, _ = open_trace()

    text = visible_text(app)
    assert text.count("La VPN no conecta tras el cambio de contraseña.") <= 1
    assert "justification" not in text


def test_a_missing_trace_is_reported_without_breaking_the_detail() -> None:
    analysis = analysis_detail_json(analysis_id=12, status="partially_completed")
    app, _ = open_trace(analysis, trace=None)

    assert not app.exception
    assert any("no existe" in e.value.lower() or "no se" in e.value.lower() for e in app.error)
    assert "Datos originales" in [h.value for h in app.subheader]
