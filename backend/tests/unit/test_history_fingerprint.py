"""Huella del historial de un ticket (`analyses.history_fingerprint`; data-model §2.3, FR-012).

SHA-256 de la lista ordenada `(id, content_hash)` de sus entradas: cambia al añadir, quitar,
reordenar o modificar una entrada, y es independiente de los campos de origen del ticket, que
cubre `tickets.source_fingerprint` (001).
"""

import hashlib
import json

import pytest

from incident_assistant.domain.fingerprints import history_fingerprint

pytestmark = pytest.mark.req("002:FR-012", "002:R-05")


def test_the_empty_history_has_a_stable_fingerprint() -> None:
    assert history_fingerprint([]) == hashlib.sha256(b"[]").hexdigest()


def test_the_fingerprint_is_the_sha256_of_the_ordered_id_and_hash_pairs() -> None:
    entries = [(1, "a" * 64), (2, "b" * 64)]

    expected = hashlib.sha256(
        json.dumps([[1, "a" * 64], [2, "b" * 64]], separators=(",", ":")).encode()
    ).hexdigest()
    assert history_fingerprint(entries) == expected
    assert len(history_fingerprint(entries)) == 64


@pytest.mark.parametrize(
    "changed",
    [
        [(1, "a" * 64)],  # entrada eliminada
        [(1, "a" * 64), (2, "b" * 64), (3, "c" * 64)],  # entrada añadida
        [(1, "a" * 64), (2, "d" * 64)],  # contenido modificado
        [(2, "b" * 64), (1, "a" * 64)],  # orden distinto
    ],
)
def test_any_change_in_the_history_changes_the_fingerprint(changed: list[tuple[int, str]]) -> None:
    base = [(1, "a" * 64), (2, "b" * 64)]

    assert history_fingerprint(changed) != history_fingerprint(base)


def test_it_accepts_any_iterable() -> None:
    assert history_fingerprint(iter([(1, "a" * 64)])) == history_fingerprint([(1, "a" * 64)])
