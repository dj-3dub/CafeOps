"""DynamoDB access shared by every handler.

Clients are created lazily and cached per container, so they are reused across
warm Lambda invocations but are not built at import time (which keeps imports
cheap and lets tests swap in moto before the first call).
"""

import os
from decimal import Decimal
from functools import cache
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()


def _endpoint() -> str | None:
    # In Lambda the default endpoint is right, on AWS and on AWS Emulator (which
    # routes a function's AWS calls to itself without setting any variable).
    # Outside Lambda, boto3 honours AWS_ENDPOINT_URL natively; ENDPOINT_URL is an
    # explicit override for scripts and debugging.
    return os.environ.get("ENDPOINT_URL") or None


@cache
def resource():
    return boto3.resource("dynamodb", endpoint_url=_endpoint())


@cache
def client():
    return boto3.client("dynamodb", endpoint_url=_endpoint())


def table(name: str):
    return resource().Table(name)


def scan_all(name: str) -> list[dict[str, Any]]:
    """Scan every page of a table. Fine at demo scale; see docs/architecture.md."""
    tbl = table(name)
    kwargs: dict[str, Any] = {}
    items: list[dict[str, Any]] = []
    while True:
        page = tbl.scan(**kwargs)
        items.extend(page.get("Items", []))
        if "LastEvaluatedKey" not in page:
            return items
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def serialize(item: dict[str, Any]) -> dict[str, Any]:
    """Python dict -> low-level DynamoDB attribute map (for transact_write_items)."""
    return {k: _serializer.serialize(v) for k, v in item.items()}


def deserialize(item: dict[str, Any]) -> dict[str, Any]:
    return {k: _deserializer.deserialize(v) for k, v in item.items()}


def to_json_number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)
