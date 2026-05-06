"""
Static GBP-baseline FX rates used by the conversion REST service.

All amounts convert via an intermediate GBP value.
Baseline initial balance elsewhere is GBP 500 (£500).

These numbers are illustrative pretended-money rates only (see spec.txt).
"""

from decimal import ROUND_HALF_EVEN, Decimal
from typing import Iterable

ZERO = Decimal("0")
DECIMAL_TWO = Decimal("0.01")
USD_PER_GBP = Decimal("1.27")  # 1 GBP = USD
EUR_PER_GBP = Decimal("1.17")  # 1 GBP = EUR

_VALID = frozenset({"GBP", "USD", "EUR"})


def supported_currencies() -> Iterable[str]:
    return sorted(_VALID)


def is_supported_currency(code: str) -> bool:
    return bool(code and code.upper() in _VALID)


def normalize_currency(code: str) -> str:
    if not code:
        raise ValueError("currency required")
    c = code.strip().upper()
    if c not in _VALID:
        raise ValueError(f"unsupported currency: {code!r}")
    return c


def to_gbp(amount: Decimal, currency: str) -> Decimal:
    c = normalize_currency(currency)
    if amount < ZERO:
        raise ValueError("amount must be non-negative")
    if c == "GBP":
        return amount
    if c == "USD":
        return (amount / USD_PER_GBP).quantize(DECIMAL_TWO, ROUND_HALF_EVEN)
    # EUR
    return (amount / EUR_PER_GBP).quantize(DECIMAL_TWO, ROUND_HALF_EVEN)


def from_gbp(amount_gbp: Decimal, currency: str) -> Decimal:
    c = normalize_currency(currency)
    if amount_gbp < ZERO:
        raise ValueError("amount must be non-negative")
    if c == "GBP":
        out = amount_gbp
    elif c == "USD":
        out = amount_gbp * USD_PER_GBP
    else:
        out = amount_gbp * EUR_PER_GBP
    return out.quantize(DECIMAL_TWO, ROUND_HALF_EVEN)


def convert_amount(amount_currency1: Decimal, currency1: str, currency2: str) -> tuple[Decimal, Decimal]:
    """
    Returns (fx_rate, value_currency2).

    fx_rate is defined such that value_currency2 = amount_currency1 * fx_rate.
    """

    currency1_n = normalize_currency(currency1)
    currency2_n = normalize_currency(currency2)

    amt = Decimal(str(amount_currency1))
    if amt <= ZERO:
        raise ValueError("amount must be positive")

    unit = Decimal("1")
    base_in_gbp = to_gbp(unit, currency1_n)
    if base_in_gbp == ZERO:
        raise ValueError("invalid FX baseline")

    value_for_unit = from_gbp(base_in_gbp, currency2_n)
    rate = value_for_unit
    full_value_gbp = to_gbp(amt, currency1_n)
    value = from_gbp(full_value_gbp, currency2_n)
    return rate, value
