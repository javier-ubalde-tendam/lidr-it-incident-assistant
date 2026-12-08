"""Formulario e historial de la resolución confirmada (T043; FR-033, FR-037, FR-040) con `AppTest`.

La API está simulada (`FakeApi`): formulario de alta vacío aunque exista un análisis de IA,
ningún control que copie texto del análisis, mutación solo al enviar, validación local, errores
`409`/`422`, doble envío, corrección con motivo y versión esperada, historial con autor e
instante, avisos de indexación `pending`/`disabled` y separación respecto de la IA y de la
decisión de asignación.
"""

import json
from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from fake_api import (
    FakeApi,
    analysis_detail_json,
    confirmed_resolution_json,
    error_response,
    latest_analysis_json,
    login,
    new_app,
    ticket_detail,
    ticket_record,
    visible_text,
)

pytestmark = [
    pytest.mark.unit,
    pytest.mark.req("002:FR-033", "002:FR-035", "002:FR-037", "002:FR-040", "KB-01", "KB-03"),
]

TICKET = 1
SECTION = "Resolución confirmada por el técnico"
SOLUTION = f"resolution_solution_{TICKET}"
DIAGNOSIS = f"resolution_diagnosis_{TICKET}"
STEPS = f"resolution_steps_{TICKET}"
REFERENCES = f"resolution_references_{TICKET}"
REGISTER = f"resolution_register_{TICKET}"
STALE_REGISTER = "se registró una resolución confirmada"
STALE_CORRECTION = "La resolución ha cambiado desde que la consultó"
AI_TEXTS = ("Vaciar la caché DNS del equipo.", "Caché DNS obsoleta.", "ipconfig /flushdns")


def open_ticket(*, with_analysis: bool = True, **fake_options: Any) -> tuple[AppTest, FakeApi]:
    record = ticket_record(TICKET)
    detail = ticket_detail(record)
    analyses = {}
    if with_analysis:
        analysis = analysis_detail_json()
        analyses[analysis["id"]] = analysis
        detail["latest_analysis"] = latest_analysis_json(analysis)
    fake = FakeApi(records=[record], details={TICKET: detail}, analyses=analyses, **fake_options)
    return open_app(fake), fake


def open_app(fake: FakeApi) -> AppTest:
    app = login(new_app(fake))
    app.button(key=f"open_{TICKET}").click()
    return app.run()


def writes(fake: FakeApi, method: str) -> list[dict[str, Any]]:
    return [json.loads(r.content) for r in fake.calls(method, f"/tickets/{TICKET}/resolution")]


def fill(app: AppTest, **fields: str) -> None:
    keys = {"solution": SOLUTION, "diagnosis": DIAGNOSIS, "steps": STEPS, "references": REFERENCES}
    for name, value in fields.items():
        app.text_area(key=keys[name]).input(value)


def submit_register(app: AppTest, **fields: str) -> None:
    fill(app, **fields)
    app.button(key=REGISTER).click()
    app.run()


def with_confirmed(fake: FakeApi, *bodies: dict[str, Any]) -> FakeApi:
    fake.confirmed[TICKET] = confirmed_resolution_json(TICKET, list(bodies))
    return fake


def fix_key(name: str, version: int) -> str:
    return f"resolution_{name}_{TICKET}_{version}"


# --- Separación y formulario vacío -----------------------------------------------------------


def test_the_section_is_separate_and_after_ai_results_and_the_decision() -> None:
    app, _ = open_ticket()

    assert [h.value for h in app.subheader] == [
        "Datos originales",
        "Resoluciones históricas",
        "Resultados de IA",
        "Decisión humana",
        SECTION,
    ]


def test_the_registration_form_starts_empty_even_with_an_ai_analysis() -> None:
    app, _ = open_ticket()

    for key in (SOLUTION, DIAGNOSIS, STEPS, REFERENCES):
        assert app.text_area(key=key).value == ""
    assert "Vaciar la caché DNS" in visible_text(app)  # el análisis sí está a la vista


def test_no_control_copies_ai_results_into_the_resolution() -> None:
    app, _ = open_ticket()

    resolution_buttons = [b.label for b in app.button if "resolution" in str(b.key)]
    assert resolution_buttons == ["Registrar resolución"]
    labels = " ".join(b.label.lower() for b in app.button)
    assert "copiar" not in labels and "usar recomend" not in labels and "importar" not in labels


def test_editing_the_form_never_calls_the_mutation() -> None:
    app, fake = open_ticket()

    fill(app, solution="Borrador sin enviar")
    app.run()

    assert writes(fake, "POST") == []


