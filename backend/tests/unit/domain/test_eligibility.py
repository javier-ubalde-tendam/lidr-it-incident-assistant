import inspect

import pytest

from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.domain.enums import TicketStatus

DESCRIPTION = "Descripción detallada de la incidencia."

# «Reabierto» es `in_progress` tras haber estado resuelto: para la política es un estado abierto.
OPEN_STATUSES = [TicketStatus.NEW, TicketStatus.IN_PROGRESS, TicketStatus.ON_HOLD]
FINISHED_STATUSES = [TicketStatus.RESOLVED, TicketStatus.CLOSED]
ALL_STATUSES = [*OPEN_STATUSES, TicketStatus.CANCELED, *FINISHED_STATUSES]


def is_eligible(status: TicketStatus, description: str, confirmed: bool) -> bool:
    return EligibilityPolicy().is_eligible(
        status=status, description=description, has_technician_confirmed_resolution=confirmed
    )


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("status", FINISHED_STATUSES)
def test_resolved_or_closed_with_description_is_eligible_without_confirmed_resolution(
    status: TicketStatus,
) -> None:
    assert is_eligible(status, DESCRIPTION, confirmed=False)


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("status", FINISHED_STATUSES)
@pytest.mark.parametrize("description", ["", "   ", "\r\n\t"])
def test_resolved_or_closed_with_empty_description_needs_a_confirmed_resolution(
    status: TicketStatus, description: str
) -> None:
    assert not is_eligible(status, description, confirmed=False)
    assert is_eligible(status, description, confirmed=True)


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("status", FINISHED_STATUSES)
def test_resolved_or_closed_with_description_and_confirmed_resolution_is_eligible(
    status: TicketStatus,
) -> None:
    assert is_eligible(status, DESCRIPTION, confirmed=True)


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("status", OPEN_STATUSES)
@pytest.mark.parametrize("description", [DESCRIPTION, ""])
def test_open_and_reopened_tickets_are_not_eligible_without_confirmed_resolution(
    status: TicketStatus, description: str
) -> None:
    assert not is_eligible(status, description, confirmed=False)


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("status", OPEN_STATUSES)
@pytest.mark.parametrize("description", [DESCRIPTION, ""])
def test_open_and_reopened_tickets_with_confirmed_resolution_are_eligible(
    status: TicketStatus, description: str
) -> None:
    assert is_eligible(status, description, confirmed=True)


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("description", [DESCRIPTION, ""])
def test_canceled_is_never_eligible_by_status_but_is_with_confirmed_resolution(
    description: str,
) -> None:
    assert not is_eligible(TicketStatus.CANCELED, description, confirmed=False)
    assert is_eligible(TicketStatus.CANCELED, description, confirmed=True)


@pytest.mark.req("FR-024")
@pytest.mark.parametrize("status", ALL_STATUSES)
def test_a_confirmed_resolution_always_makes_a_ticket_eligible(status: TicketStatus) -> None:
    assert is_eligible(status, "", confirmed=True)
    assert is_eligible(status, DESCRIPTION, confirmed=True)


@pytest.mark.req("FR-024")
def test_having_an_imported_resolution_is_not_an_input_of_the_policy() -> None:
    signature = inspect.signature(EligibilityPolicy.is_eligible)
    parameters = [name for name in signature.parameters if name != "self"]

    assert parameters == ["status", "description", "has_technician_confirmed_resolution"]
    assert all(
        signature.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY for name in parameters
    )
