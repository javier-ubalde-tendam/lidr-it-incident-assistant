import pytest

from incident_assistant.domain.enums import TicketStatus
from incident_assistant.domain.status_mapping import (
    UNKNOWN_STATUS_CODE,
    UnknownStatusError,
    normalize_status,
)

# Tabla de research R-08: valor de origen (ya en minúsculas) → estado normalizado.
R08_TABLE: dict[TicketStatus, tuple[str, ...]] = {
    TicketStatus.NEW: ("new", "nuevo", "1"),
    TicketStatus.IN_PROGRESS: (
        "in progress",
        "in_progress",
        "en curso",
        "active",
        "activo",
        "assigned",
        "asignado",
        "work in progress",
        "2",
    ),
    TicketStatus.ON_HOLD: (
        "on hold",
        "on_hold",
        "en espera",
        "pending",
        "pendiente",
        "awaiting",
        "3",
    ),
    TicketStatus.RESOLVED: ("resolved", "resuelto", "6"),
    TicketStatus.CLOSED: ("closed", "cerrado", "closed complete", "7"),
    TicketStatus.CANCELED: ("canceled", "cancelled", "cancelado", "closed incomplete", "8"),
}
R08_CASES = [(source, status) for status, sources in R08_TABLE.items() for source in sources]


@pytest.mark.req("FR-016")
def test_status_set_is_closed_and_matches_the_data_model() -> None:
    assert [status.value for status in TicketStatus] == [
        "new",
        "in_progress",
        "on_hold",
        "resolved",
        "closed",
        "canceled",
    ]


@pytest.mark.req("FR-016")
@pytest.mark.parametrize(("source", "expected"), R08_CASES)
def test_every_value_of_the_r08_table_is_normalized(source: str, expected: TicketStatus) -> None:
    assert normalize_status(source) is expected


@pytest.mark.req("FR-016")
@pytest.mark.parametrize(("source", "expected"), R08_CASES)
def test_normalization_ignores_case(source: str, expected: TicketStatus) -> None:
    assert normalize_status(source.upper()) is expected
    assert normalize_status(source.title()) is expected


@pytest.mark.req("FR-016")
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("Cerrádo", TicketStatus.CLOSED),
        ("EN ESPÉRA", TicketStatus.ON_HOLD),
        ("Résuelto", TicketStatus.RESOLVED),
        ("Nüevo", TicketStatus.NEW),
    ],
)
def test_normalization_ignores_accents(source: str, expected: TicketStatus) -> None:
    assert normalize_status(source) is expected


@pytest.mark.req("FR-016")
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("  Resolved  ", TicketStatus.RESOLVED),
        ("\tIn   Progress\n", TicketStatus.IN_PROGRESS),
        ("Closed\u00a0Complete", TicketStatus.CLOSED),
        (" 6 ", TicketStatus.RESOLVED),
    ],
)
def test_normalization_ignores_surrounding_and_repeated_whitespace(
    source: str, expected: TicketStatus
) -> None:
    assert normalize_status(source) is expected


@pytest.mark.req("FR-016", "FR-017")
@pytest.mark.parametrize(
    "source", ["", "   ", "unknown", "reabierto", "resolved by customer", "0", "4", "5", "9", "06"]
)
def test_unrecognized_status_is_reported_as_unknown_status(source: str) -> None:
    with pytest.raises(UnknownStatusError) as error:
        normalize_status(source)

    assert error.value.code == UNKNOWN_STATUS_CODE == "unknown_status"


@pytest.mark.req("FR-017", "FR-020")
def test_unknown_status_error_does_not_expose_the_source_value() -> None:
    with pytest.raises(UnknownStatusError) as error:
        normalize_status("estado-secreto-xyz")

    assert "estado-secreto-xyz" not in str(error.value)
    assert "estado-secreto-xyz" not in repr(error.value)
