"""Input validation. Raises ApiError(400) with a field-specific message."""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from common.http import bad_request

SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,31}$")
MAX_QTY = 1000
MAX_PRICE = Decimal("1000")


def sku(value: Any, field: str = "sku") -> str:
    if not isinstance(value, str) or not SKU_PATTERN.match(value):
        raise bad_request(f"'{field}' must be 2-32 characters of A-Z, 0-9 or '-' (e.g. ESP-001)")
    return value


def name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise bad_request("'name' must be a non-empty string of at most 80 characters")
    return value.strip()


def price(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise bad_request("'price' must be a number")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise bad_request("'price' must be a number") from exc
    if not amount.is_finite() or amount < 0 or amount > MAX_PRICE:
        raise bad_request(f"'price' must be between 0 and {MAX_PRICE}")
    if amount.as_tuple().exponent < -2:
        raise bad_request("'price' must have at most two decimal places")
    return amount.quantize(Decimal("0.01"))


def quantity(value: Any, field: str = "qty", allow_zero: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)) or value != int(value):
        raise bad_request(f"'{field}' must be a whole number")
    qty = int(value)
    low = 0 if allow_zero else 1
    if qty < low or qty > MAX_QTY:
        raise bad_request(f"'{field}' must be between {low} and {MAX_QTY}")
    return qty


def reason(value: Any, default: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise bad_request("'reason' must be a non-empty string of at most 120 characters")
    return value.strip()


def reject_unknown(body: dict[str, Any], allowed: set[str]) -> None:
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise bad_request(f"Unknown field(s): {', '.join(unknown)}")
