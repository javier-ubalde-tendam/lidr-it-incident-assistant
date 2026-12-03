"""Prompts versionados de los agentes (research R-06; FR-011, FR-045).

Los prompts son ficheros `agents/prompts/<nombre>.md` en español. La versión es el SHA-256 (12
caracteres) del texto normalizado a finales de línea LF: no depende del sistema de la copia de
trabajo y cambia con cualquier edición. Se guarda en `agent_runs.prompt_version` y en
`analyses.config_snapshot`.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent / "prompts"
VERSION_CHARS = 12


@dataclass(frozen=True)
class VersionedPrompt:
    name: str
    text: str
    prompt_version: str

    @classmethod
    def from_text(cls, name: str, text: str) -> VersionedPrompt:
        normalized = text.replace("\r\n", "\n")
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return cls(name=name, text=normalized, prompt_version=digest[:VERSION_CHARS])


def load_prompt(name: str) -> VersionedPrompt:
    """Carga `agents/prompts/<name>.md`; `FileNotFoundError` si no existe."""
    path = PROMPTS_DIR / f"{name}.md"
    return VersionedPrompt.from_text(name, path.read_text(encoding="utf-8"))
