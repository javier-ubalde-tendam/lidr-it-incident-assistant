"""`AuthService`: login, sesiones opacas y autenticación por petición (R-13, D-05; FR-001, FR-002).

El token (`secrets.token_urlsafe(32)`) solo se entrega al cliente; en la base de datos se guarda su
SHA-256. Una sesión es válida mientras no esté revocada ni caducada y el usuario siga activo, de
modo que un usuario desactivado con la sesión abierta es rechazado en la siguiente operación. Los
errores son genéricos: no distinguen usuario inexistente, desactivado o contraseña incorrecta.
"""

import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.auth.hashing import ScryptParams, dummy_hash, verify_password
from incident_assistant.auth.repository import SessionRepository, UserRepository
from incident_assistant.db.models.users import User

TOKEN_BYTES = 32


class InvalidCredentials(Exception):
    """Credenciales de login incorrectas (mensaje genérico, sin indicar qué dato falla)."""

    def __init__(self) -> None:
        super().__init__("Credenciales no válidas.")


class NotAuthenticated(Exception):
    """Sesión ausente, inválida, caducada, revocada o de un usuario desactivado."""

    def __init__(self) -> None:
        super().__init__("Debes identificarte para continuar.")


@dataclass(frozen=True)
class AuthenticatedUser:
    id: int
    username: str
    display_name: str


@dataclass(frozen=True)
class LoginResult:
    access_token: str
    expires_at: datetime
    user: AuthenticatedUser


def utc_now() -> datetime:
    return datetime.now(UTC)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _identity(user: User) -> AuthenticatedUser:
    return AuthenticatedUser(user.id, user.username, user.display_name)


class AuthService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        session_ttl: timedelta,
        scrypt_params: ScryptParams,
        users: UserRepository | None = None,
        sessions: SessionRepository | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._session_factory = session_factory
        self._session_ttl = session_ttl
        self._dummy_hash = dummy_hash(scrypt_params)
        self._users = users or UserRepository()
        self._sessions = sessions or SessionRepository()
        self._clock = clock

    def login(self, username: str, password: str) -> LoginResult:
        with self._session_factory() as session:
            found = self._users.by_username(session, username)
            user = _identity(found) if found is not None and found.is_active else None
            stored = found.password_hash if found is not None else self._dummy_hash
        # La verificación (≈ 128 MiB y cientos de ms) se hace sin conexión ni transacción abiertas.
        verified = verify_password(password, stored)
        if user is None or not verified:
            raise InvalidCredentials
        token = secrets.token_urlsafe(TOKEN_BYTES)
        now = self._clock()
        expires_at = now + self._session_ttl
        with self._session_factory.begin() as session:
            self._sessions.add(
                session,
                user_id=user.id,
                token_hash=token_hash(token),
                created_at=now,
                expires_at=expires_at,
            )
        return LoginResult(token, expires_at, user)

    def authenticate(self, token: str) -> AuthenticatedUser:
        with self._session_factory() as session:
            user = self._sessions.active_user(session, token_hash(token), self._clock())
            if user is None:
                raise NotAuthenticated
            return _identity(user)

    def logout(self, token: str) -> None:
        with self._session_factory.begin() as session:
            self._sessions.revoke(session, token_hash(token), self._clock())

    def revoke_all_sessions(self, user_id: int) -> int:
        with self._session_factory.begin() as session:
            return self._sessions.revoke_all(session, user_id, self._clock())
