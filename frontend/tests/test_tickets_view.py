from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from fake_api import (
    EMPTY_CATALOG,
    FakeApi,
    login,
    new_app,
    ticket_record,
    visible_text,
)

pytestmark = [pytest.mark.unit, pytest.mark.req("002:FR-005", "002:FR-038", "002:FR-040")]

CATALOG: dict[str, Any] = {
    "categories": [
        {"value": "Ticket", "ticket_count": 6},
        {"value": "Deployment", "ticket_count": 2},
    ],
    "priorities": [{"value": "High", "ticket_count": 5}, {"value": "Low", "ticket_count": 3}],
    "teams": [{"value": "Network Support", "ticket_count": 4}],
    "sha256": "abc",
}


def many_tickets(count: int) -> list[dict[str, Any]]:
    return [ticket_record(i) for i in range(count, 0, -1)]


def apply_filters(app: AppTest, **selected: Any) -> AppTest:
    for key, value in selected.items():
        if key == "q":
            app.text_input(key="filter_q").input(value)
        else:
            app.selectbox(key=f"filter_{key}").select(value)
    app.button(key="filter_submit").click()
    return app.run()


def test_the_list_shows_identification_total_and_analysis_indicator() -> None:
    records = [
        ticket_record(2, short_description="VPN no conecta"),
        ticket_record(1),
    ]
    fake = FakeApi(records=records, analysed_ids={2})

    app = login(new_app(fake))

    text = visible_text(app)
    assert "INC0002" in text and "VPN no conecta" in text and "INC0001" in text
    assert "2 incidencias" in text
    assert text.count("Con análisis") == 1 and text.count("Sin análisis") >= 1


def test_the_default_listing_asks_for_the_first_page_without_filters() -> None:
    fake = FakeApi(records=many_tickets(3))

    login(new_app(fake))

    assert fake.list_queries() == [{"page": "1", "page_size": "25"}]


def test_filters_are_fed_by_the_catalog_and_status_uses_the_normalised_values() -> None:
    fake = FakeApi(records=many_tickets(3), catalog=CATALOG)

    app = login(new_app(fake))

    assert app.selectbox(key="filter_category").options == [
        "Todas",
        "Ticket (6)",
        "Deployment (2)",
    ]
    assert app.selectbox(key="filter_priority").options == ["Todas", "High (5)", "Low (3)"]
    assert app.selectbox(key="filter_team").options == ["Todos", "Network Support (4)"]
    assert app.selectbox(key="filter_status").options[0] == "Todos"
    assert "Cerrado" in app.selectbox(key="filter_status").options


def test_selected_filters_and_text_are_sent_to_the_api_and_reset_the_page() -> None:
    fake = FakeApi(records=many_tickets(3), catalog=CATALOG)
    app = login(new_app(fake))

    apply_filters(app, q="inc000", status="closed", priority="High", category="Ticket")

    assert fake.list_queries()[-1] == {
        "q": "inc000",
        "status": "closed",
        "priority": "High",
        "category": "Ticket",
        "page": "1",
        "page_size": "25",
    }


def test_filtering_by_analysis_availability_is_supported() -> None:
    fake = FakeApi(records=many_tickets(3), analysed_ids={1})
    app = login(new_app(fake))

    app = apply_filters(app, has_analysis=True)

    assert fake.list_queries()[-1]["has_analysis"] == "true"
    assert "INC0001" in visible_text(app) and "INC0003" not in visible_text(app)


def test_pagination_shows_the_page_and_total_and_moves_between_pages() -> None:
    fake = FakeApi(records=many_tickets(60))
    app = login(new_app(fake))
    assert "Página 1 de 3" in visible_text(app) and "60 incidencias" in visible_text(app)
    assert app.button(key="page_previous").disabled

    app.button(key="page_next").click()
    app.run()

    assert fake.list_queries()[-1]["page"] == "2"
    assert "Página 2 de 3" in visible_text(app)
    assert "INC0035" in visible_text(app) and "INC0060" not in visible_text(app)

    app.button(key="page_previous").click()
    app.run()
    assert "Página 1 de 3" in visible_text(app)


