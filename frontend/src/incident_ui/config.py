"""Configuración del frontend desde variables de entorno (contracts/configuration.md)."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_API_BASE_URL = "http://api:8000"
DEFAULT_REQUEST_TIMEOUT_SECONDS = 15.0
DEFAULT_ANALYZE_TIMEOUT_SECONDS = 150.0


class ConfigurationError(ValueError):
    """Valor de configuración no válido; el mensaje nombra la variable, nunca su valor."""


@dataclass(frozen=True)
class Settings:
    api_base_url: str
    request_timeout: float
    analyze_timeout: float


def _text(environ: Mapping[str, str], name: str, default: str) -> str:
    value = environ.get(name, "").strip()
    return value or default


def _seconds(environ: Mapping[str, str], name: str, default: float) -> float:
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigurationError(f"{name} debe ser un número de segundos positivo.") from None
    if not math.isfinite(value) or value <= 0:
        raise ConfigurationError(f"{name} debe ser un número de segundos positivo.")
    return value


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Las variables vacías o ausentes toman su valor por defecto."""
    source = os.environ if environ is None else environ
    return Settings(
        api_base_url=_text(source, "API_BASE_URL", DEFAULT_API_BASE_URL).rstrip("/"),
        request_timeout=_seconds(
            source, "UI_REQUEST_TIMEOUT_SECONDS", DEFAULT_REQUEST_TIMEOUT_SECONDS
        ),
        analyze_timeout=_seconds(
            source, "UI_ANALYZE_TIMEOUT_SECONDS", DEFAULT_ANALYZE_TIMEOUT_SECONDS
        ),
    )
