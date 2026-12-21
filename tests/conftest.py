"""Shared fixtures: an in-memory DynamoDB (moto) with tables matching Terraform."""

import json
import os
from typing import Any, ClassVar

import boto3
import pytest
from moto import mock_aws

# Keep the tests hermetic: whatever the shell points boto3 at (the emulator's env from
# `make`, or a profile in ~/.aws), requests must go to moto. An endpoint_url in a config
# file would bypass moto just as AWS_ENDPOINT_URL would, so no config file is read.
os.environ.update(
    AWS_DEFAULT_REGION="us-east-1",
    AWS_REGION="us-east-1",
    AWS_ACCESS_KEY_ID="testing",
    AWS_SECRET_ACCESS_KEY="testing",
    AWS_CONFIG_FILE=os.devnull,
    AWS_SHARED_CREDENTIALS_FILE=os.devnull,
    ITEMS_TABLE="Items",
    ORDERS_TABLE="Orders",
    MOVES_TABLE="StockMovements",
)
os.environ.pop("ENDPOINT_URL", None)
os.environ.pop("AWS_ENDPOINT_URL", None)
os.environ.pop("AWS_PROFILE", None)
os.environ.pop("AWS_SESSION_TOKEN", None)
os.environ.pop("AWS_CA_BUNDLE", None)

from common import dynamodb
from handlers import items, orders, stock


def _create_tables() -> None:
    ddb = boto3.client("dynamodb")
    for name, key in (("Items", "sku"), ("Orders", "id")):
        ddb.create_table(
            TableName=name,
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}],
            KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
        )
    ddb.create_table(
        TableName="StockMovements",
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "id", "AttributeType": "S"},
            {"AttributeName": "sku", "AttributeType": "S"},
            {"AttributeName": "ts", "AttributeType": "N"},
        ],
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "sku-ts-index",
                "KeySchema": [
                    {"AttributeName": "sku", "KeyType": "HASH"},
                    {"AttributeName": "ts", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )


@pytest.fixture(autouse=True)
def aws():
    with mock_aws():
        dynamodb.resource.cache_clear()
        dynamodb.client.cache_clear()
        _create_tables()
        yield
    dynamodb.resource.cache_clear()
    dynamodb.client.cache_clear()


class Context:
    aws_request_id = "test-request-id"


class Api:
    """Calls handlers with API Gateway REST (v1) proxy events."""

    HANDLERS: ClassVar = {"items": items.handler, "orders": orders.handler, "stock": stock.handler}

    def call(self, method: str, path: str, body: Any = None, query: dict | None = None, raw: str | None = None):
        parts = path.strip("/").split("/", 1)
        base, proxy = parts[0], (parts[1] if len(parts) > 1 else None)
        event = {
            "httpMethod": method,
            "resource": f"/{base}/{{proxy+}}" if proxy else f"/{base}",
            "path": path,
            "pathParameters": {"proxy": proxy} if proxy else None,
            "queryStringParameters": query,
            "body": raw if raw is not None else (json.dumps(body) if body is not None else None),
        }
        result = self.HANDLERS[base](event, Context())
        payload = json.loads(result["body"]) if result["body"] else None
        return result["statusCode"], payload, result["headers"]

    def get(self, path, **kw):
        return self.call("GET", path, **kw)[:2]

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body, **kw)[:2]

    def put(self, path, body=None, **kw):
        return self.call("PUT", path, body, **kw)[:2]

    def patch(self, path, body=None, **kw):
        return self.call("PATCH", path, body, **kw)[:2]

    def delete(self, path, **kw):
        return self.call("DELETE", path, **kw)[:2]


@pytest.fixture
def api() -> Api:
    return Api()


@pytest.fixture
def menu(api):
    for item in (
        {"sku": "ESP-001", "name": "Espresso", "price": 3.50, "stock": 10},
        {"sku": "LAT-001", "name": "Latte", "price": 4.75, "stock": 5},
    ):
        status, _ = api.post("/items", item)
        assert status == 201
