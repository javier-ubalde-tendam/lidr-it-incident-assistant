import pytest

from incident_assistant.ingestion.issues import FileRole, StructuralError
from incident_assistant.ingestion.limits import (
    ImportLimits,
    check_file_size,
    check_ticket_count,
)


@pytest.mark.req("FR-042")
def test_ticket_count_over_the_limit_is_rejected() -> None:
    check_ticket_count(10_000, 10_000)

    with pytest.raises(StructuralError) as error:
        check_ticket_count(10_001, 10_000)

    assert error.value.code == "batch_too_large"


@pytest.mark.req("FR-042")
def test_file_over_the_limit_is_rejected_with_its_role() -> None:
    check_file_size(50 * 1024 * 1024, 50 * 1024 * 1024, file_role=FileRole.TICKETS)

    with pytest.raises(StructuralError) as error:
        check_file_size(50 * 1024 * 1024 + 1, 50 * 1024 * 1024, file_role=FileRole.HISTORY)

    assert (error.value.code, error.value.file_role) == ("file_too_large", FileRole.HISTORY)


@pytest.mark.req("FR-042")
def test_limits_are_configurable() -> None:
    limits = ImportLimits.from_megabytes(max_records=5, max_file_mb=2)

    assert limits.max_records == 5
    assert limits.max_file_bytes == 2 * 1024 * 1024
    with pytest.raises(StructuralError):
        check_ticket_count(6, limits.max_records)
