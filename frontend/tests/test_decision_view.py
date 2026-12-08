"""Formulario de decisión humana (T036; FR-030, FR-032, FR-040; MVP-08) con `AppTest`.

La API está simulada (`FakeApi`): se comprueba que la mutación solo ocurre al enviar el formulario,
la validación local, el estado deshabilitado, los errores `409`/`422`, el doble envío y la
separación visual entre datos originales, propuesta de IA y decisión humana.
"""

import json
from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from fake_api import (
    FakeApi,
    analysis_detail_json,
    decision_json,
    error_response,
    latest_analysis_json,
    latest_decision_json,
    login,
    new_app,
    ticket_detail,
    ticket_record,
    visible_text,
)

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-030", "002:FR-032", "002:FR-040", "MVP-08")]

ANALYSIS_ID = 9
CATALOG = {
    "categories": [],
    "priorities": [],
    "teams": [
        {"value": "Network Support", "ticket_count": 5},
        {"value": "Service Desk", "ticket_count": 4},
        {"value": "Soporte de Aplicaciones", "ticket_count": 1},
    ],
    "sha256": "0",
}
CHOICE = f"decision_choice_{ANALYSIS_ID}"
TEAM = f"decision_team_{ANALYSIS_ID}"
COMMENT = f"decision_comment_{ANALYSIS_ID}"
SUBMIT = f"decision_submit_{ANALYSIS_ID}"


def open_ticket(
    analysis: dict[str, Any] | None = None, **fake_options: Any
) -> tuple[AppTest, FakeApi]:
    record = ticket_record(1)
    detail = ticket_detail(record)
    analyses = {}
    if analysis is not None:
        analyses[analysis["id"]] = analysis
        detail["latest_analysis"] = latest_analysis_json(analysis)
        if analysis["decision"] is not None:
            detail["latest_decision"] = latest_decision_json(analysis["decision"])
    fake = FakeApi(
        records=[record], details={1: detail}, analyses=analyses, catalog=CATALOG, **fake_options
    )
    app = login(new_app(fake))
    app.button(key="open_1").click()
    app.run()
    return app, fake


def decisions(fake: FakeApi) -> list[dict[str, Any]]:
    return [json.loads(r.content) for r in fake.calls("POST", f"/analyses/{ANALYSIS_ID}/decision")]


def submit(app: AppTest, choice: str | None, team: str | None = None, comment: str = "") -> None:
    if choice is not None:
        app.radio(key=CHOICE).set_value(choice)
    if team is not None:
        app.selectbox(key=TEAM).select(team)
    if comment:
        app.text_area(key=COMMENT).input(comment)
    app.button(key=SUBMIT).click()
    app.run()


def test_the_three_blocks_are_separated_in_order() -> None:
    app, _ = open_ticket(analysis_detail_json())

    assert [h.value for h in app.subheader] == [
        "Datos originales",
        "Resoluciones históricas",
        "Resultados de IA",
        "Decisión humana",
        "Resolución confirmada por el técnico",
    ]


def test_without_analysis_there_is_nothing_to_decide() -> None:
    app, fake = open_ticket()

    assert "Analice la incidencia para poder decidir" in visible_text(app)
    assert not app.radio and not app.selectbox
    assert not decisions(fake)


def test_rendering_and_editing_the_form_never_calls_the_mutation() -> None:
    app, fake = open_ticket(analysis_detail_json())

    app.radio(key=CHOICE).set_value("modified")
    app.selectbox(key=TEAM).select("Service Desk")
    app.text_area(key=COMMENT).input("Todavía sin enviar")
    app.run()

    assert not decisions(fake)
    assert app.button(key=SUBMIT).disabled is False


def test_the_form_offers_only_the_decision_the_team_and_the_comment() -> None:
    app, _ = open_ticket(analysis_detail_json())

    assert app.radio(key=CHOICE).value is None
    assert app.radio(key=CHOICE).options == [
        "Aprobar el equipo propuesto",
        "Modificar el equipo",
        "Rechazar la propuesta",
    ]
    decision_areas = [t for t in app.text_area if str(t.key).startswith("decision_")]
    assert len(app.selectbox) == 1 and len(decision_areas) == 1
    assert "sugerencias informativas" in visible_text(app)


