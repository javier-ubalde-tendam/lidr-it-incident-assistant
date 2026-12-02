"""Política de credenciales de los usuarios de demostración (data-model.md §5; cli-admin.md §1).

Los mensajes son textos fijos: nunca incluyen la contraseña ni el valor rechazado.
"""

import re

from incident_assistant.db.models.users import USERNAME_FORMAT

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 256
DISPLAY_NAME_MAX_LENGTH = 128
_USERNAME = re.compile(USERNAME_FORMAT)


class InvalidUserData(ValueError):
    """Dato de usuario no válido (formato, duplicado o inexistente); el mensaje es presentable."""


def validate_username(username: str) -> str:
    if not _USERNAME.fullmatch(username):
        raise InvalidUserData(
            "El nombre de usuario debe tener entre 3 y 64 caracteres de [a-z0-9._-]."
        )
    return username


def validate_display_name(display_name: str) -> str:
    cleaned = display_name.strip()
    if not cleaned or len(cleaned) > DISPLAY_NAME_MAX_LENGTH:
        raise InvalidUserData(
            f"El nombre visible no puede estar vacío ni superar {DISPLAY_NAME_MAX_LENGTH} "
            "caracteres."
        )
    return cleaned


def validate_password(password: str) -> str:
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        raise InvalidUserData(
            f"La contraseña debe tener entre {PASSWORD_MIN_LENGTH} y {PASSWORD_MAX_LENGTH} "
            "caracteres."
        )
    return password
