import pytest

from incident_assistant.protection.secrets import mask_secrets
from tests.support.builders import FICTITIOUS_SECRETS

# Valores ficticios construidos por partes para no dejar literales con forma de credencial real.
AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"
GITHUB_TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
GITHUB_PAT = "github_pat_" + "11ABCDEFG0abcdefghij_klmnopqrstuvwxyz0123456789"
SLACK_TOKEN = "xoxb-" + "0000000000-ficticio-0000"
OPENAI_KEY = "sk-" + "ficticia0000000000000000"

CATEGORY_CASES = [
    ("password", "contraseña: Hunter2-ficticia-0001", "contraseña: [SECRET:password]"),
    ("password", "password=hunter2", "password=[SECRET:password]"),
    ("password", 'PWD = "mi clave ficticia"', "PWD = [SECRET:password]"),
    ("password", "El passwd: abc123.", "El passwd: [SECRET:password]."),
    ("password", "clave: Ab12-ficticia", "clave: [SECRET:password]"),
    ("password", '{"password": "Hunter2!"}', '{"password": [SECRET:password]}'),
    ("api_key", "api_key=sk-ficticia-0000000000000000000000", "api_key=[SECRET:api_key]"),
    ("api_key", "X-Api-Key: abc123def456", "X-Api-Key: [SECRET:api_key]"),
    ("api_key", "token=abcd1234efgh", "token=[SECRET:api_key]"),
    ("api_key", "access_token: ab-12-cd-34", "access_token: [SECRET:api_key]"),
    ("api_key", "client_secret = a1b2c3d4e5", "client_secret = [SECRET:api_key]"),
    ("api_key", f"usa {AWS_KEY} para S3", "usa [SECRET:api_key] para S3"),
    ("api_key", f"export GH={GITHUB_TOKEN}", "export GH=[SECRET:api_key]"),
    ("api_key", f"{GITHUB_PAT}", "[SECRET:api_key]"),
    ("api_key", f"slack {SLACK_TOKEN}", "slack [SECRET:api_key]"),
    ("api_key", f"clave OpenAI {OPENAI_KEY}.", "clave OpenAI [SECRET:api_key]."),
    (
        "bearer_token",
        "Authorization: Bearer ficticio.token.0000000000000000",
        "Authorization: Bearer [SECRET:bearer_token]",
    ),
    (
        "bearer_token",
        "authorization: bearer a1b2c3d4e5f6",
        "authorization: bearer [SECRET:bearer_token]",
    ),
    ("jwt", FICTITIOUS_SECRETS["jwt"], "[SECRET:jwt]"),
    (
        "jwt",
        f"Authorization: Bearer {FICTITIOUS_SECRETS['jwt']}",
        "Authorization: Bearer [SECRET:jwt]",
    ),
    ("private_key", FICTITIOUS_SECRETS["private_key"], "[SECRET:private_key]"),
    (
        "private_key",
        "antes\n-----BEGIN RSA PRIVATE KEY-----\nAAAA\nBBBB\n-----END RSA PRIVATE KEY-----\nfin",
        "antes\n[SECRET:private_key]\nfin",
    ),
    (
        "connection_string",
        FICTITIOUS_SECRETS["connection_string"],
        "postgresql://[SECRET:connection_string]@host.invalid:5432/base",
    ),
    (
        "connection_string",
        "Server=db.invalid;User Id=sa;Password=Ficticia123;Encrypt=true",
        "Server=db.invalid;User Id=sa;Password=[SECRET:connection_string];Encrypt=true",
    ),
    (
        "connection_string",
        "Password=Ficticia123;Server=db.invalid",
        "Password=[SECRET:connection_string];Server=db.invalid",
    ),
    (
        "connection_string",
        "DefaultEndpointsProtocol=https;AccountName=cuenta;AccountKey=ZmljdGljaW8rLz0=;"
        "EndpointSuffix=core.windows.net",
        "DefaultEndpointsProtocol=https;AccountName=cuenta;AccountKey=[SECRET:connection_string];"
        "EndpointSuffix=core.windows.net",
    ),
    (
        "connection_string",
        "mongodb+srv://admin:Ficticia123@cluster.invalid/test",
        "mongodb+srv://[SECRET:connection_string]@cluster.invalid/test",
    ),
]

