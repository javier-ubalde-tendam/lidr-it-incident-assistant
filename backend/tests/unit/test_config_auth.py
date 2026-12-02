import pytest
from pydantic import ValidationError

from incident_assistant.config import Settings

DB_URL = "postgresql+psycopg://incidents:S3cretPwd@db:5432/incidents"
AUTH_ENV_VARS = (
    "AUTH_SESSION_TTL_MINUTES",
    "AUTH_SCRYPT_N",
    "AUTH_SCRYPT_R",
    "AUTH_SCRYPT_P",
    "API_HOST_PORT",
)

pytestmark = pytest.mark.req("002:FR-001")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in AUTH_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", DB_URL)


def load() -> Settings:
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_defaults_match_the_contract() -> None:
    settings = load()

    assert settings.auth_session_ttl_minutes == 480
    assert (settings.auth_scrypt_n, settings.auth_scrypt_r, settings.auth_scrypt_p) == (
        131072,
        8,
        1,
    )
    assert settings.api_host_port == 8000


def test_values_are_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_SESSION_TTL_MINUTES", "60")
    monkeypatch.setenv("AUTH_SCRYPT_N", "262144")
    monkeypatch.setenv("AUTH_SCRYPT_R", "16")
    monkeypatch.setenv("AUTH_SCRYPT_P", "2")
    monkeypatch.setenv("API_HOST_PORT", "18000")

    settings = load()

    assert settings.auth_session_ttl_minutes == 60
    assert (settings.auth_scrypt_n, settings.auth_scrypt_r, settings.auth_scrypt_p) == (
        262144,
        16,
        2,
    )
    assert settings.api_host_port == 18000


def test_empty_values_fall_back_to_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in AUTH_ENV_VARS:
        monkeypatch.setenv(name, "")

    assert load().auth_scrypt_n == 131072


@pytest.mark.parametrize("n", [2**16, 2**17 + 1, 3 * 2**17, 0, -(2**17)])
def test_scrypt_n_must_be_a_power_of_two_of_at_least_2_to_the_17(
    monkeypatch: pytest.MonkeyPatch, n: int
) -> None:
    monkeypatch.setenv("AUTH_SCRYPT_N", str(n))

    with pytest.raises(ValidationError) as failure:
        load()

    assert "AUTH_SCRYPT_N" in str(failure.value)


@pytest.mark.parametrize(
    "name", ["AUTH_SESSION_TTL_MINUTES", "AUTH_SCRYPT_R", "AUTH_SCRYPT_P", "API_HOST_PORT"]
)
@pytest.mark.parametrize("value", ["0", "-1"])
def test_other_values_must_be_positive(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        load()


def test_the_api_port_must_be_a_valid_tcp_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_HOST_PORT", "65536")

    with pytest.raises(ValidationError):
        load()


def test_validation_errors_never_echo_the_received_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_SESSION_TTL_MINUTES", "valor-secreto-8431")

    with pytest.raises(ValidationError) as failure:
        load()

    assert "valor-secreto-8431" not in str(failure.value)
