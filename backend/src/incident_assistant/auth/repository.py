"""Acceso a `users` y `user_sessions` (data-model.md §2.1–§2.2). Sin lógica de negocio."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from incident_assistant.db.models.users import User, UserSession


class UserRepository:
    def by_username(self, session: Session, username: str) -> User | None:
        return session.execute(select(User).where(User.username == username)).scalar_one_or_none()

    def add(
        self, session: Session, *, username: str, display_name: str, password_hash: str
    ) -> User:
        user = User(username=username, display_name=display_name, password_hash=password_hash)
        session.add(user)
        session.flush()
        return user

    def list_all(self, session: Session) -> list[User]:
        return list(session.execute(select(User).order_by(User.id)).scalars())


class SessionRepository:
    def add(
        self,
        session: Session,
        *,
        user_id: int,
        token_hash: str,
        created_at: datetime,
        expires_at: datetime,
    ) -> None:
        session.add(
            UserSession(
                user_id=user_id,
                token_hash=token_hash,
                created_at=created_at,
                expires_at=expires_at,
            )
        )

    def active_user(self, session: Session, token_hash: str, now: datetime) -> User | None:
        """Usuario de una sesión válida: no revocada, no caducada y con usuario activo."""
        statement = (
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == token_hash,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                User.is_active,
            )
        )
        return session.execute(statement).scalar_one_or_none()

    def revoke(self, session: Session, token_hash: str, now: datetime) -> None:
        session.execute(
            update(UserSession)
            .where(UserSession.token_hash == token_hash, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    def revoke_all(self, session: Session, user_id: int, now: datetime) -> int:
        result = session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        return int(getattr(result, "rowcount", 0))
