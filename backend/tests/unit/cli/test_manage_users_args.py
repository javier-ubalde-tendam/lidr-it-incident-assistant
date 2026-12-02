"""CLI `manage_users`: argumentos, entrada de contraseñas y códigos de salida (cli-admin §1).

Pruebas unitarias con un servicio administrativo simulado, sin base de datos. La contraseña nunca
se acepta como argumento y las contraseñas de los tests son ficticias.
"""

import io
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from incident_assistant.auth.admin import UserSummary
from incident_assistant.auth.policy import InvalidUserData
from incident_assistant.cli import manage_users
from incident_assistant.cli.manage_users import main

pytestmark = pytest.mark.req("002:FR-003", "002:FR-048", "MVP-15", "RA-01")

PASSWORD = "clave-ficticia-demo-01"


class FakeAdmin:
    def __init__(self, failure: Exception | None = None) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.failure = failure
        self.users = [
            UserSummary(1, "ana.tecnica", "Ana Técnica", True, datetime(2026, 12, 2, tzinfo=UTC)),
            UserSummary(
                2, "luis.tecnico", "Luis Técnico", False, datetime(2026, 12, 3, tzinfo=UTC)
            ),
        ]

    def _record(self, *call: Any) -> None:
        self.calls.append(call)
        if self.failure is not None:
            raise self.failure

    def create_user(self, username: str, display_name: str, password: str) -> int:
        self._record("create", username, display_name, password)
        return 7

    def set_password(self, username: str, password: str) -> None:
        self._record("set-password", username, password)

    def set_active(self, username: str, *, active: bool) -> None:
        self._record("activate" if active else "deactivate", username)

    def list_users(self) -> list[UserSummary]:
        self._record("list")
        return self.users


def run(argv: list[str], admin: FakeAdmin | None = None) -> tuple[int, FakeAdmin]:
    admin = admin or FakeAdmin()
    deps = SimpleNamespace(user_admin=admin)
    return main(argv, deps), admin  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def no_real_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))


def feed_stdin(monkeypatch: pytest.MonkeyPatch, content: str) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(content))


def test_create_reads_the_password_from_stdin_and_reports_the_new_id(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    feed_stdin(monkeypatch, f"{PASSWORD}\r\n")

    code, admin = run(
        ["create", "--username", "ana.tecnica", "--display-name", "Ana Técnica", "--password-stdin"]
    )

    assert code == 0
    assert capsys.readouterr().out.strip() == "created user id=7"
    assert admin.calls == [("create", "ana.tecnica", "Ana Técnica", PASSWORD)]


def test_create_asks_for_the_password_twice_without_echo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prompts: list[str] = []

    def fake_getpass(prompt: str = "") -> str:
        prompts.append(prompt)
        return PASSWORD

    monkeypatch.setattr(manage_users.getpass, "getpass", fake_getpass)

    code, admin = run(["create", "--username", "ana.tecnica", "--display-name", "Ana"])

    assert code == 0
    assert len(prompts) == 2 and prompts[0] != prompts[1]
    assert admin.calls == [("create", "ana.tecnica", "Ana", PASSWORD)]
    assert PASSWORD not in capsys.readouterr().out


def test_a_mismatched_confirmation_is_a_validation_error_and_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answers = iter([PASSWORD, PASSWORD + "x"])
    monkeypatch.setattr(manage_users.getpass, "getpass", lambda prompt="": next(answers))

    code, admin = run(["create", "--username", "ana.tecnica", "--display-name", "Ana"])

    assert code == 1
    assert admin.calls == []
    assert PASSWORD not in capsys.readouterr().err


def test_an_empty_stdin_is_a_validation_error(capsys: pytest.CaptureFixture[str]) -> None:
    code, admin = run(["set-password", "--username", "ana.tecnica", "--password-stdin"])

    assert code == 1
    assert admin.calls == []
    assert capsys.readouterr().err.strip()


def test_set_password_deactivate_and_activate_report_their_effect(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    feed_stdin(monkeypatch, PASSWORD)
    results = []
    for argv in (
        ["set-password", "--username", "ana.tecnica", "--password-stdin"],
        ["deactivate", "--username", "ana.tecnica"],
        ["activate", "--username", "ana.tecnica"],
    ):
        code, admin = run(argv)
        results.append((code, capsys.readouterr().out.strip(), admin.calls))

    assert results == [
        (0, "password updated", [("set-password", "ana.tecnica", PASSWORD)]),
        (0, "deactivated", [("deactivate", "ana.tecnica")]),
        (0, "activated", [("activate", "ana.tecnica")]),
    ]


def test_list_prints_a_table_without_secrets(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run(["list"])

    output = capsys.readouterr().out
    assert code == 0
    header, *lines = output.strip().splitlines()
    assert header.split() == ["id", "username", "display_name", "is_active", "created_at"]
    assert len(lines) == 2 and "ana.tecnica" in lines[0] and "luis.tecnico" in lines[1]
    assert "scrypt" not in output and "password" not in output.lower()


def test_list_can_print_json(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run(["list", "--format", "json"])

    users = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [list(user) for user in users] == [
        ["id", "username", "display_name", "is_active", "created_at"]
    ] * 2
    assert users[1]["is_active"] is False and users[0]["created_at"].startswith("2026-12-02")


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["borrar", "--username", "ana.tecnica"],
        ["create", "--display-name", "Ana"],
        ["create", "--username", "ana.tecnica"],
        ["deactivate"],
        ["list", "--format", "xml"],
    ],
)
def test_incorrect_usage_returns_2_without_touching_the_service(argv: list[str]) -> None:
    code, admin = run(argv)

    assert code == 2
    assert admin.calls == []


@pytest.mark.parametrize("flag", ["--password", "--pass", "--contrasena"])
def test_the_password_is_never_accepted_as_an_argument_nor_echoed(
    flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, admin = run(
        ["create", "--username", "ana.tecnica", "--display-name", "Ana", flag, PASSWORD]
    )

    assert code == 2
    assert admin.calls == []
    captured = capsys.readouterr()
    assert PASSWORD not in captured.out + captured.err


def test_validation_errors_return_1_with_their_message_and_never_the_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    feed_stdin(monkeypatch, PASSWORD)

    code, _ = run(
        ["create", "--username", "ana.tecnica", "--display-name", "Ana", "--password-stdin"],
        FakeAdmin(InvalidUserData("El usuario ya existe.")),
    )

    captured = capsys.readouterr()
    assert (code, captured.out) == (1, "")
    assert "El usuario ya existe." in captured.err
    assert PASSWORD not in captured.err


def test_an_unavailable_database_returns_3_without_driver_details(
    capsys: pytest.CaptureFixture[str],
) -> None:
    failure = OperationalError("SELECT 1", {}, Exception("password authentication failed"))

    code, _ = run(["list"], FakeAdmin(failure))

    captured = capsys.readouterr()
    assert code == 3
    assert "SELECT" not in captured.err and "authentication" not in captured.err
