"""Stock: deliveries, adjustments and the movement ledger.

Routes
  POST /stock/in          add stock (delivery, correction)
  POST /stock/out         remove stock (waste, breakage, manual sale)
  GET  /stock/movements   ledger for one item: ?sku=ESP-001[&limit=50]

Each change updates the item and writes a movement in one transaction.
Movements are queried through the ``sku-ts-index`` GSI, newest first.
"""

from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from common import validation as v
from common.dynamodb import client, table
from common.http import (
    ApiError,
    Request,
    api_handler,
    bad_request,
    conflict,
    method_not_allowed,
    not_found,
)
from common.ledger import IN, ITEMS_TABLE, MOVES_TABLE, OUT, adjust_stock, movement, put_movement

MOVES_BY_SKU_INDEX = "sku-ts-index"


def route(req: Request) -> tuple[int, Any]:
    if req.resource != "/stock/{proxy+}":
        raise not_found("Route not found")
    if req.proxy in ("in", "out"):
        if req.method != "POST":
            raise method_not_allowed(req)
        return 200, move_stock(req.json(), IN if req.proxy == "in" else OUT)
    if req.proxy == "movements":
        if req.method != "GET":
            raise method_not_allowed(req)
        return 200, list_movements(req.query)
    raise not_found("Route not found")


handler = api_handler(route)


def move_stock(body: dict[str, Any], direction: str) -> dict[str, Any]:
    v.reject_unknown(body, {"sku", "qty", "reason"})
    sku = v.sku(body.get("sku"))
    qty = v.quantity(body.get("qty"))
    reason = v.reason(body.get("reason"), default="delivery" if direction == IN else "adjustment")

    record = movement(sku, qty, direction, reason)
    delta = qty if direction == IN else -qty
    try:
        client().transact_write_items(TransactItems=[adjust_stock(sku, delta), put_movement(record)])
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        item = table(ITEMS_TABLE).get_item(Key={"sku": sku}).get("Item")
        if item is None:
            raise not_found(f"Item {sku} not found") from exc
        raise conflict(
            "INSUFFICIENT_STOCK",
            f"Cannot remove {qty} of {sku}; only {item['stock']} in stock",
            {"sku": sku, "requested": qty, "available": item["stock"]},
        ) from exc

    item = table(ITEMS_TABLE).get_item(Key={"sku": sku})["Item"]
    return {"item": item, "movement": record}


def list_movements(query: dict[str, str]) -> list[dict[str, Any]]:
    if "sku" not in query:
        raise bad_request("Query parameter 'sku' is required")
    sku = v.sku(query["sku"])
    try:
        limit = int(query.get("limit", "50"))
    except ValueError as exc:
        raise bad_request("'limit' must be a whole number") from exc
    if not 1 <= limit <= 200:
        raise ApiError(400, "VALIDATION_ERROR", "'limit' must be between 1 and 200")
    result = table(MOVES_TABLE).query(
        IndexName=MOVES_BY_SKU_INDEX,
        KeyConditionExpression=Key("sku").eq(sku),
        ScanIndexForward=False,
        Limit=limit,
    )
    return result.get("Items", [])