def test_the_team_choices_come_from_the_catalog_without_the_proposed_team() -> None:
    app, _ = open_ticket(analysis_detail_json())

    assert list(app.selectbox(key=TEAM).options) == ["Service Desk", "Soporte de Aplicaciones"]


def test_approving_sends_only_the_decision_and_shows_the_recorded_decision() -> None:
    app, fake = open_ticket(analysis_detail_json())

    submit(app, "approved")

    assert decisions(fake) == [{"decision": "approved"}]
    text = visible_text(app)
    assert "Decisión registrada: Aprobada" in text
    assert "Ana Técnica" in text and "2026-12-07 10:30 UTC" in text
    assert app.button(key=SUBMIT).disabled is True
    assert not app.exception


def test_modifying_sends_the_other_team_and_the_comment() -> None:
    app, fake = open_ticket(analysis_detail_json())

    submit(app, "modified", "Service Desk", "Lo valida primero Service Desk.")

    assert decisions(fake) == [
        {
            "decision": "modified",
            "final_team": "Service Desk",
            "comment": "Lo valida primero Service Desk.",
        }
    ]
    text = visible_text(app)
    assert "Decisión registrada: Modificada" in text
    assert "Service Desk" in text and "Lo valida primero Service Desk." in text
    assert "Equipo: Network Support" in text


def test_rejecting_sends_no_final_team_even_if_one_was_selected() -> None:
    app, fake = open_ticket(analysis_detail_json())

    submit(app, "rejected", "Service Desk", "No procede.")

    assert decisions(fake) == [{"decision": "rejected", "comment": "No procede."}]
    text = visible_text(app)
    assert "Decisión registrada: Rechazada" in text
    assert "Sin equipo final" in text


@pytest.mark.parametrize(
    ("choice", "team", "comment", "message"),
    [
        (None, None, "", "Seleccione una decisión."),
        ("modified", None, "Motivo", "Seleccione el equipo final."),
        ("modified", "Service Desk", "   ", "La observación es obligatoria."),
        ("rejected", None, "", "La observación es obligatoria."),
    ],
)
def test_invalid_forms_are_not_sent(
    choice: str | None, team: str | None, comment: str, message: str
) -> None:
    app, fake = open_ticket(analysis_detail_json())

    submit(app, choice, team, comment)

    assert message in [e.value for e in app.error]
    assert not decisions(fake)
    assert app.button(key=SUBMIT).disabled is False


def test_no_valid_proposal_disables_the_form() -> None:
    analysis = analysis_detail_json()
    analysis["triage"]["has_valid_team_proposal"] = False
    app, fake = open_ticket(analysis)

    assert "no tiene una propuesta de equipo válida" in visible_text(app)
    assert app.radio(key=CHOICE).disabled is True
    assert app.selectbox(key=TEAM).disabled is True
    assert app.text_area(key=COMMENT).disabled is True
    assert app.button(key=SUBMIT).disabled is True
    assert not decisions(fake)


def test_an_existing_decision_is_shown_and_the_form_is_disabled() -> None:
    existing = decision_json(
        decision="modified", final_team="Service Desk", comment="Decidido por Ana."
    )
    app, fake = open_ticket(analysis_detail_json(decision=existing))

    text = visible_text(app)
    assert "Decisión registrada: Modificada" in text
    assert "Ana Técnica" in text and "Decidido por Ana." in text
    assert "Propuesta original de la IA" in text and "Network Support" in text
    assert app.radio(key=CHOICE).disabled is True
    assert app.button(key=SUBMIT).disabled is True
    assert not decisions(fake)


def test_a_decision_on_an_earlier_analysis_is_labelled_as_such() -> None:
    record = ticket_record(1)
    newer = analysis_detail_json(10)
    detail = ticket_detail(record)
    detail["latest_analysis"] = latest_analysis_json(newer)
    detail["latest_decision"] = latest_decision_json(decision_json(analysis_id=9))
    fake = FakeApi(records=[record], details={1: detail}, analyses={10: newer}, catalog=CATALOG)
    app = login(new_app(fake))
    app.button(key="open_1").click()
    app.run()

    text = visible_text(app)
    assert "Decisión sobre un análisis anterior" in text
    assert "Todavía no hay decisión humana registrada para este análisis." in text
    assert app.button(key="decision_submit_10").disabled is False


