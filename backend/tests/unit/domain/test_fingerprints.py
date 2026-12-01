import hashlib
from datetime import UTC, datetime, timedelta, timezone

import pytest

from incident_assistant.domain.fingerprints import (
    canonical_datetime,
    canonical_text,
    fingerprint,
    text_hash,
)


@pytest.mark.req("FR-008")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("\r\n\t \n", None),
        ("  hola  ", "hola"),
        ("línea 1\r\nlínea 2", "línea 1\nlínea 2"),
        ("a\r\n\r\nb\r\n", "a\n\nb"),
        ("cafe\u0301", "caf\u00e9"),
    ],
)
def test_canonical_text(raw: str | None, expected: str | None) -> None:
    assert canonical_text(raw) == expected


@pytest.mark.req("FR-008")
def test_canonical_text_preserves_inner_whitespace_and_is_idempotent() -> None:
    assert canonical_text("a  b") == "a  b"
    once = canonical_text(" x\r\ny  ")
    assert canonical_text(once) == once


@pytest.mark.req("FR-008")
def test_canonical_datetime_is_utc_iso_8601() -> None:
    madrid = timezone(timedelta(hours=1))

    assert canonical_datetime(None) is None
    assert canonical_datetime(datetime(2025, 3, 1, 8, 15, tzinfo=UTC)) == "2025-03-01T08:15:00Z"
    assert canonical_datetime(datetime(2025, 3, 1, 9, 15, tzinfo=madrid)) == "2025-03-01T08:15:00Z"
    assert (
        canonical_datetime(datetime(2025, 3, 1, 8, 15, 0, 500, tzinfo=UTC))
        == "2025-03-01T08:15:00.000500Z"
    )


@pytest.mark.req("FR-008")
def test_canonical_datetime_rejects_naive_values_without_exposing_them() -> None:
    with pytest.raises(ValueError, match="zona horaria") as error:
        canonical_datetime(datetime(2025, 3, 1, 8, 15))

    assert "2025" not in str(error.value)


@pytest.mark.req("FR-008", "FR-009")
def test_text_hash_is_sha256_of_the_canonical_text() -> None:
    expected = hashlib.sha256("línea 1\nlínea 2".encode()).hexdigest()

    assert text_hash("línea 1\nlínea 2") == expected
    assert text_hash("  línea 1\r\nlínea 2\n") == expected
    assert len(expected) == 64


@pytest.mark.req("FR-008", "FR-029")
def test_text_hash_of_empty_text_is_null() -> None:
    assert text_hash(None) is None
    assert text_hash("  \r\n") is None


@pytest.mark.req("FR-008", "FR-029")
def test_text_hash_detects_real_changes() -> None:
    assert text_hash("Reiniciar el servicio") != text_hash("Reiniciar el servicio.")
    assert text_hash("a  b") != text_hash("a b")
    assert text_hash("Servicio") != text_hash("servicio")


def _ticket_fields() -> dict[str, str | datetime | None]:
    return {
        "short_description": "Outlook no abre",
        "description": "El cliente se bloquea\r\nal iniciar.",
        "summary": None,
        "status": "resolved",
        "opened_at": datetime(2025, 3, 1, 8, 15, tzinfo=UTC),
        "resolved_at": None,
    }


@pytest.mark.req("FR-008", "FR-009")
def test_fingerprint_is_deterministic_and_independent_of_field_order() -> None:
    fields = _ticket_fields()
    reordered = dict(reversed(list(fields.items())))

    assert fingerprint(fields) == fingerprint(dict(fields))
    assert fingerprint(fields) == fingerprint(reordered)
    assert len(fingerprint(fields)) == 64


@pytest.mark.req("FR-008", "FR-009")
def test_fingerprint_is_stable_against_crlf_whitespace_empty_values_and_equivalent_dates() -> None:
    base = fingerprint(_ticket_fields())
    madrid = timezone(timedelta(hours=1))
    noisy = _ticket_fields() | {
        "short_description": "  Outlook no abre\n",
        "description": "El cliente se bloquea\nal iniciar.  ",
        "summary": "   ",
        "opened_at": datetime(2025, 3, 1, 9, 15, tzinfo=madrid),
        "resolved_at": None,
    }

    assert fingerprint(noisy) == base
    assert fingerprint(_ticket_fields() | {"summary": ""}) == base


@pytest.mark.req("FR-008", "FR-009")
@pytest.mark.parametrize(
    "change",
    [
        {"description": "El cliente se bloquea al iniciar."},
        {"short_description": "Outlook no abre."},
        {"summary": "Cliente bloqueado"},
        {"status": "closed"},
        {"opened_at": datetime(2025, 3, 1, 8, 16, tzinfo=UTC)},
        {"resolved_at": datetime(2025, 3, 2, 8, 15, tzinfo=UTC)},
    ],
)
def test_fingerprint_detects_real_changes(change: dict[str, str | datetime]) -> None:
    assert fingerprint(_ticket_fields() | change) != fingerprint(_ticket_fields())


@pytest.mark.req("FR-008")
def test_fingerprint_distinguishes_the_field_that_holds_a_value() -> None:
    first = fingerprint({"description": "texto", "summary": None})
    swapped = fingerprint({"description": None, "summary": "texto"})

    assert first != swapped
