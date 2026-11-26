"""Items: the menu catalogue (SKU, name, price, current stock).

Routes
  GET    /items           list all items
  POST   /items           create an item (records an initial IN movement)
  GET    /items/{sku}     fetch one item
  PUT    /items/{sku}     update name and/or price
  DELETE /items/{sku}     delete an item

Stock is read-only here: it changes only through /stock and /orders, so every
change is in the ledger.
"""

from typing import Any

from botocore.exceptions import ClientError

from common import validation as v
from common.dynamodb import client, scan_all, serialize, table
from common.http import (
    Request,
    api_handler,
    bad_request,
    conflict,
    is_conditional_failure,
    method_not_allowed,
    not_found,
)
from common.ledger import IN, ITEMS_TABLE, movement, now_ms, put_movement


def route(req: Request) -> tuple[int, Any]:
    if req.resource == "/items":
        if req.method == "GET":
            return 200, list_items()
        if req.method == "POST":
            return 201, create_item(req.json())
        raise method_not_allowed(req)

    if req.resource == "/items/{proxy+}":
        sku = v.sku(req.proxy, field="sku (path)")
        if req.method == "GET":
            return 200, get_item(sku)
        if req.method == "PUT":
            return 200, update_item(sku, req.json())
        if req.method == "DELETE":
            delete_item(sku)
            return 204, None
        raise method_not_allowed(req)

    raise not_found("Route not found")


handler = api_handler(route)


def list_items() -> list[dict[str, Any]]:
    return sorted(scan_all(ITEMS_TABLE), key=lambda item: item["sku"])


def get_item(sku: str) -> dict[str, Any]:
    item = table(ITEMS_TABLE).get_item(Key={"sku": sku}).get("Item")
    if not item:
        raise not_found(f"Item {sku} not found")
    return item


def create_item(body: dict[str, Any]) -> dict[str, Any]:
    v.reject_unknown(body, {"sku", "name", "price", "stock"})
    for key in ("sku", "name", "price"):
        if key not in body:
            raise bad_request(f"Missing field: {key}")
    sku = v.sku(body["sku"])
    initial = v.quantity(body.get("stock", 0), field="stock", allow_zero=True)
    ts = now_ms()
    item = {
        "sku": sku,
        "name": v.name(body["name"]),
        "price": v.price(body["price"]),
        "stock": initial,
        "created": ts,
        "updated": ts,
    }

    # Item and its opening-stock movement are written in one transaction.
    actions: list[dict[str, Any]] = [
        {
            "Put": {
                "TableName": ITEMS_TABLE,
                "Item": serialize(item),
                "ConditionExpression": "attribute_not_exists(sku)",
            }
        }
    ]
    if initial:
        actions.append(put_movement(movement(sku, initial, IN, "initial stock")))
    try:
        client().transact_write_items(TransactItems=actions)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "TransactionCanceledException":
            raise conflict("ALREADY_EXISTS", f"Item {sku} already exists") from exc
        raise
    return item


def update_item(sku: str, body: dict[str, Any]) -> dict[str, Any]:
    if "stock" in body:
        raise bad_request("Stock cannot be set directly; use POST /stock/in or /stock/out")
    v.reject_unknown(body, {"name", "price"})
    updates: dict[str, Any] = {}
    if "name" in body:
        updates["name"] = v.name(body["name"])
    if "price" in body:
        updates["price"] = v.price(body["price"])
    if not updates:
        raise bad_request("Provide at least one of: name, price")
    updates["updated"] = now_ms()

    try:
        result = table(ITEMS_TABLE).update_item(
            Key={"sku": sku},
            UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in updates),
            ConditionExpression="attribute_exists(sku)",
            ExpressionAttributeNames={f"#{k}": k for k in updates},
            ExpressionAttributeValues={f":{k}": val for k, val in updates.items()},
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if is_conditional_failure(exc):
            raise not_found(f"Item {sku} not found") from exc
        raise
    return result["Attributes"]


def delete_item(sku: str) -> None:
    try:
        table(ITEMS_TABLE).delete_item(Key={"sku": sku}, ConditionExpression="attribute_exists(sku)")
    except ClientError as exc:
        if is_conditional_failure(exc):
            raise not_found(f"Item {sku} not found") from exc
        raise