NEGATIVE_CASES = [
    "clave: reiniciar",
    "La clave de registro está dañada; clave: reinstalar el cliente",
    "La contraseña ha caducado y hay que restablecerla",
    "password reset solicitado por el usuario",
    "Revisar la política de passwords del dominio",
    "token: caducado",
    "secret: reiniciar",
    "api_key: pendiente",
    "Authorization: Bearer",
    "bearer authentication habilitada",
    "El risk-assessment-procedure-2025 está publicado",
    "Ejecutar task-scheduler-cleanup-job-001",
    "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----",
    "http://host.invalid:8080/inicio",
    "https://intranet.invalid/ruta?usuario=ana",
    "Contacta con soporte: ana.prueba@example.invalid",
    "Server=db.invalid;Database=app;Encrypt=true",
    "eyJ no es un JWT",
    "Incidencia INC0012345 resuelta el 2025-03-01 08:15:00",
]


@pytest.mark.req("FR-019")
@pytest.mark.parametrize(("category", "text", "expected"), CATEGORY_CASES)
def test_secrets_are_masked_with_a_category_marker(category: str, text: str, expected: str) -> None:
    masked, counts = mask_secrets(text)

    assert masked == expected
    assert counts == {category: 1}


@pytest.mark.req("FR-019")
@pytest.mark.parametrize("secret", list(FICTITIOUS_SECRETS.values()))
def test_builder_secrets_do_not_survive_masking(secret: str) -> None:
    masked, counts = mask_secrets(f"Datos del usuario: {secret}\nFin.")

    assert secret not in masked
    assert masked.startswith("Datos del usuario: ")
    assert masked.endswith("\nFin.")
    assert "[SECRET:" in masked
    assert sum(counts.values()) == 1


@pytest.mark.req("FR-019", "FR-020")
@pytest.mark.parametrize("text", NEGATIVE_CASES)
def test_text_without_real_secrets_is_left_untouched(text: str) -> None:
    masked, counts = mask_secrets(text)

    assert masked == text
    assert counts == {}


@pytest.mark.req("FR-019")
def test_standalone_password_assignment_is_a_password_not_a_connection_string() -> None:
    masked, counts = mask_secrets("Password=Ficticia123 sin contexto de cadena de conexión")

    assert masked == "Password=[SECRET:password] sin contexto de cadena de conexión"
    assert counts == {"password": 1}


@pytest.mark.req("FR-019")
def test_occurrences_are_counted_per_category() -> None:
    text = "password=uno1 y luego pwd: dos2\ntoken=abc12345\nBearer abcdef123456"

    masked, counts = mask_secrets(text)

    assert counts == {"bearer_token": 1, "password": 2, "api_key": 1}
    for value in ("uno1", "dos2", "abc12345", "abcdef123456"):
        assert value not in masked


@pytest.mark.req("FR-019", "FR-020")
@pytest.mark.parametrize("text", [case[1] for case in CATEGORY_CASES])
def test_masking_is_deterministic_and_idempotent(text: str) -> None:
    once, _ = mask_secrets(text)
    twice, second_counts = mask_secrets(once)

    assert mask_secrets(text) == mask_secrets(text)
    assert twice == once
    assert second_counts == {}


@pytest.mark.req("FR-019", "FR-020")
def test_counts_never_contain_the_detected_values() -> None:
    text = "\n".join(FICTITIOUS_SECRETS.values())

    _, counts = mask_secrets(text)

    assert set(counts) <= {
        "password",
        "api_key",
        "bearer_token",
        "jwt",
        "private_key",
        "connection_string",
    }
    assert all(isinstance(occurrences, int) for occurrences in counts.values())
    assert not any(value in repr(counts) for value in FICTITIOUS_SECRETS.values())


@pytest.mark.req("FR-019")
def test_unquoted_value_keeps_surrounding_text_and_stops_at_punctuation() -> None:
    masked, _ = mask_secrets("Pass (password=abc123), luego sigue; token: x9y8z7w6.")

    assert masked == "Pass (password=[SECRET:password]), luego sigue; token: [SECRET:api_key]."
