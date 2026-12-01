"""CLI `scripts/kb_query.py`: consulta administrativa del índice y de las ejecuciones.

Contrato: contracts/cli-kb-query.md (FR-038). Usa los mismos servicios que consumirán las tools de
los agentes y no expone endpoints REST. Incluye `index-stats` (SC-005, SC-006), `search` (FR-033–
FR-035) y `resolutions` (FR-036, FR-037); `jobs`/`job` se añaden en bloques posteriores. Códigos de
salida: 0 éxito (incluida la ausencia explícita de resultados), 1 error, 2 error de uso, 3 ticket
inexistente. `index-stats` no incluye texto de tickets (FR-020); `search` muestra extractos del
texto ya protegido y `resolutions` el contenido local de las resoluciones, como define el contrato.
"""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.cli.render import render_index_stats
from incident_assistant.cli.render_query import SearchQuery, render_resolutions, render_search
from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.domain.errors import TicketNotFound
from incident_assistant.embeddings.providers.base import EmbeddingProviderError
from incident_assistant.logging_setup import configure_logging, unexpected_error_fields
from incident_assistant.resolutions.views import ResolutionLookup
from incident_assistant.retrieval.models import InvalidSearchRequest, SearchRequest

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_TICKET_NOT_FOUND = 3
COMMAND_INDEX_STATS = "index-stats"
COMMAND_SEARCH = "search"
COMMAND_RESOLUTIONS = "resolutions"
MAX_TEXT_FILE_BYTES = 1024 * 1024


class UsageError(Exception):
    """Error de uso detectado tras el análisis de argumentos."""