def test_the_last_page_cannot_advance() -> None:
    app = login(new_app(FakeApi(records=many_tickets(26))))

    app.button(key="page_next").click()
    app.run()

    assert app.button(key="page_next").disabled


def test_an_empty_result_explains_it_and_offers_to_clear_the_filters() -> None:
    fake = FakeApi(records=many_tickets(3), catalog=CATALOG)
    app = login(new_app(fake))

    app = apply_filters(app, q="no-existe")

    assert "No hay incidencias que coincidan" in visible_text(app)
    assert "Página" not in visible_text(app)
    app.button(key="filter_clear").click()
    app.run()
    assert fake.list_queries()[-1] == {"page": "1", "page_size": "25"}
    assert "INC0001" in visible_text(app)


def test_an_empty_database_is_explained_differently_from_an_empty_result() -> None:
    app = login(new_app(FakeApi(records=[])))

    assert "No hay incidencias almacenadas" in visible_text(app)


def test_empty_catalogs_do_not_invent_values_and_the_list_still_works() -> None:
    fake = FakeApi(records=many_tickets(2), catalog=EMPTY_CATALOG)

    app = login(new_app(fake))

    assert not app.exception
    for key in ("category", "priority", "team"):
        assert app.selectbox(key=f"filter_{key}").options in (["Todas"], ["Todos"])
        assert app.selectbox(key=f"filter_{key}").disabled
    assert "Sin valores en el catálogo" in visible_text(app)
    assert "INC0001" in visible_text(app)


def test_null_fields_are_shown_as_unavailable_never_as_none_or_null() -> None:
    record = ticket_record(4, priority=None, category=None, assignment_group=None, opened_at=None)

    app = login(new_app(FakeApi(records=[record], catalog=EMPTY_CATALOG)))

    text = visible_text(app)
    assert "No disponible" in text
    for technical in ("None", "null", "NaN"):
        assert technical not in text


def test_english_text_and_anonymisation_markers_are_displayed_literally() -> None:
    record = ticket_record(5, short_description="ph_name reports *login* failure on [portal]")

    app = login(new_app(FakeApi(records=[record])))

    values = [m.value for m in app.markdown]
    assert any("ph\\_name reports \\*login\\* failure on \\[portal\\]" in v for v in values)


def test_a_catalog_or_list_failure_is_reported_without_internal_details() -> None:
    import httpx

    fake = FakeApi(records=many_tickets(2))
    app = login(new_app(fake))
    fake.outage = lambda request: httpx.Response(
        500, json={"error": {"code": "internal_error", "message": "boom: psycopg", "details": []}}
    )

    app.button(key="filter_submit").click()
    app.run()

    assert not app.exception
    assert "psycopg" not in visible_text(app) and "boom" not in visible_text(app)
    assert len(app.error) == 1


def test_selecting_a_ticket_opens_its_detail_and_the_filters_survive_going_back() -> None:
    record = ticket_record(9, short_description="Impresora")
    fake = FakeApi(
        records=[record, ticket_record(10, short_description="Otra", priority="Low")],
        details={
            9: {
                "ticket": record,
                "history": [],
                "history_truncated": False,
                "resolutions": [],
                "latest_analysis": None,
                "latest_decision": None,
            }
        },
        catalog=CATALOG,
    )
    app = login(new_app(fake))
    apply_filters(app, q="impresora")

    app.button(key="open_9").click()
    app.run()
    assert app.session_state["selected_ticket_id"] == 9
    assert len(fake.calls("GET", "/tickets/9")) == 1

    app.button(key="detail_back").click()
    app.run()
    assert app.text_input(key="filter_q").value == "impresora"
