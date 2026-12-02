"""`AuthService` sobre PostgreSQL real (R-13, D-05; FR-001, FR-002; data-model §2.2 y §6.4)."""

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine

from incident_assistant.auth import service as auth_module
from incident_assistant.auth.hashing import dummy_hash
from incident_assistant.auth.service import (
    AuthenticatedUser,
    AuthService,
    InvalidCredentials,
    NotAuthenticated,
)
from incident_assistant.bootstrap import AppDependencies
from tests.support.auth import (
    DEFAULT_DISPLAY_NAME,
    DEFAULT_PASSWORD,
    DEFAULT_USERNAME,
    FAST_SCRYPT,
    create_user,
    rendered_logs,
    set_user_active,
)
from tests.support.importing import rows

pytestmark = pytest.mark.req("002:FR-001", "002:FR-002", "MVP-15")

TTL = timedelta(minutes=480)


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def auth(deps: AppDependencies, clock: Clock) -> AuthService:
    return AuthService(
        deps.session_factory, session_ttl=TTL, scrypt_params=FAST_SCRYPT, clock=clock
    )


def stored_sessions(engine: Engine) -> list[dict[str, Any]]:
    return rows(engine, "SELECT * FROM user_sessions ORDER BY id")


def test_a_valid_login_returns_an_opaque_token_the_identity_and_a_fixed_expiry(
    deps: AppDependencies, auth: AuthService, clock: Clock
) -> None:
    user_id = create_user(deps)

    result = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD)

    assert result.user == AuthenticatedUser(user_id, DEFAULT_USERNAME, DEFAULT_DISPLAY_NAME)
    assert len(result.access_token) >= 43
    assert result.expires_at == clock.now + TTL
    assert auth.authenticate(result.access_token) == result.user