def _add_output(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", choices=("text", "json"), default="text")


def _add_ticket_reference(parser: argparse.ArgumentParser, *, with_text: bool) -> None:
    group = parser.add_mutually_exclusive_group(required=True)
    if with_text:
        group.add_argument("--text", help="Texto de la incidencia (se protege antes de enviarse).")
        group.add_argument("--text-file", type=Path, help="Fichero UTF-8 con el texto de consulta.")
    group.add_argument("--ticket-id", type=int, help="ID interno de un ticket existente.")
    group.add_argument("--ticket-key", help="Clave de origen del ticket: SISTEMA:ID_EXTERNO.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kb_query.py", description="Consulta administrativa de la base de conocimiento."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Nivel de log DEBUG.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMANDO")
    stats = commands.add_parser(
        COMMAND_INDEX_STATS,
        help="Inspecciona el índice: recuentos por unidad, elegibilidad, estado y modelo.",
    )
    _add_output(stats)
    search = commands.add_parser(
        COMMAND_SEARCH, help="Busca antecedentes similares por texto o por ticket."
    )
    _add_ticket_reference(search, with_text=True)
    search.add_argument(
        "--top-k", type=int, help="Máximo de resultados (por defecto, configurado)."
    )
    search.add_argument(
        "--min-similarity", type=float, help="Umbral opcional de similitud, entre 0 y 1."
    )
    _add_output(search)
    resolutions = commands.add_parser(
        COMMAND_RESOLUTIONS, help="Recupera por ID las resoluciones vigentes de un ticket."
    )
    _add_ticket_reference(resolutions, with_text=False)
    resolutions.add_argument(
        "--with-history", action="store_true", help="Incluye el historial de versiones."
    )
    _add_output(resolutions)
    return parser


def _build_dependencies(verbose: bool) -> AppDependencies:
    settings = Settings()  # type: ignore[call-arg]
    configure_logging("DEBUG" if verbose else settings.log_level, settings.log_format)
    return build_dependencies(settings)


def _index_stats(deps: AppDependencies, output: str) -> int:
    with deps.session_factory() as session:
        stats = deps.index_repository.stats(session)
    print(render_index_stats(stats, output))
    return EXIT_OK


def _split_source_key(value: str) -> tuple[str, str]:
    system, separator, external_id = value.partition(":")
    if not separator or not system.strip() or not external_id.strip():
        raise UsageError("--ticket-key debe tener la forma SISTEMA:ID_EXTERNO.")
    return system, external_id


def _read_text_file(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_TEXT_FILE_BYTES:
            raise UsageError("--text-file supera el tamaño máximo (1 MiB).")
        return path.read_text(encoding="utf-8-sig")
    except OSError, UnicodeDecodeError:
        raise UsageError("No se pudo leer --text-file como UTF-8.") from None


def _search(deps: AppDependencies, args: argparse.Namespace) -> int:
    options = {"top_k": args.top_k, "min_similarity": args.min_similarity}
    if args.text is not None or args.text_file is not None:
        text = args.text if args.text is not None else _read_text_file(args.text_file)
        query = SearchQuery("text")
        request = SearchRequest(text=text, **options)
    else:
        if args.ticket_key is not None:
            ref = deps.ticket_lookup.by_source_key(*_split_source_key(args.ticket_key))
        else:
            ref = deps.ticket_lookup.by_id(args.ticket_id)
        if ref is None:
            raise TicketNotFound(args.ticket_key or args.ticket_id)
        query = SearchQuery("ticket", ref.ticket_id, ref.source_key)
        request = SearchRequest(ticket_id=ref.ticket_id, **options)
    try:
        response = deps.retrieval_service.search(request)
    except InvalidSearchRequest as error:
        raise UsageError(str(error)) from None
    print(render_search(query, response, args.output))
    return EXIT_OK


def _resolutions(deps: AppDependencies, args: argparse.Namespace) -> int:
    ticket_id: int | None = args.ticket_id
    if args.ticket_key is not None:
        ref = deps.ticket_lookup.by_source_key(*_split_source_key(args.ticket_key))
        ticket_id = ref.ticket_id if ref is not None else None
    if ticket_id is None:
        lookup = ResolutionLookup("ticket_not_found", None, None, [])
    else:
        lookup = deps.resolution_service.get_ticket_resolutions(ticket_id)
    histories = None
    if args.with_history:
        histories = {
            view.resolution_id: deps.resolution_service.get_resolution_history(view.resolution_id)
            for view in lookup.resolutions
        }
    print(
        render_resolutions(
            lookup,
            args.output,
            requested_ticket_id=args.ticket_id,
            requested_source_key=args.ticket_key,
            histories=histories,
        )
    )
    return EXIT_TICKET_NOT_FOUND if lookup.status == "ticket_not_found" else EXIT_OK


def _run(deps: AppDependencies, args: argparse.Namespace) -> int:
    if args.command == COMMAND_SEARCH:
        return _search(deps, args)
    if args.command == COMMAND_RESOLUTIONS:
        return _resolutions(deps, args)
    return _index_stats(deps, args.output)


def main(argv: Sequence[str] | None = None, deps: AppDependencies | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as usage:
        return usage.code if isinstance(usage.code, int) else EXIT_USAGE
    owns_dependencies = deps is None
    try:
        if deps is None:
            deps = _build_dependencies(args.verbose)
    except ValidationError as error:
        names = ", ".join(sorted({str(item["loc"][0]) for item in error.errors()}))
        print(f"Configuración no válida (revisa: {names}).", file=sys.stderr)
        return EXIT_FAILED
    except ConfigurationError:
        print("Configuración no válida.", file=sys.stderr)
        return EXIT_FAILED
    try:
        return _run(deps, args)
    except UsageError as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE
    except TicketNotFound:
        print("Ticket no encontrado.", file=sys.stderr)
        return EXIT_TICKET_NOT_FOUND
    except EmbeddingProviderError as error:
        logger.error("kb_query_provider_failure", extra={"code": error.code})
        print(
            f"Proveedor de embeddings no disponible o no configurado ({error.code}).",
            file=sys.stderr,
        )
        return EXIT_FAILED
    except SQLAlchemyError as error:
        logger.error("kb_query_database_failure", extra=unexpected_error_fields(error))
        print("Error de base de datos.", file=sys.stderr)
        return EXIT_FAILED
    finally:
        if owns_dependencies:
            deps.close()
