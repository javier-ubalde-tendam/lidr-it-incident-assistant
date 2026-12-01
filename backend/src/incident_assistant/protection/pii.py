"""Detectores de datos personales (FR-019a; research R-09, P-06 «solo regex»).

Categorías: correo, teléfono (E.164 y español de 9 dígitos), DNI/NIE con letra de control, IBAN con
mod-97 y tarjeta con Luhn. Marcadores: `[EMAIL]`, `[PHONE]`, `[NATIONAL_ID]`, `[IBAN]`, `[CARD]`.
IPs, nombres de equipo y rutas no se tratan (decisión de Clarify) y los nombres de personas tampoco
(limitación aceptada en P-06). Ningún patrón reconoce un marcador ya aplicado.
"""

import re

from incident_assistant.protection.detection import Detector, Resolver, Span, mask_text

_DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
_NIE_PREFIX_DIGIT = {"X": "0", "Y": "1", "Z": "2"}
_IBAN_COMPACT = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
_NATIONAL_ID = re.compile(r"(?:[0-9]{8}|[XYZ][0-9]{7})[A-Z]")


def is_valid_national_id(value: str) -> bool:
    """DNI (8 dígitos) o NIE (X/Y/Z + 7 dígitos) con letra de control correcta."""
    compact = value.replace("-", "").upper()
    if not _NATIONAL_ID.fullmatch(compact):
        return False
    number = compact[:-1]
    if number[0] in _NIE_PREFIX_DIGIT:
        number = _NIE_PREFIX_DIGIT[number[0]] + number[1:]
    return _DNI_LETTERS[int(number) % 23] == compact[-1]


def is_valid_iban(value: str) -> bool:
    """Estructura básica y control mod-97."""
    compact = value.replace(" ", "").upper()
    if not _IBAN_COMPACT.fullmatch(compact):
        return False
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def passes_luhn(value: str) -> bool:
    digits = value.replace(" ", "").replace("-", "")
    if not digits or not digits.isascii() or not digits.isdigit():
        return False
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char)
        if index % 2 == 1:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def _has_card_prefix(digits: str) -> bool:
    """Dígito inicial 3-6 o serie 22-27 (Mastercard); descarta marcas de tiempo e IDs."""
    return digits[0] in "3456" or "22" <= digits[:2] <= "27"


def _resolve_iban(match: re.Match[str]) -> Span | None:
    """Recorta el candidato por grupos separados por espacio hasta el prefijo válido más largo."""
    text = match.group()
    ends = [len(text), *(index for index, char in enumerate(text) if char == " ")]
    for end in sorted(ends, reverse=True):
        if is_valid_iban(text[:end]):
            return match.start(), match.start() + end
    return None


def _resolve_card(match: re.Match[str]) -> Span | None:
    digits = re.sub(r"[ -]", "", match.group())
    if 13 <= len(digits) <= 19 and _has_card_prefix(digits) and passes_luhn(digits):
        return match.span()
    return None


def _resolve_national_id(match: re.Match[str]) -> Span | None:
    return match.span() if is_valid_national_id(match.group()) else None


def _resolve_international_phone(match: re.Match[str]) -> Span | None:
    digits = sum(char.isdigit() for char in match.group())
    return match.span() if 8 <= digits <= 15 else None


def _detector(category: str, pattern: str, resolve: Resolver | None = None) -> Detector:
    compiled = re.compile(pattern, re.ASCII)
    marker = f"[{category.upper()}]"
    if resolve is None:
        return Detector(category, compiled, marker)
    return Detector(category, compiled, marker, resolve)


# El orden importa: lo más estructurado primero, para no reinterpretar dígitos ya sustituidos.
DETECTORS: tuple[Detector, ...] = (
    _detector(
        "email",
        r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w-])",
    ),
    _detector(
        "iban",
        r"(?<!\w)[A-Z]{2}[0-9]{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?!\w)",
        _resolve_iban,
    ),
    _detector(
        "card",
        r"(?<![0-9-])(?:[0-9]{13,19}"
        r"|[0-9]{4}(?:[ -][0-9]{4}){2,3}(?:[ -][0-9]{1,3})?"
        r"|[0-9]{4}[ -][0-9]{6}[ -][0-9]{5})(?![0-9-])",
        _resolve_card,
    ),
    _detector(
        "national_id",
        r"(?<![\w-])(?:[0-9]{8}|[XYZxyz][0-9]{7})-?[A-Za-z](?![\w-])",
        _resolve_national_id,
    ),
    _detector(
        "phone",
        r"(?<![\w+])\+[0-9]{1,3}(?:[ -]?[0-9]){6,12}(?!\w|\.\w)",
        _resolve_international_phone,
    ),
    _detector("phone", r"(?<![\w+\-./\\])[6-9](?:[ -]?[0-9]){8}(?!\w|-|\.\w)"),
)


def mask_pii(text: str) -> tuple[str, dict[str, int]]:
    """Texto con los datos personales sustituidos por su marcador y recuentos por categoría."""
    return mask_text(text, DETECTORS)
