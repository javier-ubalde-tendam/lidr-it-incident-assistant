from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(database_url: str | URL) -> Engine:
    """Engine síncrono `postgresql+psycopg`; el pool valida la conexión antes de usarla."""
    return create_engine(database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)
