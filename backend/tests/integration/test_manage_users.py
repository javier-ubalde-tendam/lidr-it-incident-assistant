"""CLI `manage_users` sobre PostgreSQL real (cli-admin §1; FR-001, FR-003, FR-048; MVP-15).

Las contraseñas y los usuarios son ficticios. Los usuarios que solo necesitan iniciar sesión se
siembran con coste reducido; los que crea la CLI usan los parámetros `scrypt` configurados.
"""

import io
import json
import logging

import pytest
from sqlalchemy import Engine

from incident_assistant.auth.service import InvalidCredentials, NotAuthenticated
from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.cli.manage_users import main
from incident_assistant.config import Settings
from tests.support.auth import (
    DEFAULT_PASSWORD,
    DEFAULT_USERNAME,
    create_user,
    rendered_logs,
)
from tests.support.importing import rows, scalar

pytestmark = pytest.mark.req("002:FR-001", "002:FR-003", "002:FR-048", "MVP-15", "RA-01")

NEW_PASSWORD = "otra-clave-ficticia-02"


def run(
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    *argv: str,
    stdin: str = "",
) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    return main(list(argv), deps)


def create_with_cli(
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    username: str = DEFAULT_USERNAME,
    password: str = DEFAULT_PASSWORD,
) -> int:
    return run(
        deps,
        monkeypatch,
        "create",
        "--username",
        username,
        "--display-name",
        "Ana Técnica",
        "--password-stdin",
        stdin=f"{password}\n",
    )


def test_create_stores_an_active_user_with_the_configured_scrypt_cost(
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    db_engine: Engine,
) -> None:
    assert create_with_cli(deps, monkeypatch) == 0

    assert capsys.readouterr().out.strip() == "created user id=1"
    (user,) = rows(db_engine, "SELECT * FROM users")
    assert (user["username"], user["display_name"], user["is_active"]) == (
        DEFAULT_USERNAME,
        "Ana Técnica",
        True,
    )
    assert user["password_hash"].startswith("scrypt$131072$8$1$")
    assert DEFAULT_PASSWORD not in user["password_hash"]
    assert deps.auth_service.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).user.id == 1


def test_a_duplicate_or_invalid_user_is_a_validation_error_that_stores_nothing(
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    db_engine: Engine,
) -> None:
    create_user(deps)

    duplicate = create_with_cli(deps, monkeypatch)
    bad_username = create_with_cli(deps, monkeypatch, username="Ana Técnica")
    short_password = create_with_cli(deps, monkeypatch, username="luis.tecnico", password="corta")

    assert (duplicate, bad_username, short_password) == (1, 1, 1)
    captured = capsys.readouterr()
    assert "corta" not in captured.err and DEFAULT_PASSWORD not in captured.err
    assert scalar(db_engine, "SELECT count(*) FROM users") == 1


def test_set_password_replaces_the_hash_and_revokes_every_session(
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    db_engine: Engine,
) -> None:
    create_user(deps)
    tokens = [
        deps.auth_service.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token for _ in range(2)
    ]
    capsys.readouterr()

    code = run(
        deps,
        monkeypatch,
        "set-password",
        "--username",
        DEFAULT_USERNAME,
        "--password-stdin",
        stdin=NEW_PASSWORD,
    )

    assert code == 0 and capsys.readouterr().out.strip() == "password updated"
    for token in tokens:
        with pytest.raises(NotAuthenticated):
            deps.auth_service.authenticate(token)
    with pytest.raises(InvalidCredentials):
        deps.auth_service.login(DEFAULT_USERNAME, DEFAULT_PASSWORD)
    assert deps.auth_service.login(DEFAULT_USERNAME, NEW_PASSWORD).user.username == DEFAULT_USERNAME
    stored = scalar(db_engine, "SELECT password_hash FROM users")
    assert stored.startswith("scrypt$131072$8$1$")


def test_deactivate_revokes_sessions_and_blocks_login_until_activated(
    deps: AppDependencies, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_user(deps)
    token = deps.auth_service.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token
    capsys.readouterr()

    assert run(deps, monkeypatch, "deactivate", "--username", DEFAULT_USERNAME) == 0
    assert capsys.readouterr().out.strip() == "deactivated"
    with pytest.raises(NotAuthenticated):
        deps.auth_service.authenticate(token)
    with pytest.raises(InvalidCredentials):
        deps.auth_service.login(DEFAULT_USERNAME, DEFAULT_PASSWORD)

    assert run(deps, monkeypatch, "activate", "--username", DEFAULT_USERNAME) == 0
    assert capsys.readouterr().out.strip() == "activated"
    with pytest.raises(NotAuthenticated):
        deps.auth_service.authenticate(token)
    assert deps.auth_service.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).user.username


def test_deactivating_twice_keeps_the_original_deactivation_instant(
    deps: AppDependencies, monkeypatch: pytest.MonkeyPatch, db_engine: Engine
) -> None:
    create_user(deps)

    run(deps, monkeypatch, "deactivate", "--username", DEFAULT_USERNAME)
    first = scalar(db_engine, "SELECT deactivated_at FROM users")
    code = run(deps, monkeypatch, "deactivate", "--username", DEFAULT_USERNAME)

    assert code == 0
    assert scalar(db_engine, "SELECT deactivated_at FROM users") == first


@pytest.mark.parametrize("command", ["set-password", "deactivate", "activate"])
def test_operating_on_an_unknown_user_is_a_validation_error(
    command: str,
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    argv = [command, "--username", "nadie.registrado"]
    if command == "set-password":
        argv.append("--password-stdin")

    code = run(deps, monkeypatch, *argv, stdin=NEW_PASSWORD)

    assert code == 1
    assert capsys.readouterr().err.strip()


def test_list_shows_every_user_and_never_the_hash(
    deps: AppDependencies, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    create_user(deps)
    create_user(deps, "luis.tecnico", display_name="Luis Técnico", active=False)
    capsys.readouterr()

    assert run(deps, monkeypatch, "list") == 0
    table = capsys.readouterr().out
    assert run(deps, monkeypatch, "list", "--format", "json") == 0
    listed = json.loads(capsys.readouterr().out)

    assert [user["username"] for user in listed] == [DEFAULT_USERNAME, "luis.tecnico"]
    assert [user["is_active"] for user in listed] == [True, False]
    assert "ana.tecnica" in table and "luis.tecnico" in table
    for output in (table, json.dumps(listed)):
        assert "scrypt" not in output and DEFAULT_PASSWORD not in output


def test_logs_never_contain_passwords_or_hashes(
    deps: AppDependencies,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    db_engine: Engine,
) -> None:
    caplog.set_level(logging.DEBUG)

    create_with_cli(deps, monkeypatch)
    run(
        deps,
        monkeypatch,
        "set-password",
        "--username",
        DEFAULT_USERNAME,
        "--password-stdin",
        stdin=NEW_PASSWORD,
    )

    stored = scalar(db_engine, "SELECT password_hash FROM users")
    output = rendered_logs(caplog.records) + caplog.text
    assert [v for v in (DEFAULT_PASSWORD, NEW_PASSWORD, stored, "scrypt$") if v in output] == []


def test_an_unavailable_database_returns_exit_code_3(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(  # type: ignore[call-arg]
        database_url="postgresql+psycopg://usuario:clave@127.0.0.1:1/inexistente",
        embedding_provider="none",
    )
    deps = build_dependencies(settings)
    try:
        code = run(deps, monkeypatch, "list")
    finally:
        deps.close()

    assert code == 3
    assert "clave" not in capsys.readouterr().err
