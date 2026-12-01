import pytest

from incident_assistant.protection.pii import (
    is_valid_iban,
    is_valid_national_id,
    mask_pii,
    passes_luhn,
)
from tests.support.builders import FICTITIOUS_PII


@pytest.mark.req("FR-019a")
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12345678Z", True),
        ("12345678z", True),
        ("12345678-Z", True),
        ("00000000T", True),
        ("X1234567L", True),
        ("Y1234567X", True),
        ("Z1234567R", True),
        ("12345678A", False),
        ("X1234567A", False),
        ("1234567Z", False),
        ("123456789", False),
        ("", False),
    ],
)
def test_spanish_national_id_check_letter(value: str, expected: bool) -> None:
    assert is_valid_national_id(value) is expected


@pytest.mark.req("FR-019a")
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("ES91 2100 0418 4502 0005 1332", True),
        ("ES9121000418450200051332", True),
        ("GB82 WEST 1234 5698 7654 32", True),
        ("DE89 3704 0044 0532 0130 00", True),
        ("ES91 2100 0418 4502 0005 1333", False),
        ("ES00 2100 0418 4502 0005 1332", False),
        ("ES91 2100", False),
        ("1291 2100 0418 4502 0005 1332", False),
        ("", False),
    ],
)
def test_iban_mod_97_validator(value: str, expected: bool) -> None:
    assert is_valid_iban(value) is expected


@pytest.mark.req("FR-019a")
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("4111111111111111", True),
        ("4111 1111 1111 1111", True),
        ("5555-5555-5555-4444", True),
        ("378282246310005", True),
        ("4111111111111112", False),
        ("1234567812345678", False),
        ("", False),
        ("abcd", False),
    ],
)
def test_luhn_validator(value: str, expected: bool) -> None:
    assert passes_luhn(value) is expected


@pytest.mark.req("FR-019a")
@pytest.mark.parametrize(
    ("category", "marker"),
    [
        ("email", "[EMAIL]"),
        ("phone", "[PHONE]"),
        ("national_id", "[NATIONAL_ID]"),
        ("iban", "[IBAN]"),
        ("card", "[CARD]"),
    ],
)
def test_each_pii_category_is_replaced_by_its_marker(category: str, marker: str) -> None:
    value = FICTITIOUS_PII[category]

    masked, counts = mask_pii(f"Dato aportado: {value}. Gracias")

    assert masked == f"Dato aportado: {marker}. Gracias"
    assert counts == {category: 1}


@pytest.mark.req("FR-019a")
@pytest.mark.parametrize(
    ("text", "expected", "category"),
    [
        (
            "escribe a Ana.Prueba+it@Example.invalid o a b@c.d.invalid",
            "escribe a [EMAIL] o a [EMAIL]",
            "email",
        ),
        ("llama al +34 600 000 000", "llama al [PHONE]", "phone"),
        ("llama al +34600000000.", "llama al [PHONE].", "phone"),
        ("tel 600000000", "tel [PHONE]", "phone"),
        ("tel 600 000 000", "tel [PHONE]", "phone"),
        ("tel 912-345-678", "tel [PHONE]", "phone"),
        ("tel +44 20 7946 0958", "tel [PHONE]", "phone"),
        ("tel +442079460958", "tel [PHONE]", "phone"),
        ("DNI 12345678Z", "DNI [NATIONAL_ID]", "national_id"),
        ("DNI 12345678-Z.", "DNI [NATIONAL_ID].", "national_id"),
        ("NIE X1234567L", "NIE [NATIONAL_ID]", "national_id"),
        ("IBAN ES9121000418450200051332", "IBAN [IBAN]", "iban"),
        ("IBAN ES91 2100 0418 4502 0005 1332 PARA el pago", "IBAN [IBAN] PARA el pago", "iban"),
        ("IBAN GB82 WEST 1234 5698 7654 32", "IBAN [IBAN]", "iban"),
        ("tarjeta 4111-1111-1111-1111", "tarjeta [CARD]", "card"),
        ("tarjeta 4111111111111111", "tarjeta [CARD]", "card"),
        ("amex 3782 822463 10005", "amex [CARD]", "card"),
    ],
)
def test_supported_formats_are_detected(text: str, expected: str, category: str) -> None:
    masked, counts = mask_pii(text)

    assert masked == expected
    assert sum(counts.values()) == masked.count("[") and set(counts) == {category}


@pytest.mark.req("FR-019a")
@pytest.mark.parametrize(
    "text",
    [
        "Servidor 192.168.1.10 y puerta de enlace 10.0.0.1",
        "IP pública 203.0.113.45 versión 1.2.3.4 build 6.123.45.678",
        "Host srv-mad-01.corp.invalid responde en el puerto 8443",
        r"Revisar C:\Windows\System32\drivers\etc\hosts",
        "Revisar /var/log/syslog y /opt/app/600000000.log",
        "Ticket INC0012345 abierto el 2025-03-01 08:15:00",
        "Referencia 20250301081500 y 12345678901234",
        "DNI inválido 12345678A y NIE inválido X1234567A",
        "IBAN inválido ES91 2100 0418 4502 0005 1333",
        "Tarjeta inválida 4111 1111 1111 1112 y código 1234 5678 1234 5678",
        "Lote 123456789 y pedido 1234-5678",
        "Usuario @ana o ana@ o @example.invalid",
        "Teléfono incompleto +34 600 y 60000000",
        "Ana García Pérez abrió la incidencia",
        "Resumen: 2025-03-01T08:15:00Z",
    ],
)
def test_false_positives_and_unprotected_categories_are_preserved(text: str) -> None:
    masked, counts = mask_pii(text)

    assert masked == text
    assert counts == {}


@pytest.mark.req("FR-019a")
def test_ips_hostnames_and_paths_survive_next_to_detected_pii() -> None:
    text = (
        "ana.prueba@example.invalid accede a srv-01.corp.invalid (10.1.2.3) en /srv/app, 12345678Z"
    )

    masked, counts = mask_pii(text)

    assert masked == "[EMAIL] accede a srv-01.corp.invalid (10.1.2.3) en /srv/app, [NATIONAL_ID]"
    assert counts == {"email": 1, "national_id": 1}


@pytest.mark.req("FR-019a")
def test_occurrences_are_counted_and_markers_are_not_detected_again() -> None:
    text = "a@x.invalid b@y.invalid 600000000 +34 612 345 678"

    once, counts = mask_pii(text)
    twice, second_counts = mask_pii(once)

    assert once == "[EMAIL] [EMAIL] [PHONE] [PHONE]"
    assert counts == {"email": 2, "phone": 2}
    assert twice == once
    assert second_counts == {}


@pytest.mark.req("FR-019a", "FR-020")
def test_counts_do_not_contain_the_detected_values() -> None:
    text = " ".join(FICTITIOUS_PII.values())

    masked, counts = mask_pii(text)

    assert set(counts) == set(FICTITIOUS_PII)
    assert not any(value in masked for value in FICTITIOUS_PII.values())
    assert not any(value in repr(counts) for value in FICTITIOUS_PII.values())
