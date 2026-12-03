"""Cálculo de coste estimado y formato de precios (T016; contracts/configuration.md, R-18)."""

from decimal import Decimal

import pytest

from incident_assistant.llm.base import LLMUsage
from incident_assistant.llm.pricing import (
    ModelPricing,
    PricingFormatError,
    estimate_cost,
    parse_pricing,
)

pytestmark = pytest.mark.req("002:FR-044", "002:FR-045", "002:R-18")

LUNA = ModelPricing(input=Decimal("0.1"), cached_input=Decimal("0.01"), output=Decimal("0.5"))
TERRA = ModelPricing(input=Decimal("1"), cached_input=Decimal("0.05"), output=Decimal("5"))


def usage(input_tokens: int = 0, cached: int = 0, output: int = 0, reasoning: int = 0) -> LLMUsage:
    return LLMUsage(
        input_tokens=input_tokens,
        cached_input_tokens=cached,
        output_tokens=output,
        reasoning_tokens=reasoning,
    )


def test_cost_prices_uncached_cached_and_output_tokens_per_million() -> None:
    cost = estimate_cost({"gpt-6-luna": LUNA}, "gpt-6-luna", usage(1_000_000, 400_000, 200_000))

    # 600 000 × 0,1 + 400 000 × 0,01 + 200 000 × 0,5, por millón de tokens
    assert cost == Decimal("0.164000")


def test_reasoning_tokens_are_already_part_of_the_output_tokens() -> None:
    plain = estimate_cost({"gpt-6-luna": LUNA}, "gpt-6-luna", usage(0, 0, 1_000_000))
    reasoning = estimate_cost({"gpt-6-luna": LUNA}, "gpt-6-luna", usage(0, 0, 1_000_000, 900_000))

    assert plain == reasoning == Decimal("0.500000")


def test_a_model_without_price_has_no_cost() -> None:
    assert estimate_cost({"gpt-6-luna": LUNA}, "gpt-6.1-terra", usage(10, 0, 10)) is None
    assert estimate_cost({}, "gpt-6-luna", usage(10, 0, 10)) is None


def test_prices_are_selected_by_model() -> None:
    pricing = {"gpt-6-luna": LUNA, "gpt-6.1-terra": TERRA}

    luna = estimate_cost(pricing, "gpt-6-luna", usage(1_000_000))
    terra = estimate_cost(pricing, "gpt-6.1-terra", usage(1_000_000))

    assert (luna, terra) == (Decimal("0.100000"), Decimal("1.000000"))


def test_cached_tokens_never_exceed_the_input_tokens() -> None:
    cost = estimate_cost({"gpt-6-luna": LUNA}, "gpt-6-luna", usage(1_000_000, 2_000_000, 0))

    assert cost == Decimal("0.010000")


def test_cost_is_quantized_to_the_column_precision() -> None:
    cost = estimate_cost({"gpt-6-luna": LUNA}, "gpt-6-luna", usage(1, 0, 1))

    assert cost == Decimal("0.000001")
    assert cost is not None and cost.as_tuple().exponent == -6


def test_zero_usage_costs_zero() -> None:
    assert estimate_cost({"gpt-6-luna": LUNA}, "gpt-6-luna", usage()) == Decimal("0.000000")


def test_parse_pricing_keeps_decimal_precision() -> None:
    pricing = parse_pricing('{"m": {"input": 0.1, "cached_input": 0.01, "output": 0.5}}')

    assert pricing == {"m": LUNA}


def test_parse_pricing_treats_blank_as_no_prices() -> None:
    assert parse_pricing(None) == {}
    assert parse_pricing("  ") == {}


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        '"text"',
        '{"m": []}',
        '{"m": {"input": 1, "output": 1}}',
        '{"m": {"input": 1, "cached_input": 1, "output": 1, "extra": 1}}',
        '{"m": {"input": -0.1, "cached_input": 0, "output": 0}}',
        '{"m": {"input": null, "cached_input": 0, "output": 0}}',
        '{"m": {"input": NaN, "cached_input": 0, "output": 0}}',
    ],
)
def test_parse_pricing_rejects_invalid_formats_with_a_fixed_message(raw: str) -> None:
    with pytest.raises(PricingFormatError) as raised:
        parse_pricing(raw)

    assert raw not in str(raised.value)
