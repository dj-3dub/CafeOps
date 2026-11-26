def test_create_and_get_item(api):
    status, body = api.post("/items", {"sku": "ESP-001", "name": "Espresso", "price": 3.5, "stock": 10})
    assert status == 201
    assert body["price"] == 3.5 and body["stock"] == 10

    status, body = api.get("/items/ESP-001")
    assert status == 200
    assert body["name"] == "Espresso"


def test_create_records_initial_stock_movement(api):
    api.post("/items", {"sku": "ESP-001", "name": "Espresso", "price": 3.5, "stock": 10})
    status, moves = api.get("/stock/movements", query={"sku": "ESP-001"})
    assert status == 200
    assert [(m["type"], m["qty"], m["reason"]) for m in moves] == [("IN", 10, "initial stock")]


def test_duplicate_sku_is_conflict(api, menu):
    status, body = api.post("/items", {"sku": "ESP-001", "name": "Again", "price": 1, "stock": 1})
    assert status == 409
    assert body["error"]["code"] == "ALREADY_EXISTS"


def test_list_items_sorted(api, menu):
    status, body = api.get("/items")
    assert status == 200
    assert [i["sku"] for i in body] == ["ESP-001", "LAT-001"]


def test_update_name_and_price(api, menu):
    status, body = api.put("/items/ESP-001", {"name": "Double Espresso", "price": "3.95"})
    assert status == 200
    assert body["name"] == "Double Espresso" and body["price"] == 3.95


def test_update_cannot_set_stock(api, menu):
    status, body = api.put("/items/ESP-001", {"stock": 999})
    assert status == 400
    assert "/stock" in body["error"]["message"]


def test_update_missing_item_does_not_create_it(api):
    status, _ = api.put("/items/NOPE-001", {"name": "Ghost"})
    assert status == 404
    assert api.get("/items/NOPE-001")[0] == 404


def test_delete_item(api, menu):
    status, body = api.delete("/items/ESP-001")
    assert status == 204 and body is None
    assert api.get("/items/ESP-001")[0] == 404
    assert api.delete("/items/ESP-001")[0] == 404


def test_validation_errors(api):
    cases = [
        {"sku": "esp", "name": "x", "price": 1},  # lowercase sku
        {"sku": "ESP-001", "name": "", "price": 1},  # empty name
        {"sku": "ESP-001", "name": "x", "price": -1},  # negative price
        {"sku": "ESP-001", "name": "x", "price": 1.999},  # too many decimals
        {"sku": "ESP-001", "name": "x", "price": 1, "stock": 1.5},  # fractional stock
        {"sku": "ESP-001", "name": "x", "price": 1, "colour": "red"},  # unknown field
        {"sku": "ESP-001", "name": "x"},  # missing price
    ]
    for payload in cases:
        status, body = api.post("/items", payload)
        assert status == 400, payload
        assert body["error"]["code"] == "VALIDATION_ERROR"


def test_malformed_json_is_400(api):
    status, body = api.post("/items", raw="{not json")
    assert status == 400
    assert "not valid JSON" in body["error"]["message"]


def test_method_not_allowed_and_unknown_route(api):
    assert api.call("PATCH", "/items")[0] == 405
    assert api.call("PATCH", "/items/ESP-001")[0] == 405


def test_cors_preflight_and_headers(api):
    status, body, headers = api.call("OPTIONS", "/items")
    assert status == 204 and body is None
    assert headers["Access-Control-Allow-Origin"] == "*"
    _, _, headers = api.call("GET", "/items")
    assert headers["X-Request-Id"] == "test-request-id"


def test_base64_encoded_body_is_decoded(api):
    import base64
    import json

    from conftest import Context

    from handlers import items

    payload = {"sku": "B64-001", "name": "Encoded", "price": 1, "stock": 1}
    event = {
        "httpMethod": "POST",
        "resource": "/items",
        "body": base64.b64encode(json.dumps(payload).encode()).decode(),
        "isBase64Encoded": True,
    }
    assert items.handler(event, Context())["statusCode"] == 201

    event["body"] = "!!not base64!!"
    result = items.handler(event, Context())
    assert result["statusCode"] == 400
