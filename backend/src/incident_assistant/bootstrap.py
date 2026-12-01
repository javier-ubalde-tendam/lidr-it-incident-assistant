"""Composición de dependencias para las CLIs y los tests (contracts/service-interfaces.md §8).

Las CLIs aceptan `main(argv, deps: AppDependencies | None = None)` para que los tests inyecten la
base de datos de prueba sin *monkeypatching*.
"""

from dataclasses import dataclass
from importlib import metadata
from zoneinfo import ZoneInfo

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.config import Settings
from incident_assistant.db.session import create_db_engine, create_session_factory
from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.ingestion.applier import ImportApplier
from incident_assistant.ingestion.jobs import JobRecorder
from incident_assistant.ingestion.limits import ImportLimits
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.repositories.resolutions import ResolutionRepository
from incident_assistant.ingestion.repositories.tickets import TicketRepository
from incident_assistant.ingestion.service import IngestionService
from incident_assistant.protection.protector import DataProtector

FALLBACK_APP_VERSION = "0.0.0"


@dataclass(frozen=True)
class AppDependencies:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    ingestion_service: IngestionService

    def close(self) -> None:
        self.engine.dispose()


def app_version() -> str:
    try:
        return metadata.version("incident-assistant")
    except metadata.PackageNotFoundError:
        return FALLBACK_APP_VERSION


def build_ingestion_service(
    settings: Settings,
    session_factory: sessionmaker[Session],
    *,
    protector: DataProtector | None = None,
    tickets: TicketRepository | None = None,
    journal: JournalRepository | None = None,
    resolutions: ResolutionRepository | None = None,
) -> IngestionService:
    """Servicio de importación; los repositorios son sustituibles (p. ej. para inyectar fallos)."""
    journal_repository = journal or JournalRepository()
    resolution_repository = resolutions or ResolutionRepository()
    ticket_repository = tickets or TicketRepository(
        session_factory, journal_repository, resolution_repository
    )
    version = app_version()
    return IngestionService(
        stored_state=ticket_repository,
        applier=ImportApplier(
            session_factory, ticket_repository, journal_repository, resolution_repository
        ),
        jobs=JobRecorder(session_factory, version),
        protector=protector or DataProtector(),
        eligibility=EligibilityPolicy(),
        default_timezone=ZoneInfo(settings.import_default_timezone),
        limits=ImportLimits.from_megabytes(
            max_records=settings.import_max_records, max_file_mb=settings.import_max_file_mb
        ),
        app_version=version,
    )


def build_dependencies(settings: Settings) -> AppDependencies:
    engine = create_db_engine(settings.database_url.get_secret_value())
    session_factory = create_session_factory(engine)
    return AppDependencies(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        ingestion_service=build_ingestion_service(settings, session_factory),
    )