def test_only_the_sha256_of_the_token_and_the_hash_of_the_password_are_persisted(
    deps: AppDependencies, auth: AuthService, db_engine: Engine
) -> None:
    create_user(deps)

    token = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token

    (session,) = stored_sessions(db_engine)
    assert session["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    stored = rows(db_engine, "SELECT to_jsonb(t)::text AS content FROM user_sessions t")
    users = rows(db_engine, "SELECT to_jsonb(t)::text AS content FROM users t")
    for row in stored + users:
        assert token not in row["content"]
        assert DEFAULT_PASSWORD not in row["content"]
    assert users[0]["content"].count("scrypt$4096$8$1$") == 1


def test_each_login_creates_an_independent_session_with_a_different_token(
    deps: AppDependencies, auth: AuthService, db_engine: Engine
) -> None:
    create_user(deps)

    first = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token
    second = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token

    assert first != second
    assert len(stored_sessions(db_engine)) == 2
    assert auth.authenticate(first).username == auth.authenticate(second).username


def test_wrong_password_and_unknown_user_fail_with_the_same_generic_error(
    deps: AppDependencies, auth: AuthService
) -> None:
    create_user(deps)

    with pytest.raises(InvalidCredentials) as wrong_password:
        auth.login(DEFAULT_USERNAME, "otra-clave-ficticia-99")
    with pytest.raises(InvalidCredentials) as unknown_user:
        auth.login("nadie.registrado", DEFAULT_PASSWORD)

    assert type(wrong_password.value) is type(unknown_user.value)
    assert str(wrong_password.value) == str(unknown_user.value)
    assert DEFAULT_USERNAME not in str(wrong_password.value)


def test_an_unknown_user_still_pays_the_cost_of_a_dummy_hash_verification(
    deps: AppDependencies, auth: AuthService, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_user(deps)
    verified: list[str] = []
    original = auth_module.verify_password

    def spy(password: str, stored: str) -> bool:
        verified.append(stored)
        return original(password, stored)

    monkeypatch.setattr(auth_module, "verify_password", spy)

    with pytest.raises(InvalidCredentials):
        auth.login("nadie.registrado", DEFAULT_PASSWORD)

    assert verified == [dummy_hash(FAST_SCRYPT)]


def test_a_deactivated_user_cannot_log_in(deps: AppDependencies, auth: AuthService) -> None:
    create_user(deps, active=False)

    with pytest.raises(InvalidCredentials):
        auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD)


def test_failed_logins_create_no_session(
    deps: AppDependencies, auth: AuthService, db_engine: Engine
) -> None:
    create_user(deps)

    with pytest.raises(InvalidCredentials):
        auth.login(DEFAULT_USERNAME, "otra-clave-ficticia-99")

    assert stored_sessions(db_engine) == []


@pytest.mark.parametrize("token", ["", "token-inexistente", "x" * 500])
def test_unknown_tokens_are_not_authenticated(auth: AuthService, token: str) -> None:
    with pytest.raises(NotAuthenticated):
        auth.authenticate(token)


def test_an_expired_session_is_rejected_from_the_exact_expiry_instant(
    deps: AppDependencies, auth: AuthService, clock: Clock
) -> None:
    create_user(deps)
    token = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token

    clock.advance(TTL - timedelta(seconds=1))
    assert auth.authenticate(token).username == DEFAULT_USERNAME
    clock.advance(timedelta(seconds=1))
    with pytest.raises(NotAuthenticated):
        auth.authenticate(token)


def test_logout_revokes_only_the_current_session_and_is_idempotent(
    deps: AppDependencies, auth: AuthService, db_engine: Engine
) -> None:
    create_user(deps)
    closed = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token
    open_ = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token

    auth.logout(closed)
    auth.logout(closed)
    auth.logout("token-inexistente")

    with pytest.raises(NotAuthenticated):
        auth.authenticate(closed)
    assert auth.authenticate(open_).username == DEFAULT_USERNAME
    revoked = [row["revoked_at"] is not None for row in stored_sessions(db_engine)]
    assert revoked == [True, False]


def test_a_user_deactivated_with_an_open_session_is_rejected_on_the_next_operation(
    deps: AppDependencies, auth: AuthService
) -> None:
    create_user(deps)
    token = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token

    set_user_active(deps, DEFAULT_USERNAME, active=False)
    with pytest.raises(NotAuthenticated):
        auth.authenticate(token)

    set_user_active(deps, DEFAULT_USERNAME, active=True)
    assert auth.authenticate(token).username == DEFAULT_USERNAME


def test_revoking_all_sessions_only_affects_that_user_and_counts_new_revocations(
    deps: AppDependencies, auth: AuthService
) -> None:
    ana = create_user(deps)
    create_user(deps, "luis.tecnico", display_name="Luis Técnico")
    ana_tokens = [auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token for _ in range(2)]
    luis_token = auth.login("luis.tecnico", DEFAULT_PASSWORD).access_token
    auth.logout(ana_tokens[0])

    assert auth.revoke_all_sessions(ana) == 1
    assert auth.revoke_all_sessions(ana) == 0

    for token in ana_tokens:
        with pytest.raises(NotAuthenticated):
            auth.authenticate(token)
    assert auth.authenticate(luis_token).username == "luis.tecnico"


def test_logs_never_contain_credentials_tokens_or_hashes(
    deps: AppDependencies,
    auth: AuthService,
    db_engine: Engine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    create_user(deps)
    caplog.set_level(logging.DEBUG)

    token = auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD).access_token
    with pytest.raises(InvalidCredentials):
        auth.login(DEFAULT_USERNAME, "otra-clave-ficticia-99")
    auth.authenticate(token)
    auth.logout(token)

    stored_hash = rows(db_engine, "SELECT password_hash FROM users")[0]["password_hash"]
    output = rendered_logs(caplog.records) + caplog.text
    forbidden = [
        DEFAULT_PASSWORD,
        "otra-clave-ficticia-99",
        token,
        stored_hash,
        hashlib.sha256(token.encode()).hexdigest(),
    ]
    assert [value for value in forbidden if value in output] == []


def test_session_tables_are_consistent_with_the_data_model(
    deps: AppDependencies, auth: AuthService, db_engine: Engine, clock: Clock
) -> None:
    user_id = create_user(deps)

    auth.login(DEFAULT_USERNAME, DEFAULT_PASSWORD)

    (session,) = stored_sessions(db_engine)
    assert session["user_id"] == user_id
    assert session["expires_at"] - session["created_at"] == TTL
    assert session["revoked_at"] is None
    # la sesión usa el reloj inyectado, no el de la base de datos
    assert abs(session["created_at"] - clock.now) < timedelta(seconds=1)
