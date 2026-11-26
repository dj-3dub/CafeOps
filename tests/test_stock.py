def test_stock_in_and_out(api, menu):
    status, body = api.post("/stock/in", {"sku": "ESP-001", "qty": 5, "reason": "delivery"})
    assert status == 200
    assert body["item"]["stock"] == 15
    assert body["movement"]["type"] == "IN"

    status, body = api.post("/stock/out", {"sku": "ESP-001", "qty": 3, "reason": "waste"})
    assert status == 200
    assert body["item"]["stock"] == 12


def test_stock_cannot_go_negative(api, menu):
    status, body = api.post("/stock/out", {"sku": "ESP-001", "qty": 11})
    assert status == 409
    assert body["error"]["details"] == {"sku": "ESP-001", "requested": 11, "available": 10}
    assert api.get("/items/ESP-001")[1]["stock"] == 10


def test_stock_in_unknown_item_is_404_not_a_phantom_item(api):
    status, _ = api.post("/stock/in", {"sku": "NEW-001", "qty": 5})
    assert status == 404
    assert api.get("/items/NEW-001")[0] == 404


def test_failed_move_writes_no_movement(api, menu):
    api.post("/stock/out", {"sku": "ESP-001", "qty": 999})
    _, moves = api.get("/stock/movements", query={"sku": "ESP-001"})
    assert len(moves) == 1  # only the initial stock movement


def test_movements_newest_first_with_limit(api, menu, monkeypatch):
    clock = iter(range(2_000_000_000_000, 2_000_000_000_100))
    monkeypatch.setattr("common.ledger.now_ms", lambda: next(clock))
    api.post("/stock/in", {"sku": "ESP-001", "qty": 1, "reason": "first"})
    api.post("/stock/in", {"sku": "ESP-001", "qty": 2, "reason": "second"})
    status, moves = api.get("/stock/movements", query={"sku": "ESP-001", "limit": "2"})
    assert status == 200
    assert [m["reason"] for m in moves] == ["second", "first"]


def test_stock_validation(api, menu):
    assert api.post("/stock/in", {"sku": "ESP-001", "qty": -1})[0] == 400
    assert api.post("/stock/in", {"sku": "ESP-001", "qty": "5"})[0] == 400
    assert api.post("/stock/in", {"qty": 1})[0] == 400
    assert api.get("/stock/movements")[0] == 400
    assert api.get("/stock/movements", query={"sku": "ESP-001", "limit": "0"})[0] == 400
    assert api.call("GET", "/stock/in")[0] == 405
    assert api.call("POST", "/stock/elsewhere")[0] == 404
