"""Detectores de secretos (FR-019; research R-09, P-06 «solo regex»).

Marcador de sustitución: `[SECRET:<categoría>]`. Se enmascara solo el valor y se conserva la clave
(`password=[SECRET:password]`). Los valores de claves ambiguas (`clave`, `token`, `secret`, …) deben
parecer secretos para evitar falsos positivos en prosa («clave: reiniciar»). Ningún patrón reconoce
un marcador ya aplicado, lo que hace el enmascarado idempotente.
"""

import re

from incident_assistant.protection.detection import (
    Detector,
    Resolver,
    Span,
    group_span,
    mask_text,
    whole_match,
)

_SECRET_SYMBOLS = frozenset("-_.+/=~!@#$%^&*")
_NOT_MASKED = r"(?!\[SECRET:)"
_SEPARATOR = r"""["']?[ \t]*[:=][ \t]*"""
# Valor entre comillas o sin comillas; el valor sin comillas termina antes de la puntuación final.
_VALUE = r"""(?P<value>"[^"\r\n]+"|'[^'\r\n]+'|[^\s,;"']+?(?=[.!?)]*(?:[\s,;]|$)))"""
_CONNECTION_VALUE = r"""(?P<value>[^;\s"']+|"[^"\r\n]*"|'[^'\r\n]*')"""


def _marker(category: str) -> str:
    return f"[SECRET:{category}]"


def _looks_like_secret(value: str) -> bool:
    return len(value) >= 20 or any(char.isdigit() or char in _SECRET_SYMBOLS for char in value)


def _unquoted(value: str) -> str:
    return value[1:-1] if value[:1] in "\"'" and len(value) > 1 else value


def _value_resolver(*, require_secret_like: bool) -> Resolver:
    def resolve(match: re.Match[str]) -> Span | None:
        if require_secret_like and not _looks_like_secret(_unquoted(match.group("value"))):
            return None
        return match.span("value")

    return resolve


_PAIR_BEFORE = re.compile(r"[A-Za-z][\w .-]{0,40}=[^;\r\n]*;[ \t]*$")
_PAIR_AFTER = re.compile(r"[ \t]*;[ \t]*[A-Za-z][\w .-]{0,40}=")


def _in_connection_string(match: re.Match[str]) -> Span | None:
    """`Password=`/`Pwd=` solo son parte de una cadena de conexión junto a otro `clave=valor;`."""
    before = match.string[max(0, match.start() - 200) : match.start()]
    after = match.string[match.end("value") : match.end("value") + 100]
    if _PAIR_BEFORE.search(before) or _PAIR_AFTER.match(after):
        return match.span("value")
    return None


def _detector(
    category: str, pattern: str, resolve: Resolver = whole_match, flags: re.RegexFlag = re.NOFLAG
) -> Detector:
    return Detector(category, re.compile(pattern, flags), _marker(category), resolve)


_KNOWN_PREFIXES = (
    r"AKIA[0-9A-Z]{16}",
    r"ghp_[A-Za-z0-9]{36,}",
    r"github_pat_[A-Za-z0-9_]{22,}",
    r"sk-(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{16,}",
    r"xox[bp]-[A-Za-z0-9-]{10,}",
)

# El orden importa: primero lo más específico; los marcadores aplicados no se vuelven a detectar.
DETECTORS: tuple[Detector, ...] = (
    _detector(
        "private_key",
        r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"
        r"(?:[\s\S]*?-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----|[A-Za-z0-9+/=\s]*)",
    ),
    _detector(
        "jwt",
        r"(?<![\w-])eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*",
    ),
    _detector(
        "bearer_token",
        rf"\bBearer[ \t]+{_NOT_MASKED}(?P<value>[A-Za-z0-9._~+/=-]{{8,}})",
        _value_resolver(require_secret_like=True),
        re.IGNORECASE,
    ),
    _detector(
        "api_key",
        rf"(?<![A-Za-z0-9])(?:{'|'.join(_KNOWN_PREFIXES)})(?![A-Za-z0-9])",
    ),
    _detector(
        "connection_string",
        rf"(?<=://){_NOT_MASKED}(?P<value>[^\s:/@]+:[^\s@/]+)(?=@)",
        group_span("value"),
    ),
    _detector(
        "connection_string",
        rf"\b(?:AccountKey|SharedAccessKey|SharedAccessSignature)[ \t]*=[ \t]*"
        rf"{_NOT_MASKED}{_CONNECTION_VALUE}",
        group_span("value"),
        re.IGNORECASE,
    ),
    _detector(
        "connection_string",
        rf"\b(?:Password|Pwd)[ \t]*=[ \t]*{_NOT_MASKED}{_CONNECTION_VALUE}",
        _in_connection_string,
        re.IGNORECASE,
    ),
    _detector(
        "password",
        rf"\b(?:password|passwd|pwd|contraseña|contrasena)\b{_SEPARATOR}{_NOT_MASKED}{_VALUE}",
        _value_resolver(require_secret_like=False),
        re.IGNORECASE,
    ),
    _detector(
        "password",
        rf"\bclave\b{_SEPARATOR}{_NOT_MASKED}{_VALUE}",
        _value_resolver(require_secret_like=True),
        re.IGNORECASE,
    ),
    _detector(
        "api_key",
        r"(?<!\[)\b(?:[A-Za-z0-9]+[_-])*(?:api[_-]?key|token|secret)\b"
        rf"{_SEPARATOR}{_NOT_MASKED}{_VALUE}",
        _value_resolver(require_secret_like=True),
        re.IGNORECASE,
    ),
)


def mask_secrets(text: str) -> tuple[str, dict[str, int]]:
    """Texto con los secretos sustituidos por `[SECRET:<categoría>]` y recuentos por categoría."""
    return mask_text(text, DETECTORS)
