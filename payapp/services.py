"""Service helpers reachable from Django views."""

import json
import urllib.error
import urllib.request
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings

from payapp.currency import convert_amount


def conversion_http_get(currency1: str, currency2: str, amount: Decimal) -> dict[str, str]:
    """
    Call the deployed conversion REST endpoint over HTTP.

    Defined as required interaction between layers in spec.txt §4.5.
    """

    amount_str = quote(str(Decimal(amount).quantize(Decimal("0.01"))), safe=".")
    url = (
        f"{settings.SERVICE_BASE_URL}/webapps2026/"
        f"conversion/{currency1.upper()}/{currency2.upper()}/{amount_str}/"
    )
    req = urllib.request.Request(url=url, method="GET")  # nosec - intentional loopback coursework design
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = resp.read().decode("utf-8")
    data = json.loads(payload)

    currency1_resp = data.get("currency1")
    currency2_resp = data.get("currency2")

    fx_rate_str = data.get("rate")

    currency1_amount_resp = data.get("amount_currency1")
    converted_value_resp = data.get("value")

    if not all([currency1_resp, currency2_resp, fx_rate_str, currency1_amount_resp is not None,
                converted_value_resp is not None]):
        raise RuntimeError(f"Malformed conversion payload: {data!r}")
    fx_rate_dec = Decimal(fx_rate_str)

    amt_dec = Decimal(currency1_amount_resp)
    val_dec = Decimal(converted_value_resp)
    return {
        "currency1": currency1_resp,
        "currency2": currency2_resp,
        "amount_currency1": amt_dec.quantize(Decimal("0.01")),
        "rate": fx_rate_dec,
        "value": val_dec.quantize(Decimal("0.01")),
    }


def convert_local(currency1: str, currency2: str, amount: Decimal) -> dict[str, str]:
    """Local conversion fallback for environments where urllib cannot loop back (tests)."""

    rate, value = convert_amount(Decimal(amount), currency1, currency2)
    return {
        "currency1": currency1.upper(),
        "currency2": currency2.upper(),
        "amount_currency1": Decimal(amount).quantize(Decimal("0.01")),
        "rate": rate,
        "value": value.quantize(Decimal("0.01")),
    }


def convert_for_business_logic(currency1: str, currency2: str, amount: Decimal) -> dict[str, str]:
    """
    Business logic conversions must use HTTP in normal operation.

    Falls back silently to deterministic local conversion only when Django is in offline test mode,
    avoiding brittle external networking for automated checks.
    """

    if getattr(settings, "OFFLINE_CONVERSION_FALLBACK", False):
        return convert_local(currency1, currency2, amount)
    try:
        return conversion_http_get(currency1, currency2, amount)
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        if getattr(settings, "ALLOW_CONVERSION_HTTP_FALLBACK", False):
            return convert_local(currency1, currency2, amount)
        raise


def baseline_initial_balance_in_currency(target_currency: str) -> Decimal:
    """Initial balance is GBP 500 pretended-money, converted via the REST service semantics."""

    return convert_for_business_logic("GBP", target_currency, Decimal("500"))["value"]
