"""Saneado de texto no confiable antes de mostrarlo o registrarlo (FR-020, FR-021).

Los identificadores y nombres de campo proceden de ficheros no confiables: sin escapar sus
caracteres de control podrían falsear líneas de logs o de informes, o inyectar secuencias ANSI.
"""

import re

_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def _escape(match: re.Match[str]) -> str:
    code = ord(match.group())
    return f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}"


def escape_control_characters(value: str) -> str:
    """Sustituye los caracteres de control (saltos de línea, ESC…) por su escape visible."""
    return _CONTROL.sub(_escape, value)
