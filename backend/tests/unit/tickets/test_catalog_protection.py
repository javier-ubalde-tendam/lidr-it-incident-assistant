"""Valores de catálogo sensibles: se retiran, nunca se sustituyen por su versión enmascarada.

El catálogo llega al modelo por tres vías (contexto CAG, `get_catalog` y el `enum` del esquema de
salida) y se usa en la validación. Un valor cuya protección lo modifica (secreto o dato personal en
una categoría, prioridad o equipo) no puede transmitirse y su versión enmascarada tampoco puede
sustituirlo: haría la etiqueta ambigua o inexistente. Comportamiento seguro y sin alias: el valor se
retira de todas las vías a la vez y se cuenta en `withheld_values`.
"""

import pytest

from incident_assistant.protection.protector import DataProtector
from incident_assistant.tickets.catalog import (
    Catalog,
    CatalogEntry,
    _fingerprint,
    without_sensitive_values,
)
from tests.support.builders import FICTITIOUS_PII, FICTITIOUS_SECRETS

pytestmark = pytest.mark.req("002:FR-018", "002:FR-027", "SC-010", "002:R-11", "002:R-12")

SENSITIVE = [
    FICTITIOUS_SECRETS["api_key"],
    FICTITIOUS_SECRETS["password"],
    f"Soporte {FICTITIOUS_PII['email']}",
    FICTITIOUS_PII["phone"],
    FICTITIOUS_PII["national_id"],
]


def entries(*values: str) -> list[CatalogEntry]:
    return [CatalogEntry(value, index + 1) for index, value in enumerate(values)]


def catalog(
    categories: tuple[str, ...] = ("Red",),
    priorities: tuple[str, ...] = ("2 - High",),
    teams: tuple[str, ...] = ("Network Support",),
) -> Catalog:
    c, p, t = entries(*categories), entries(*priorities), entries(*teams)
    return Catalog(c, p, t, _fingerprint(c, p, t))


def test_a_catalog_without_sensitive_values_is_returned_unchanged() -> None:
    original = catalog(("Red", "Software"), ("1 - Critical", "2 - High"), ("Service Desk",))

    assert without_sensitive_values(original) is original
    assert original.withheld_values == 0


@pytest.mark.parametrize("value", SENSITIVE)
def test_a_sensitive_value_is_withheld_in_every_dimension_never_masked(value: str) -> None:
    original = catalog(("Red", value), ("2 - High", value), ("Network Support", value))

    safe = without_sensitive_values(original)

    assert [e.value for e in safe.categories] == ["Red"]
    assert [e.value for e in safe.priorities] == ["2 - High"]
    assert [e.value for e in safe.teams] == ["Network Support"]
    assert safe.withheld_values == 3
    everything = [e.value for e in (*safe.categories, *safe.priorities, *safe.teams)]
    assert all("[SECRET" not in v and "[EMAIL]" not in v and "[PHONE]" not in v for v in everything)
    assert DataProtector().anonymize_for_external(value).text not in everything


def test_the_remaining_values_keep_their_counts_and_order() -> None:
    original = catalog(("A", SENSITIVE[0], "B", "C"))

    safe = without_sensitive_values(original)

    assert [(e.value, e.ticket_count) for e in safe.categories] == [("A", 1), ("B", 3), ("C", 4)]


def test_the_fingerprint_follows_the_values_actually_used() -> None:
    original = catalog(teams=("Network Support", SENSITIVE[0]))

    safe = without_sensitive_values(original)

    assert safe.sha256 != original.sha256
    assert safe.sha256 == catalog(teams=("Network Support",)).sha256


def test_the_filter_is_idempotent_so_every_consumer_sees_the_same_catalog() -> None:
    once = without_sensitive_values(catalog(teams=("Network Support", SENSITIVE[2])))

    twice = without_sensitive_values(once)

    assert twice is once
    assert twice.withheld_values == 1


def test_a_dimension_made_only_of_sensitive_values_becomes_empty() -> None:
    safe = without_sensitive_values(catalog(teams=(SENSITIVE[0], SENSITIVE[3])))

    assert safe.teams == []
    assert safe.withheld_values == 2
    assert [e.value for e in safe.categories] == ["Red"]
