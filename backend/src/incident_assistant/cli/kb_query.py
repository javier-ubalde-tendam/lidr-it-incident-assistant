"""CLI `scripts/kb_query.py`: consulta administrativa del índice y de las ejecuciones.

Contrato: contracts/cli-kb-query.md (FR-038). Usa los mismos servicios que consumirán las tools de
los agentes y no expone endpoints REST. Este esqueleto incluye `index-stats` (SC-005, SC-006);
`search`, `resolutions` y `jobs`/`job` se añaden en bloques posteriores. Códigos de salida: 0 éxito,
1 error, 2 error de uso, 3 ticket inexistente. Ninguna salida incluye texto de tickets (FR-020).
"""

import argparse
import logging
import sys
from collections.abc import Sequence

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.cli.render import render_index_stats
from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.logging_setup import configure_logging, unexpected_error_fields

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
COMMAND_INDEX_STATS = "index-stats"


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
    stats.add_argument("--output", choices=("text", "json"), default="text")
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
        return _index_stats(deps, args.output)
    except SQLAlchemyError as error:
        logger.error("kb_query_database_failure", extra=unexpected_error_fields(error))
        print("Error de base de datos.", file=sys.stderr)
        return EXIT_FAILED
    finally:
        if owns_dependencies:
            deps.close()
