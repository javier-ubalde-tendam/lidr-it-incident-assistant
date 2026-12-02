"""Composición de dependencias para las CLIs, la API y los tests (service-interfaces.md §8).

Las CLIs aceptan `main(argv, deps: AppDependencies | None = None)` para que los tests inyecten la
base de datos de prueba y el proveedor determinista sin *monkeypatching*; la API recibe las mismas
dependencias en `create_app(deps)`. El proveedor de embeddings se construye de forma perezosa:
nunca en dry-run, con `--no-index` ni en importaciones sin nada que indexar.
"""

from dataclasses import dataclass
from datetime import timedelta
from importlib import metadata
from zoneinfo import ZoneInfo

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from incident_assistant.auth.admin import UserAdminService
from incident_assistant.auth.hashing import ScryptParams
from incident_assistant.auth.service import AuthService
from incident_assistant.config import Settings
from incident_assistant.db.session import create_db_engine, create_session_factory
from incident_assistant.domain.eligibility import EligibilityPolicy
from incident_assistant.embeddings.chunker import Chunker
from incident_assistant.embeddings.providers.base import EmbeddingProvider
from incident_assistant.embeddings.providers.factory import (
    build_embedding_provider,
    configured_model_id,
)
from incident_assistant.embeddings.providers.lazy import LazyEmbeddingProvider
from incident_assistant.embeddings.repository import IndexRepository
from incident_assistant.embeddings.service import EmbeddingService
from incident_assistant.ingestion.applier import ImportApplier
from incident_assistant.ingestion.jobs import JobRecorder
from incident_assistant.ingestion.limits import ImportLimits
from incident_assistant.ingestion.repositories.journal import JournalRepository
from incident_assistant.ingestion.repositories.resolutions import ResolutionRepository
from incident_assistant.ingestion.repositories.tickets import TicketRepository
from incident_assistant.ingestion.service import IngestionService
from incident_assistant.protection.protector import DataProtector
from incident_assistant.resolutions.service import ResolutionService
from incident_assistant.retrieval.service import RetrievalService
from incident_assistant.ticket_lookup import TicketLookup
from incident_assistant.tickets.catalog import CatalogService
from incident_assistant.tickets.query_service import TicketQueryService

FALLBACK_APP_VERSION = "0.0.0"


@dataclass(frozen=True)
class AppDependencies:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    ingestion_service: IngestionService
    embedding_service: EmbeddingService
    index_repository: IndexRepository
    ticket_lookup: TicketLookup
    retrieval_service: RetrievalService
    resolution_service: ResolutionService
    auth_service: AuthService
    user_admin: UserAdminService
    catalog_service: CatalogService
    ticket_query_service: TicketQueryService

    def close(self) -> None:
        self.engine.dispose()


def app_version() -> str:
    try:
        return metadata.version("incident-assistant")
    except metadata.PackageNotFoundError:
        return FALLBACK_APP_VERSION


def build_lazy_embedding_provider(settings: Settings) -> EmbeddingProvider | None:
    """Proveedor configurado, sin construirlo hasta su primer uso; `None` con `none`."""
    model_id = configured_model_id(settings)
    if model_id is None:
        return None
    return LazyEmbeddingProvider(
        model_id=model_id,
        dimensions=settings.embedding_dimensions,
        factory=lambda: build_embedding_provider(settings),
    )


def build_embedding_service(
    settings: Settings,
    session_factory: sessionmaker[Session],
    *,
    protector: DataProtector | None = None,
    provider: EmbeddingProvider | None = None,
    repository: IndexRepository | None = None,
) -> EmbeddingService:
    """`provider` sustituye al configurado (tests); sin él, se usa el de `EMBEDDING_PROVIDER`."""
    return EmbeddingService(
        repository=repository or IndexRepository(),
        session_factory=session_factory,
        protector=protector or DataProtector(),
        chunker=Chunker(settings.chunk_max_chars, settings.chunk_overlap_chars),
        provider=provider if provider is not None else build_lazy_embedding_provider(settings),
        batch_size=settings.embedding_batch_size,
    )


