"""Operaciones administrativas sobre usuarios de demostración (cli-admin.md §1; FR-003).

Solo las usa la CLI `manage_users`: no hay endpoints ni herramientas de agente para gestionar
usuarios. Cambiar la contraseña o desactivar a un usuario revoca todas sus sesiones en la misma
transacción. Los usuarios no se borran: quien tiene autoría registrada solo se desactiva.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.auth.hashing import ScryptParams, hash_password
from incident_assistant.auth.policy import (
    InvalidUserData,
    validate_display_name,
    validate_password,
    validate_username,
)
from incident_assistant.auth.repository import SessionRepository, UserRepository
from incident_assistant.auth.service import utc_now
from incident_assistant.db.models.users import User

USER_EXISTS = "El usuario ya existe."
USER_NOT_FOUND = "El usuario no existe."


@dataclass(frozen=True)
class UserSummary:
    id: int
    username: str
    display_name: str
    is_active: bool
    created_at: datetime


class UserAdminService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        scrypt_params: ScryptParams,
        users: UserRepository | None = None,
        sessions: SessionRepository | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._session_factory = session_factory
        self._scrypt_params = scrypt_params
        self._users = users or UserRepository()
        self._sessions = sessions or SessionRepository()
        self._clock = clock

    def create_user(self, username: str, display_name: str, password: str) -> int:
        username = validate_username(username)
        display_name = validate_display_name(display_name)
        password_hash = hash_password(validate_password(password), self._scrypt_params)
        try:
            with self._session_factory.begin() as session:
                if self._users.by_username(session, username) is not None:
                    raise InvalidUserData(USER_EXISTS)
                user = self._users.add(
                    session,
                    username=username,
                    display_name=display_name,
                    password_hash=password_hash,
                )
                return user.id
        except IntegrityError:
            raise InvalidUserData(USER_EXISTS) from None

    def set_password(self, username: str, password: str) -> None:
        password_hash = hash_password(validate_password(password), self._scrypt_params)
        with self._session_factory.begin() as session:
            user = self._existing(session, username)
            user.password_hash = password_hash
            self._sessions.revoke_all(session, user.id, self._clock())

    def set_active(self, username: str, *, active: bool) -> None:
        with self._session_factory.begin() as session:
            user = self._existing(session, username)
            if active:
                user.is_active = True
                user.deactivated_at = None
                return
            if user.is_active:
                user.is_active = False
                user.deactivated_at = self._clock()
            self._sessions.revoke_all(session, user.id, self._clock())

    def list_users(self) -> list[UserSummary]:
        with self._session_factory() as session:
            return [
                UserSummary(u.id, u.username, u.display_name, u.is_active, u.created_at)
                for u in self._users.list_all(session)
            ]

    def _existing(self, session: Session, username: str) -> User:
        user = self._users.by_username(session, username)
        if user is None:
            raise InvalidUserData(USER_NOT_FOUND)
        return user
