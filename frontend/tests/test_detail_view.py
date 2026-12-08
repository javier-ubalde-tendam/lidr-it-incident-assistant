from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from fake_api import (
    FakeApi,
    confirmed_resolution,
    history_entry,
    imported_resolution,
    login,
    new_app,
    ticket_detail,
    ticket_record,
    visible_text,
)

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-006", "002:FR-038", "002:FR-040")]


def open_detail(detail: dict[str, Any], **fake_options: Any) -> tuple[AppTest, FakeApi]:
    record = detail["ticket"]
    fake = FakeApi(records=[record], details={record["id"]: detail}, **fake_options)
    app = login(new_app(fake))
    app.button(key=f"open_{record['id']}").click()
    app.run()
    return app, fake


def test_the_detail_separates_original_data_resolutions_ai_results_and_human_decisions() -> None:
    record = ticket_record(1, description="Cannot open the portal.")
    app, _ = open_detail(ticket_detail(record, resolutions=[imported_resolution()]))

    headers = [h.value for h in app.subheader]

    assert headers == [
        "Datos originales",
        "Resoluciones históricas",
        "Resultados de IA",
        "Decisión humana",
        "Resolución confirmada por el técnico",
    ]


def test_original_data_include_identification_dates_and_description() -> None:
    record = ticket_record(
        1,
        short_description="VPN no conecta",
        description="Cannot connect to the VPN since this morning.",
        priority="High",
        category="Ticket",
        assignment_group="Network Support",
        source_status="Closed",
        resolved_at="2022-01-08T11:00:00Z",
    )

    app, _ = open_detail(ticket_detail(record))

    text = visible_text(app)
    for expected in (
        "INC0001",
        "VPN no conecta",
        "demo:INC0001",
        "Cannot connect to the VPN",
        "High",
        "Ticket",
        "Network Support",
        "Closed",
        "Cerrado",
        "2022-01-05 08:12 UTC",
        "2022-01-08 11:00 UTC",
        "2022-01-09 10:00 UTC",
    ):
        assert expected in text


def test_missing_summary_assignment_group_and_dates_are_explained_not_invented() -> None:
    record = ticket_record(
        1,
        summary=None,
        assignment_group=None,
        category=None,
        priority=None,
        opened_at=None,
        closed_at=None,
    )

    app, _ = open_detail(ticket_detail(record))

    text = visible_text(app)
    assert "Este ticket no tiene resumen" in text
    assert text.count("No disponible") >= 4
    for technical in ("None", "null", "NaN"):
        assert technical not in text


def test_the_summary_is_shown_when_it_exists() -> None:
    record = ticket_record(1, summary="Resumen original del ticket.")

    app, _ = open_detail(ticket_detail(record))

    assert "Resumen original del ticket." in visible_text(app)
    assert "no tiene resumen" not in visible_text(app)


def test_anonymisation_markers_and_english_text_are_preserved_and_explained() -> None:
    record = ticket_record(
        1, description="ph_name from ph_org reported *errors* in the [portal]\nSee ph_name_2."
    )

    app, _ = open_detail(ticket_detail(record))

    values = [m.value for m in app.markdown]
    assert any(
        "ph\\_name from ph\\_org reported \\*errors\\* in the \\[portal\\]" in v for v in values
    )
    assert any("marcadores" in c.value and "ph_*" in c.value for c in app.caption)


def test_the_history_is_listed_with_author_type_and_truncation_notice() -> None:
    history = [
        history_entry(2, content="Segundo comentario"),
        history_entry(1, entry_type=None, author=None, content='[SYSTEM] Status changed to "x"'),
    ]
    record = ticket_record(1)

    app, _ = open_detail(ticket_detail(record, history=history, history_truncated=True))

    text = visible_text(app)
    assert "Historial (2 entradas" in text
    assert "Segundo comentario" in text and "Status changed" in text
    assert "others:4ggo" in text
    assert "Comentario" in text and "Evento del sistema" in text
    assert "50 entradas más recientes" in text


def test_an_empty_history_is_stated() -> None:
    app, _ = open_detail(ticket_detail(ticket_record(1)))

    assert "Sin historial" in visible_text(app)


def test_imported_resolutions_are_labelled_as_not_validated_and_not_as_applied() -> None:
    resolution = imported_resolution(solution_text="The TLS version was upgraded.")

    app, _ = open_detail(ticket_detail(ticket_record(1), resolutions=[resolution]))

    text = visible_text(app)
    assert "The TLS version was upgraded." in text
    assert "Importada" in text and "No validada por un técnico" in text
    assert "no debe interpretarse como una solución aplicada" in text
    assert "Confirmada por" not in text
    assert any("no ha sido validada" in w.value for w in app.warning)


def test_technician_confirmed_resolutions_show_author_and_date_and_differ_visually() -> None:
    detail = ticket_detail(
        ticket_record(1), resolutions=[confirmed_resolution(), imported_resolution()]
    )

    app, _ = open_detail(detail)

    assert any("Luis Soporte" in s.value and "2026-12-01 09:30 UTC" in s.value for s in app.success)
    assert len(app.warning) == 1


def test_resolution_details_are_listed_when_available_and_omitted_when_null() -> None:
    resolution = imported_resolution(diagnosis="Root cause X", steps_text="1. Restart")

    app, _ = open_detail(ticket_detail(ticket_record(1), resolutions=[resolution]))

    text = visible_text(app)
    assert "Root cause X" in text and "Restart" in text
    assert "**Referencias**" not in text
    assert "None" not in text


def test_a_ticket_without_resolutions_says_so() -> None:
    app, _ = open_detail(ticket_detail(ticket_record(1)))

    assert "no tiene resoluciones" in visible_text(app)


def test_without_analysis_the_human_section_has_no_form_and_the_only_ai_action_is_analyze() -> None:
    app, _ = open_detail(ticket_detail(ticket_record(1)))

    text = visible_text(app)
    assert "análisis automático" in text and "decisión humana" in text.lower()
    # La sección de resolución confirmada (I4, T043) es independiente del análisis: su alta está
    # disponible siempre; la decisión de asignación sigue sin formulario.
    assert {b.key for b in app.button} == {
        "detail_back",
        "logout",
        "analyze_ticket",
        "resolution_register_1",
    }
    assert not [t for t in app.text_area if str(t.key).startswith("decision_")]
    assert not app.chat_input


def test_a_missing_ticket_shows_the_backend_message_and_allows_going_back() -> None:
    record = ticket_record(1)
    fake = FakeApi(records=[record], details={})
    app = login(new_app(fake))

    app.button(key="open_1").click()
    app.run()

    assert [e.value for e in app.error] == ["El ticket no existe."]
    app.button(key="detail_back").click()
    app.run()
    assert "selected_ticket_id" not in app.session_state
    assert "INC0001" in visible_text(app)


def test_a_session_revoked_while_viewing_a_ticket_returns_to_login() -> None:
    record = ticket_record(1)
    app, fake = open_detail(ticket_detail(record))

    fake.revoke_sessions()
    app.button(key="detail_back").click()
    app.run()

    assert app.text_input(key="login_username") is not None