def build_ingestion_service(
    settings: Settings,
    session_factory: sessionmaker[Session],
    *,
    protector: DataProtector | None = None,
    tickets: TicketRepository | None = None,
    journal: JournalRepository | None = None,
    resolutions: ResolutionRepository | None = None,
    embeddings: EmbeddingService | None = None,
) -> IngestionService:
    """Servicio de importación; los repositorios son sustituibles (p. ej. para inyectar fallos)."""
    shared_protector = protector or DataProtector()
    journal_repository = journal or JournalRepository()
    resolution_repository = resolutions or ResolutionRepository()
    ticket_repository = tickets or TicketRepository(
        session_factory, journal_repository, resolution_repository
    )
    embedding_service = embeddings or build_embedding_service(
        settings, session_factory, protector=shared_protector
    )
    version = app_version()
    return IngestionService(
        stored_state=ticket_repository,
        applier=ImportApplier(
            session_factory,
            ticket_repository,
            journal_repository,
            resolution_repository,
            embedding_service,
        ),
        jobs=JobRecorder(session_factory, version),
        protector=shared_protector,
        eligibility=EligibilityPolicy(),
        default_timezone=ZoneInfo(settings.import_default_timezone),
        limits=ImportLimits.from_megabytes(
            max_records=settings.import_max_records, max_file_mb=settings.import_max_file_mb
        ),
        app_version=version,
        embeddings=embedding_service,
        ticket_eligibility=ticket_repository,
    )


def build_retrieval_service(
    settings: Settings,
    session_factory: sessionmaker[Session],
    *,
    protector: DataProtector,
    provider: EmbeddingProvider | None,
) -> RetrievalService:
    return RetrievalService(
        session_factory=session_factory,
        provider=provider,
        protector=protector,
        default_top_k=settings.search_default_top_k,
        max_top_k=settings.search_max_top_k,
        min_similarity=settings.search_min_similarity,
        excerpt_chars=settings.search_excerpt_chars,
    )


def scrypt_params(settings: Settings) -> ScryptParams:
    return ScryptParams(settings.auth_scrypt_n, settings.auth_scrypt_r, settings.auth_scrypt_p)


def build_auth_service(settings: Settings, session_factory: sessionmaker[Session]) -> AuthService:
    return AuthService(
        session_factory,
        session_ttl=timedelta(minutes=settings.auth_session_ttl_minutes),
        scrypt_params=scrypt_params(settings),
    )


def build_dependencies(
    settings: Settings, *, embedding_provider: EmbeddingProvider | None = None
) -> AppDependencies:
    engine = create_db_engine(settings.database_url.get_secret_value())
    session_factory = create_session_factory(engine)
    protector = DataProtector()
    index_repository = IndexRepository()
    provider = (
        embedding_provider
        if embedding_provider is not None
        else build_lazy_embedding_provider(settings)
    )
    embedding_service = build_embedding_service(
        settings,
        session_factory,
        protector=protector,
        provider=provider,
        repository=index_repository,
    )
    ticket_lookup = TicketLookup(session_factory)
    resolution_service = ResolutionService(session_factory, ticket_lookup)
    return AppDependencies(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        ingestion_service=build_ingestion_service(
            settings, session_factory, protector=protector, embeddings=embedding_service
        ),
        embedding_service=embedding_service,
        index_repository=index_repository,
        ticket_lookup=ticket_lookup,
        retrieval_service=build_retrieval_service(
            settings, session_factory, protector=protector, provider=provider
        ),
        resolution_service=resolution_service,
        auth_service=build_auth_service(settings, session_factory),
        user_admin=UserAdminService(session_factory, scrypt_params=scrypt_params(settings)),
        catalog_service=CatalogService(session_factory),
        ticket_query_service=TicketQueryService(session_factory, resolution_service),
    )