def test_a_double_submit_ends_in_a_409_that_shows_the_saved_decision() -> None:
    analysis = analysis_detail_json()
    app, fake = open_ticket(analysis)

    def already_decided(_request: httpx.Request) -> httpx.Response:
        analysis["decision"] = decision_json(decision="approved")
        return httpx.Response(
            409,
            json={
                "error": {
                    "code": "decision_already_exists",
                    "message": "El análisis ya tiene una decisión.",
                    "details": [{"decision_id": 3}],
                }
            },
        )

    fake.decision_handler = already_decided
    submit(app, "approved")

    text = visible_text(app)
    assert "ya tenía una decisión registrada" in text
    assert "Decisión registrada: Aprobada" in text
    assert app.button(key=SUBMIT).disabled is True
    assert len(decisions(fake)) == 1


def test_a_409_without_a_valid_proposal_is_explained_without_a_retry() -> None:
    app, fake = open_ticket(analysis_detail_json())
    fake.decision_handler = lambda _r: error_response(
        409, "no_valid_proposal", "El análisis no tiene una propuesta de equipo válida."
    )

    submit(app, "approved")

    assert "no se ha registrado nada" in visible_text(app)
    assert len(decisions(fake)) == 1


def test_a_422_keeps_the_form_and_shows_the_catalog_message() -> None:
    app, fake = open_ticket(analysis_detail_json())
    fake.decision_handler = lambda _r: httpx.Response(
        422,
        json={
            "error": {
                "code": "validation_error",
                "message": "La decisión no es válida.",
                "details": [{"field": "body.final_team", "code": "team_not_in_catalog"}],
            }
        },
    )

    submit(app, "modified", "Service Desk", "Motivo")

    assert "El equipo no figura en el catálogo vigente." in [e.value for e in app.error]
    assert app.button(key=SUBMIT).disabled is False
    assert app.text_area(key=COMMENT).value == "Motivo"


def test_a_lost_connection_asks_to_check_before_resending() -> None:
    app, fake = open_ticket(analysis_detail_json())

    def broken(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("sin respuesta")

    fake.decision_handler = broken
    submit(app, "approved")

    assert "No se ha podido confirmar si la decisión quedó registrada" in visible_text(app)
    assert not app.exception


def test_comments_are_shown_as_plain_text() -> None:
    app, _ = open_ticket(analysis_detail_json())

    submit(app, "rejected", None, "**negrita** <b>x</b> [enlace](http://x)")

    text = visible_text(app)
    assert "\\*\\*negrita\\*\\*" in text and "\\[enlace\\]" in text


def test_a_session_revoked_while_deciding_returns_to_login() -> None:
    app, fake = open_ticket(analysis_detail_json())

    fake.revoke_sessions()
    submit(app, "approved")

    assert app.text_input(key="login_username") is not None


def test_a_stale_page_is_told_that_someone_else_already_decided() -> None:
    analysis = analysis_detail_json()
    app, fake = open_ticket(analysis)
    assert "ya tenía una decisión registrada" not in visible_text(app)

    # Otra pestaña decide mientras esta página sigue mostrando el formulario.
    created = decision_json(decision="approved")
    analysis["decision"] = created
    fake.details[1]["latest_decision"] = latest_decision_json(created)
    app.run()

    text = visible_text(app)
    assert "ya tenía una decisión registrada" in text
    assert "Decisión registrada: Aprobada" in text
    assert not decisions(fake)


def test_the_own_decision_does_not_trigger_the_stale_page_notice() -> None:
    app, _ = open_ticket(analysis_detail_json())

    submit(app, "approved")

    text = visible_text(app)
    assert "Decisión registrada. Ya no puede modificarse." in text
    assert "ya tenía una decisión registrada" not in text
