"""Stock ledger: every change to an item's stock writes a StockMovements record.

Handlers never change ``stock`` on their own. They build transaction entries here
so that the stock update and its movement record commit together or not at all.
"""

import os
import time
import uuid
from typing import Any

from common.dynamodb import serialize

ITEMS_TABLE = os.environ.get("ITEMS_TABLE", "Items")
ORDERS_TABLE = os.environ.get("ORDERS_TABLE", "Orders")
MOVES_TABLE = os.environ.get("MOVES_TABLE", "StockMovements")

IN = "IN"
OUT = "OUT"


def now_ms() -> int:
    return int(time.time() * 1000)


def movement(sku: str, qty: int, direction: str, reason: str, ref: str | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "sku": sku,
        "qty": qty,
        "type": direction,
        "reason": reason,
        "ts": now_ms(),
    }
    if ref:
        record["ref"] = ref
    return record


def put_movement(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "Put": {
            "TableName": MOVES_TABLE,
            "Item": serialize(record),
            "ConditionExpression": "attribute_not_exists(id)",
        }
    }


def adjust_stock(sku: str, delta: int, expected_price: Any = None) -> dict[str, Any]:
    """Transaction entry that changes stock by ``delta``.

    A decrease is conditional on enough stock, so stock can never go negative.
    ``expected_price`` (orders only) also fails the transaction if the price
    changed after the order was priced.
    """
    condition = "attribute_exists(sku)"
    values: dict[str, Any] = {":delta": abs(delta)}
    if delta < 0:
        condition += " AND stock >= :delta"
        expression = "SET stock = stock - :delta"
    else:
        expression = "SET stock = stock + :delta"
    if expected_price is not None:
        condition += " AND price = :price"
        values[":price"] = expected_price
    return {
        "Update": {
            "TableName": ITEMS_TABLE,
            "Key": serialize({"sku": sku}),
            "UpdateExpression": expression,
            "ConditionExpression": condition,
            "ExpressionAttributeValues": serialize(values),
        }
    }
