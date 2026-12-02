"""CLI `scripts/manage_users.py`: usuarios de demostración (contracts/cli-admin.md §1; FR-003).

Subcomandos `create`, `set-password`, `deactivate`, `activate` y `list`. La contraseña se pide dos
veces sin eco o llega por `--password-stdin`; nunca se acepta como argumento ni se imprime, y los
mensajes y logs no incluyen contraseñas ni *hashes*. Códigos de salida: 0 éxito, 1 error de
validación (usuario existente o inexistente, formato, contraseña corta o no coincidente), 2 uso
incorrecto, 3 base de datos no disponible.
"""

import argparse
import getpass
import json
import logging
import sys
from collections.abc import Sequence
from typing import Any, NoReturn

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from incident_assistant.auth.admin import UserSummary
from incident_assistant.auth.policy import InvalidUserData
from incident_assistant.bootstrap import AppDependencies, build_dependencies
from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.logging_setup import configure_logging, unexpected_error_fields

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_VALIDATION = 1
EXIT_USAGE = 2
EXIT_DATABASE = 3
COMMAND_CREATE = "create"
COMMAND_SET_PASSWORD = "set-password"
COMMAND_DEACTIVATE = "deactivate"
COMMAND_ACTIVATE = "activate"
COMMAND_LIST = "list"
LIST_COLUMNS = ("id", "username", "display_name", "is_active", "created_at")


class UsageParser(argparse.ArgumentParser):
    """Parser sin abreviaturas que nunca reproduce los argumentos no reconocidos.

    Si alguien escribe la contraseña como argumento, `argparse` la repetiría en su mensaje de error.
    """

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("allow_abbrev", False)
        super().__init__(**kwargs)

    def error(self, message: str) -> NoReturn:
        if message.startswith("unrecognized arguments"):
            message = "argumentos no reconocidos (la contraseña no se acepta como argumento)"
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = UsageParser(prog="manage_users.py", description="Usuarios de demostración.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Nivel de log DEBUG.")
    commands = parser.add_subparsers(
        dest="command", required=True, metavar="COMANDO", parser_class=UsageParser
    )

    create = commands.add_parser(COMMAND_CREATE, help="Da de alta un usuario activo.")
    create.add_argument("--username", required=True, help="Formato [a-z0-9._-], 3–64 caracteres.")
    create.add_argument("--display-name", required=True, help="Nombre visible en la interfaz.")
    _add_password_option(create)

    set_password = commands.add_parser(
        COMMAND_SET_PASSWORD, help="Sustituye la contraseña y revoca todas las sesiones."
    )
    set_password.add_argument("--username", required=True)
    _add_password_option(set_password)

    deactivate = commands.add_parser(
        COMMAND_DEACTIVATE, help="Desactiva al usuario y revoca todas sus sesiones."
    )
    deactivate.add_argument("--username", required=True)
    activate = commands.add_parser(COMMAND_ACTIVATE, help="Reactiva al usuario.")
    activate.add_argument("--username", required=True)

    listing = commands.add_parser(COMMAND_LIST, help="Lista los usuarios (nunca sus hashes).")
    listing.add_argument("--format", choices=("table", "json"), default="table")
    return parser


def _add_password_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Lee la contraseña de la entrada estándar en lugar de pedirla.",
    )


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
        if not password:
            raise InvalidUserData("No se ha recibido ninguna contraseña por la entrada estándar.")
        return password
    password = getpass.getpass("Contraseña: ")
    if password != getpass.getpass("Repite la contraseña: "):
        raise InvalidUserData("Las contraseñas no coinciden.")
    return password


def _render_users(users: list[UserSummary], output_format: str) -> str:
    records = [
        {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "is_active": user.is_active,
            "created_at": user.created_at.isoformat(),
        }
        for user in users
    ]
    if output_format == "json":
        return json.dumps(records, ensure_ascii=False, indent=2)
    rows = [[str(record[column]) for column in LIST_COLUMNS] for record in records]
    lines = [list(LIST_COLUMNS), *rows]
    widths = [max(len(line[index]) for line in lines) for index in range(len(LIST_COLUMNS))]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(line, widths, strict=True)).rstrip()
        for line in lines
    )


def _run(deps: AppDependencies, args: argparse.Namespace) -> None:
    admin = deps.user_admin
    if args.command == COMMAND_CREATE:
        password = _read_password(args.password_stdin)
        user_id = admin.create_user(args.username, args.display_name, password)
        print(f"created user id={user_id}")
    elif args.command == COMMAND_SET_PASSWORD:
        admin.set_password(args.username, _read_password(args.password_stdin))
        print("password updated")
    elif args.command == COMMAND_DEACTIVATE:
        admin.set_active(args.username, active=False)
        print("deactivated")
    elif args.command == COMMAND_ACTIVATE:
        admin.set_active(args.username, active=True)
        print("activated")
    else:
        print(_render_users(admin.list_users(), args.format))


def _build_dependencies(verbose: bool) -> AppDependencies:
    settings = Settings()  # type: ignore[call-arg]
    configure_logging("DEBUG" if verbose else settings.log_level, settings.log_format)
    return build_dependencies(settings)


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
        return EXIT_VALIDATION
    except ConfigurationError:
        print("Configuración no válida.", file=sys.stderr)
        return EXIT_VALIDATION
    try:
        _run(deps, args)
    except InvalidUserData as error:
        print(str(error), file=sys.stderr)
        return EXIT_VALIDATION
    except SQLAlchemyError as error:
        logger.error("manage_users_database_failure", extra=unexpected_error_fields(error))
        print("Base de datos no disponible.", file=sys.stderr)
        return EXIT_DATABASE
    finally:
        if owns_dependencies:
            deps.close()
    return EXIT_OK
