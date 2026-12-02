"""Hashing `scrypt` de contraseñas (R-13, D-05; FR-001). Todas las contraseñas son ficticias."""

import base64
import re

import pytest

from incident_assistant.auth import hashing
from incident_assistant.auth.hashing import ScryptParams, dummy_hash, hash_password, verify_password

pytestmark = pytest.mark.req("002:FR-001", "MVP-15")

PASSWORD = "clave-ficticia-de-prueba-01"
FAST = ScryptParams(n=2**12, r=8, p=1)
APPROVED = ScryptParams(n=2**17, r=8, p=1)
FORMAT = re.compile(r"^scrypt\$(\d+)\$(\d+)\$(\d+)\$([A-Za-z0-9+/=]+)\$([A-Za-z0-9+/=]+)$")
B64_SALT = base64.b64encode(b"x" * 16).decode()
B64_KEY = base64.b64encode(b"y" * 32).decode()


def test_the_hash_is_self_describing_with_a_16_byte_salt_and_a_32_byte_key() -> None:
    stored = hash_password(PASSWORD, FAST)

    match = FORMAT.match(stored)
    assert match is not None
    n, r, p, salt, key = match.groups()
    assert (int(n), int(r), int(p)) == (2**12, 8, 1)
    assert len(base64.b64decode(salt)) == 16
    assert len(base64.b64decode(key)) == 32
    assert PASSWORD not in stored


def test_each_hash_uses_a_new_random_salt() -> None:
    assert hash_password(PASSWORD, FAST) != hash_password(PASSWORD, FAST)


def test_the_right_password_verifies_and_a_wrong_one_does_not() -> None:
    stored = hash_password(PASSWORD, FAST)

    assert verify_password(PASSWORD, stored) is True
    assert verify_password(PASSWORD + "x", stored) is False
    assert verify_password("", stored) is False


def test_non_ascii_passwords_are_supported() -> None:
    stored = hash_password("contraseña-ñandú-€-0001", FAST)

    assert verify_password("contraseña-ñandú-€-0001", stored) is True
    assert verify_password("contrasena-nandu-eur-0001", stored) is False


def test_verification_uses_the_parameters_of_the_hash_itself() -> None:
    older = hash_password(PASSWORD, ScryptParams(n=2**11, r=4, p=2))
    newer = hash_password(PASSWORD, FAST)

    assert verify_password(PASSWORD, older) is True
    assert verify_password(PASSWORD, newer) is True
    assert older.startswith("scrypt$2048$4$2$")


def test_the_approved_parameters_work_with_the_computed_maxmem() -> None:
    assert APPROVED.maxmem == 256 * 1024 * 1024

    stored = hash_password(PASSWORD, APPROVED)

    assert stored.startswith("scrypt$131072$8$1$")
    assert verify_password(PASSWORD, stored) is True


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "texto-plano",
        f"bcrypt$4096$8$1${B64_SALT}${B64_KEY}",
        f"scrypt$4096$8$1$salt-no-base64!${B64_KEY}",
        f"scrypt$4096$8$1${B64_SALT}",
        f"scrypt$cuatro$8$1${B64_SALT}${B64_KEY}",
        f"scrypt$4095$8$1${B64_SALT}${B64_KEY}",
        f"scrypt$1$8$1${B64_SALT}${B64_KEY}",
        f"scrypt$4294967296$8$1${B64_SALT}${B64_KEY}",
        f"scrypt$4096$0$1${B64_SALT}${B64_KEY}",
        f"scrypt$4096$8$999${B64_SALT}${B64_KEY}",
        f"scrypt$4096$8$1$${B64_KEY}",
        f"scrypt$4096$8$1${B64_SALT}$",
    ],
    ids=[
        "empty",
        "plain_text",
        "other_scheme",
        "salt_not_base64",
        "missing_key",
        "n_not_numeric",
        "n_not_power_of_two",
        "n_too_small",
        "n_too_large",
        "r_zero",
        "p_too_large",
        "empty_salt",
        "empty_key",
    ],
)
def test_malformed_or_unsafe_stored_hashes_never_verify_and_never_raise(stored: str) -> None:
    assert verify_password(PASSWORD, stored) is False


def test_hashes_are_never_created_with_parameters_that_could_not_be_verified() -> None:
    for params in (ScryptParams(4095, 8, 1), ScryptParams(2**21, 8, 1), ScryptParams(2**12, 0, 1)):
        with pytest.raises(ValueError, match="scrypt"):
            hash_password(PASSWORD, params)


def test_the_comparison_is_done_in_constant_time(monkeypatch: pytest.MonkeyPatch) -> None:
    stored = hash_password(PASSWORD, FAST)
    calls: list[int] = []
    original = hashing.hmac.compare_digest

    def spy(left: bytes, right: bytes) -> bool:
        calls.append(len(left))
        return original(left, right)

    monkeypatch.setattr(hashing.hmac, "compare_digest", spy)

    assert verify_password(PASSWORD, stored) is True
    assert calls == [32]


def test_the_dummy_hash_has_the_requested_cost_and_never_verifies() -> None:
    stored = dummy_hash(FAST)

    assert FORMAT.match(stored) is not None
    assert stored.startswith("scrypt$4096$8$1$")
    assert verify_password(PASSWORD, stored) is False
    assert verify_password("", stored) is False