def test_an_empty_solution_is_rejected_locally() -> None:
    app, fake = open_ticket()

    submit_register(app, solution="   ", diagnosis="Algo")

    assert "La solución es obligatoria." in [e.value for e in app.error]
    assert writes(fake, "POST") == []


# --- Alta ------------------------------------------------------------------------------------


def test_registering_sends_only_human_text_and_shows_the_saved_resolution() -> None:
    app, fake = open_ticket()

    submit_register(app, solution="Renovar el certificado.", steps="1. Renovar\n2. Reiniciar")

    (body,) = writes(fake, "POST")
    assert body == {
        "solution_text": "Renovar el certificado.",
        "diagnosis": None,
        "steps_text": "1. Renovar\n2. Reiniciar",
        "references_text": None,
    }
    assert not any(text in json.dumps(body, ensure_ascii=False) for text in AI_TEXTS)
    text = visible_text(app)
    assert "Confirmada por técnico · versión 1" in text and "Ana Técnica" in text
    assert "Resolución registrada como confirmada por técnico." in text
    assert REGISTER not in [b.key for b in app.button]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("pending", "la indexación del ticket ha quedado pendiente"),
        ("disabled", "la indexación está desactivada"),
        ("indexed", "se ha indexado como antecedente"),
        ("unchanged", "ya estaba al día"),
    ],
)
def test_the_indexing_outcome_is_explained_after_saving(status: str, expected: str) -> None:
    app, fake = open_ticket()
    fake.indexing_status = status

    submit_register(app, solution="Renovar el certificado.")

    assert expected in visible_text(app)
    if status in {"pending", "disabled"}:
        assert any(expected in w.value for w in app.warning)


def test_a_double_submission_shows_the_saved_resolution_without_a_second_one() -> None:
    app, fake = open_ticket()

    def registered_elsewhere(request: httpx.Request) -> httpx.Response:
        with_confirmed(fake, {"solution_text": "Registrada en otra pestaña."})
        return error_response(409, "confirmed_resolution_exists", "Ya existe.")

    fake.resolution_handler = registered_elsewhere
    submit_register(app, solution="Mi versión")

    assert len(writes(fake, "POST")) == 1
    text = visible_text(app)
    assert "ya tenía una resolución confirmada" in text
    assert "Registrada en otra pestaña." in text


def test_api_validation_errors_are_explained_without_losing_the_form() -> None:
    app, fake = open_ticket()
    fake.resolution_handler = lambda _request: httpx.Response(
        422,
        json={
            "error": {
                "code": "validation_error",
                "message": "La resolución no es válida.",
                "details": [{"field": "body.solution_text", "code": "too_long"}],
            }
        },
    )

    submit_register(app, solution="Texto")

    assert "La solución supera los 20.000 caracteres." in [e.value for e in app.error]
    assert app.text_area(key=SOLUTION).value == "Texto"


