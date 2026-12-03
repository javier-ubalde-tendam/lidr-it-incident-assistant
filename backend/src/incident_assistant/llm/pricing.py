"""Precios por modelo y coste estimado (R-18; contracts/configuration.md `LLM_PRICING_JSON`).

Los precios son USD por millón de tokens. Un modelo sin precio configurado no tiene coste (`None`):
el coste nunca se inventa. Los errores de formato usan mensajes fijos: no reproducen el JSON.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from incident_assistant.llm.base import LLMUsage

TOKENS_PER_PRICE_UNIT = Decimal(1_000_000)
COST_QUANTUM = Decimal("0.000001")  # NUMERIC(12,6)
PRICE_FIELDS = frozenset({"input", "cached_input", "output"})


class PricingFormatError(ValueError):
    """`LLM_PRICING_JSON` no cumple el formato `{modelo: {input, cached_input, output}}`."""


@dataclass(frozen=True)
class ModelPricing:
    input: Decimal
    cached_input: Decimal
    output: Decimal


def _invalid() -> PricingFormatError:
    return PricingFormatError(
        "LLM_PRICING_JSON debe ser un objeto JSON por modelo con los precios input, cached_input "
        "y output (USD/MTok, no negativos)"
    )


def _price(value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal | int):
        raise _invalid()
    price = Decimal(value)
    if not price.is_finite() or price < 0:
        raise _invalid()
    return price


def _reject_constant(_: str) -> Any:
    raise _invalid()


def parse_pricing(raw: str | None) -> dict[str, ModelPricing]:
    if raw is None or not raw.strip():
        return {}
    try:
        data = json.loads(raw, parse_float=Decimal, parse_constant=_reject_constant)
    except ValueError:
        raise _invalid() from None
    if not isinstance(data, dict):
        raise _invalid()
    pricing: dict[str, ModelPricing] = {}
    for model, prices in data.items():
        if not model.strip() or not isinstance(prices, dict) or set(prices) != PRICE_FIELDS:
            raise _invalid()
        pricing[model] = ModelPricing(
            input=_price(prices["input"]),
            cached_input=_price(prices["cached_input"]),
            output=_price(prices["output"]),
        )
    return pricing


def estimate_cost(
    pricing: Mapping[str, ModelPricing], model: str, usage: LLMUsage
) -> Decimal | None:
    """Coste en USD del uso con los precios de `model`; `None` si no hay precio configurado."""
    prices = pricing.get(model)
    if prices is None:
        return None
    cached = min(usage.cached_input_tokens, usage.input_tokens)
    uncached = usage.input_tokens - cached
    total = (
        uncached * prices.input + cached * prices.cached_input + usage.output_tokens * prices.output
    )
    return (total / TOKENS_PER_PRICE_UNIT).quantize(COST_QUANTUM)
