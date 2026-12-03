"""Presupuesto temporal único de una etapa (R-05; FR-009, FR-043).

`Deadline` combina el plazo global del análisis y el de la etapa: `remaining()` es el mínimo de
ambos. Todas las operaciones externas (llamada al LLM, embedding de búsqueda, consultas SQL de las
herramientas) acotan su timeout con `bound()` y solo se inician si `has_budget()` lo permite, de
modo que ninguna operación arranca con un timeout mayor que el tiempo restante.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

Clock = Callable[[], float]


def _require_positive(seconds: float) -> float:
    if seconds <= 0:
        raise ValueError("El plazo debe ser un número positivo de segundos")
    return seconds


@dataclass(frozen=True)
class Deadline:
    stage_expires_at: float
    global_expires_at: float
    clock: Clock = time.monotonic

    @classmethod
    def start(cls, analysis_timeout_seconds: float, *, clock: Clock = time.monotonic) -> Deadline:
        """Plazo del análisis completo: la etapa coincide con el plazo global."""
        expires_at = clock() + _require_positive(analysis_timeout_seconds)
        return cls(stage_expires_at=expires_at, global_expires_at=expires_at, clock=clock)

    def stage(self, stage_timeout_seconds: float) -> Deadline:
        """Plazo de una etapa que empieza ahora, sin sobrepasar el global (ni el de su padre)."""
        started = self.clock()
        stage_expires_at = min(
            started + _require_positive(stage_timeout_seconds), self.stage_expires_at
        )
        return Deadline(stage_expires_at, self.global_expires_at, self.clock)

    def remaining(self) -> float:
        """Segundos hasta el plazo efectivo: el mínimo entre el de la etapa y el global."""
        return max(0.0, min(self.stage_expires_at, self.global_expires_at) - self.clock())

    def global_remaining(self) -> float:
        return max(0.0, self.global_expires_at - self.clock())

    @property
    def expired(self) -> bool:
        return self.remaining() <= 0

    @property
    def global_expired(self) -> bool:
        return self.global_remaining() <= 0

    def has_budget(self, seconds: float) -> bool:
        """Comprobación previa: ¿queda tiempo para una operación que puede tardar `seconds`?"""
        remaining = self.remaining()
        return remaining > 0 and remaining >= seconds

    def bound(self, timeout_seconds: float) -> float:
        """Timeout de una operación: el configurado, reducido al tiempo restante (0 si no queda)."""
        return min(timeout_seconds, self.remaining())