def test_an_unconfirmed_write_asks_to_check_before_resending() -> None:
    app, fake = open_ticket()

    def outage(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sin red")

    fake.resolution_handler = outage
    submit_register(app, solution="Texto")

    assert "No se ha podido confirmar si la operación quedó registrada" in visible_text(app)


def test_a_load_failure_does_not_hide_the_rest_of_the_detail() -> None:
    record = ticket_record(TICKET)
    fake = FakeApi(records=[record], details={TICKET: ticket_detail(record)})
    fake.resolution_get_handler = lambda _r: error_response(500, "internal_error", "x")

    app = open_app(fake)

    assert "No se ha podido cargar la resolución confirmada." in [e.value for e in app.error]
    assert "Datos originales" in [h.value for h in app.subheader]


# --- Corrección e historial ------------------------------------------------------------------


def test_the_current_version_and_history_show_author_date_and_reason() -> None:
    fake = with_confirmed(
        FakeApi(records=[ticket_record(TICKET)], details={TICKET: ticket_detail(ticket_record(1))}),
        {"solution_text": "Primera redacción", "created_by": {"id": 2, "display_name": "Luis"}},
        {"solution_text": "Segunda redacción", "change_reason": "Faltaba el reinicio."},
    )

    app = open_app(fake)

    text = visible_text(app)
    assert "Confirmada por técnico · versión 2" in text
    assert "Historial de versiones (2)" in text
    assert "(sustituida) · Luis" in text and "(vigente) · Ana Técnica" in text
    assert "Faltaba el reinicio." in text and "Primera redacción" in text
    assert "2026-12-08 10:01 UTC" in text


def test_a_correction_requires_a_reason_locally() -> None:
    fake = with_confirmed(
        FakeApi(records=[ticket_record(TICKET)], details={TICKET: ticket_detail(ticket_record(1))}),
        {"solution_text": "Primera redacción"},
    )
    app = open_app(fake)

    app.text_area(key=fix_key("fix_solution", 1)).input("Otra")
    app.button(key=fix_key("correct", 1)).click()
    app.run()

    assert "El motivo de la corrección es obligatorio." in [e.value for e in app.error]
    assert writes(fake, "PUT") == []


def test_a_correction_sends_the_expected_version_and_shows_the_new_one() -> None:
    fake = with_confirmed(
        FakeApi(records=[ticket_record(TICKET)], details={TICKET: ticket_detail(ticket_record(1))}),
        {"solution_text": "Primera redacción", "steps_text": "1. Reiniciar"},
    )
    app = open_app(fake)
    assert app.text_area(key=fix_key("fix_solution", 1)).value == "Primera redacción"

    app.text_area(key=fix_key("fix_solution", 1)).input("Redacción corregida")
    app.text_area(key=fix_key("fix_reason", 1)).input("Faltaba el certificado.")
    app.button(key=fix_key("correct", 1)).click()
    app.run()

    (body,) = writes(fake, "PUT")
    assert body["expected_version_no"] == 1
    assert body["change_reason"] == "Faltaba el certificado."
    assert (body["solution_text"], body["steps_text"]) == ("Redacción corregida", "1. Reiniciar")
    text = visible_text(app)
    assert "Confirmada por técnico · versión 2" in text
    assert "Corrección registrada como nueva versión" in text


def test_a_version_conflict_explains_and_shows_the_current_version() -> None:
    fake = with_confirmed(
        FakeApi(records=[ticket_record(TICKET)], details={TICKET: ticket_detail(ticket_record(1))}),
        {"solution_text": "Primera redacción"},
    )
    app = open_app(fake)

    def corrected_elsewhere(request: httpx.Request) -> httpx.Response:
        fake.confirmed[TICKET] = confirmed_resolution_json(
            TICKET,
            [{"solution_text": "Primera redacción"}, {"solution_text": "Corregida por otro"}],
        )
        return error_response(409, "version_conflict", "La resolución ha cambiado.")

    fake.resolution_handler = corrected_elsewhere

    app.text_area(key=fix_key("fix_reason", 1)).input("Mi motivo")
    app.button(key=fix_key("correct", 1)).click()
    app.run()

    text = visible_text(app)
    assert "La resolución ha cambiado desde que la consultó" in text
    assert "Confirmada por técnico · versión 2" in text and "Corregida por otro" in text


# --- Pestaña obsoleta: el navegador vuelve a pintar con el estado actual antes de procesar ------


def test_a_registration_from_a_stale_tab_explains_that_it_was_not_saved() -> None:
    app, fake = open_ticket()
    fill(app, solution="Mi versión desde la pestaña antigua")
    with_confirmed(fake, {"solution_text": "Registrada en otra pestaña."})  # la otra pestaña

    app.button(key=REGISTER).click()
    app.run()

    assert writes(fake, "POST") == []  # el formulario obsoleto ya no existe: no se envía
    text = visible_text(app)
    assert any(STALE_REGISTER in w.value for w in app.warning)  # aviso (amarillo), no info
    assert "Registrada en otra pestaña." in text
    assert "Mi versión desde la pestaña antigua" not in text


def test_a_correction_from_a_stale_tab_explains_that_it_was_not_saved() -> None:
    fake = with_confirmed(
        FakeApi(records=[ticket_record(TICKET)], details={TICKET: ticket_detail(ticket_record(1))}),
        {"solution_text": "Primera redacción"},
    )
    app = open_app(fake)
    app.text_area(key=fix_key("fix_reason", 1)).input("Mi motivo")
    fake.confirmed[TICKET] = confirmed_resolution_json(
        TICKET, [{"solution_text": "Primera redacción"}, {"solution_text": "Corregida por otro"}]
    )

    app.button(key=fix_key("correct", 1)).click()
    app.run()

    assert writes(fake, "PUT") == []
    text = visible_text(app)
    assert STALE_CORRECTION in text
    assert "Confirmada por técnico · versión 2" in text and "Corregida por otro" in text


def test_an_own_save_does_not_trigger_the_stale_page_notice() -> None:
    app, fake = open_ticket()
    fake.indexing_status = "unchanged"

    submit_register(app, solution="Renovar el certificado.")

    text = visible_text(app)
    assert "ya estaba al día" in text
    assert STALE_REGISTER not in text and STALE_CORRECTION not in text
