"""Orders: atomic checkout and an order-status state machine.

Routes
  GET   /orders            list orders, newest first (optional ?status=PLACED)
  POST  /orders            place an order
  GET   /orders/{id}       fetch one order
  PATCH /orders/{id}       move an order to its next status

Placing an order is one DynamoDB transaction: for each line it decrements stock
(conditional on enough stock and an unchanged price) and writes an OUT movement,
then it writes the order. Either the whole order commits or nothing changes.
"""

import uuid
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from common import validation as v
from common.dynamodb import client, resource, scan_all, serialize, table
from common.http import (
    ApiError,
    Request,
    api_handler,
    bad_request,
    conflict,
    method_not_allowed,
    not_found,
)
from common.ledger import (
    IN,
    ITEMS_TABLE,
    ORDERS_TABLE,
    OUT,
    adjust_stock,
    movement,
    now_ms,
    put_movement,
)

MAX_LINES = 25  # 2 transaction actions per line + 1 for the order, under DynamoDB's 100 limit

# Allowed status transitions. COMPLETED and CANCELLED are terminal.
TRANSITIONS: dict[str, set[str]] = {
    "PLACED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"READY", "CANCELLED"},
    "READY": {"COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}


def route(req: Request) -> tuple[int, Any]:
    if req.resource == "/orders":
        if req.method == "GET":
            return 200, list_orders(req.query.get("status"))
        if req.method == "POST":
            return 201, create_order(req.json())
        raise method_not_allowed(req)

    if req.resource == "/orders/{proxy+}":
        order_id = _order_id(req.proxy)
        if req.method == "GET":
            return 200, get_order(order_id)
        if req.method == "PATCH":
            return 200, update_status(order_id, req.json())
        raise method_not_allowed(req)

    raise not_found("Route not found")


handler = api_handler(route)


def _order_id(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise bad_request("Order id must be a UUID") from exc


def list_orders(status: str | None) -> list[dict[str, Any]]:
    if status is not None and status not in TRANSITIONS:
        raise bad_request(f"'status' must be one of: {', '.join(TRANSITIONS)}")
    orders = scan_all(ORDERS_TABLE)
    if status:
        orders = [o for o in orders if o["status"] == status]
    return sorted(orders, key=lambda o: o["created"], reverse=True)


def get_order(order_id: str) -> dict[str, Any]:
    order = table(ORDERS_TABLE).get_item(Key={"id": order_id}).get("Item")
    if not order:
        raise not_found(f"Order {order_id} not found")
    return order


def _parse_lines(body: dict[str, Any]) -> dict[str, int]:
    v.reject_unknown(body, {"items"})
    raw = body.get("items")
    if not isinstance(raw, list) or not raw:
        raise bad_request("'items' must be a non-empty list of {sku, qty}")
    lines: dict[str, int] = {}
    for i, line in enumerate(raw):
        if not isinstance(line, dict):
            raise bad_request(f"items[{i}] must be an object")
        v.reject_unknown(line, {"sku", "qty"})
        sku = v.sku(line.get("sku"), field=f"items[{i}].sku")
        # Duplicate SKUs are merged: a transaction may touch each item only once.
        lines[sku] = lines.get(sku, 0) + v.quantity(line.get("qty"), field=f"items[{i}].qty")
    if len(lines) > MAX_LINES:
        raise bad_request(f"An order may contain at most {MAX_LINES} distinct items")
    return lines


def _fetch_items(skus: list[str]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    keys = [{"sku": s} for s in skus]
    request = {
        ITEMS_TABLE: {
            "Keys": keys,
            "ProjectionExpression": "sku, #n, price, stock",
            "ExpressionAttributeNames": {"#n": "name"},
        }
    }
    while request:
        page = resource().batch_get_item(RequestItems=request)
        for item in page["Responses"].get(ITEMS_TABLE, []):
            found[item["sku"]] = item
        request = page.get("UnprocessedKeys") or {}
    return found


def create_order(body: dict[str, Any]) -> dict[str, Any]:
    lines = _parse_lines(body)
    catalogue = _fetch_items(list(lines))
    missing = sorted(set(lines) - set(catalogue))
    if missing:
        raise ApiError(404, "UNKNOWN_SKU", "Order references items that do not exist", {"skus": missing})

    order_id = str(uuid.uuid4())
    order_lines = []
    actions: list[dict[str, Any]] = []
    for sku, qty in lines.items():
        unit = catalogue[sku]["price"]
        order_lines.append(
            {"sku": sku, "name": catalogue[sku]["name"], "qty": qty, "unit_price": unit, "line_total": unit * qty}
        )
        actions.append(adjust_stock(sku, -qty, expected_price=unit))
        actions.append(put_movement(movement(sku, qty, OUT, "order", ref=order_id)))

    ts = now_ms()
    order = {
        "id": order_id,
        "status": "PLACED",
        "lines": order_lines,
        "total": sum((line["line_total"] for line in order_lines), Decimal("0")),
        "created": ts,
        "updated": ts,
        "history": [{"status": "PLACED", "ts": ts}],
    }
    actions.append(
        {
            "Put": {
                "TableName": ORDERS_TABLE,
                "Item": serialize(order),
                "ConditionExpression": "attribute_not_exists(id)",
            }
        }
    )

    try:
        client().transact_write_items(TransactItems=actions)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        raise _explain_failed_order(lines, catalogue) from exc
    return order


def _explain_failed_order(lines: dict[str, int], priced: dict[str, dict[str, Any]]) -> ApiError:
    """The transaction was cancelled; re-read the items to say exactly why."""
    current = _fetch_items(list(lines))
    problems = []
    for sku, qty in lines.items():
        item = current.get(sku)
        if item is None:
            problems.append({"sku": sku, "reason": "deleted"})
        elif item["stock"] < qty:
            problems.append({"sku": sku, "reason": "insufficient_stock", "requested": qty, "available": item["stock"]})
        elif item["price"] != priced[sku]["price"]:
            problems.append({"sku": sku, "reason": "price_changed", "price": item["price"]})
    if problems and all(p["reason"] == "insufficient_stock" for p in problems):
        return conflict("INSUFFICIENT_STOCK", "Not enough stock to fulfil the order", problems)
    return conflict("ORDER_CONFLICT", "The order could not be placed; no stock was changed", problems or None)


def update_status(order_id: str, body: dict[str, Any]) -> dict[str, Any]:
    v.reject_unknown(body, {"status"})
    target = body.get("status")
    if target not in TRANSITIONS:
        raise bad_request(f"'status' must be one of: {', '.join(TRANSITIONS)}")

    order = get_order(order_id)
    current = order["status"]
    if target not in TRANSITIONS[current]:
        allowed = sorted(TRANSITIONS[current]) or ["none (terminal state)"]
        raise conflict(
            "INVALID_TRANSITION",
            f"Cannot move an order from {current} to {target}",
            {"allowed": allowed},
        )

    ts = now_ms()
    # Optimistic concurrency: the write only succeeds if nobody else moved the
    # order since we read it.
    update = {
        "Update": {
            "TableName": ORDERS_TABLE,
            "Key": serialize({"id": order_id}),
            "UpdateExpression": "SET #s = :to, updated = :ts, history = list_append(history, :h)",
            "ConditionExpression": "#s = :from",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": serialize(
                {":to": target, ":from": current, ":ts": ts, ":h": [{"status": target, "ts": ts}]}
            ),
        }
    }
    actions = [update]
    if target == "CANCELLED":
        # Cancelling returns the stock, in the same transaction as the status change.
        for line in order["lines"]:
            qty = int(line["qty"])
            actions.append(adjust_stock(line["sku"], qty))
            actions.append(put_movement(movement(line["sku"], qty, IN, "order cancelled", ref=order_id)))

    try:
        client().transact_write_items(TransactItems=actions)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        raise conflict("CONCURRENT_UPDATE", "The order changed while updating; fetch it and retry") from exc
    return get_order(order_id)
