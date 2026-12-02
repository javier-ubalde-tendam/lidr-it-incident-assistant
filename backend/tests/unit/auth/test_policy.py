"""Política de credenciales de los usuarios de demostración (data-model §5; cli-admin §1)."""

import pytest

from incident_assistant.auth.policy import (
    InvalidUserData,
    validate_display_name,
    validate_password,
    validate_username,
)

pytestmark = pytest.mark.req("002:FR-001", "002:FR-003", "MVP-15")


@pytest.mark.parametrize("username", ["ana.tecnica", "abc", "a-b_c.9", "x" * 64])
def test_valid_usernames_are_accepted(username: str) -> None:
    assert validate_username(username) == username


@pytest.mark.parametrize(
    "username", ["", "ab", "x" * 65, "Ana.Tecnica", "ana tecnica", "ana@dominio", "añ.tecnica"]
)
def test_invalid_usernames_are_rejected_without_echoing_them(username: str) -> None:
    with pytest.raises(InvalidUserData) as error:
        validate_username(username)

    assert username not in str(error.value) or username == ""


def test_passwords_need_at_least_12_characters_and_at_most_256() -> None:
    assert validate_password("a" * 12) == "a" * 12
    assert validate_password("ñ" * 256) == "ñ" * 256
    for password in ("", "a" * 11, "a" * 257):
        with pytest.raises(InvalidUserData) as error:
            validate_password(password)
        assert password not in str(error.value) or password == ""


def test_the_display_name_cannot_be_blank_or_longer_than_128_characters() -> None:
    assert validate_display_name("Ana Técnica") == "Ana Técnica"
    assert validate_display_name("  Ana  ") == "Ana"
    for name in ("", "   ", "x" * 129):
        with pytest.raises(InvalidUserData):
            validate_display_name(name)
