"""Factoría del proveedor de lenguaje (FR-044, MVP-12): `None` con `LLM_PROVIDER=none`.

El proveedor real se construye en la primera llamada: inicializar las dependencias nunca exige la
clave ni abre conexiones. Si falta la clave, `generate` falla con un código fijo y sin valores.
"""

from incident_assistant.config import ConfigurationError, Settings
from incident_assistant.llm.base import (
    LLMProvider,
    LLMProviderNotConfigured,
    LLMRequest,
    LLMResponse,
)
from incident_assistant.llm.openai_responses import PROVIDER_ID, OpenAIResponsesProvider


class LazyLLMProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._provider: LLMProvider | None = None

    @property
    def provider_id(self) -> str:
        return PROVIDER_ID

    @property
    def instantiated(self) -> bool:
        return self._provider is not None

    def generate(self, request: LLMRequest) -> LLMResponse:
        return self._resolve().generate(request)

    def _resolve(self) -> LLMProvider:
        if self._provider is None:
            try:
                api_key = self._settings.require_llm_api_key()
            except ConfigurationError:
                raise LLMProviderNotConfigured(
                    "El proveedor de lenguaje no está configurado: falta OPENAI_API_KEY."
                ) from None
            if api_key is None:
                raise LLMProviderNotConfigured("El proveedor de lenguaje no está configurado.")
            self._provider = OpenAIResponsesProvider(api_key=api_key.get_secret_value())
        return self._provider


def build_llm_provider(settings: Settings) -> LazyLLMProvider | None:
    """`None` con `LLM_PROVIDER=none`; en otro caso un proveedor perezoso (sin llamadas)."""
    if settings.llm_provider == "none":
        return None
    return LazyLLMProvider(settings)
