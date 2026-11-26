import pytest


def stock_of(api, sku):
    return api.get(f"/items/{sku}")[1]["stock"]


def place(api, *lines):
    return api.post("/orders", {"items": [{"sku": s, "qty": q} for s, q in lines]})


def test_place_order_prices_and_decrements(api, menu):
    status, order = place(api, ("ESP-001", 2), ("LAT-001", 1))
    assert status == 201
    assert order["status"] == "PLACED"
    assert order["total"] == pytest.approx(3.5 * 2 + 4.75)
    assert {line["sku"]: line["unit_price"] for line in order["lines"]} == {"ESP-001": 3.5, "LAT-001": 4.75}
    assert stock_of(api, "ESP-001") == 8
    assert stock_of(api, "LAT-001") == 4

    _, moves = api.get("/stock/movements", query={"sku": "ESP-001"})
    assert moves[0]["type"] == "OUT" and moves[0]["ref"] == order["id"]


def test_order_is_all_or_nothing(api, menu):
    # Espresso line is fine, latte line exceeds stock: neither may change.
    status, body = place(api, ("ESP-001", 2), ("LAT-001", 50))
    assert status == 409
    assert body["error"]["code"] == "INSUFFICIENT_STOCK"
    assert body["error"]["details"] == [
        {"sku": "LAT-001", "reason": "insufficient_stock", "requested": 50, "available": 5}
    ]
    assert stock_of(api, "ESP-001") == 10
    assert stock_of(api, "LAT-001") == 5
    assert api.get("/orders")[1] == []


def test_duplicate_lines_are_merged(api, menu):
    status, order = place(api, ("ESP-001", 1), ("ESP-001", 2))
    assert status == 201
    assert [(line["sku"], line["qty"]) for line in order["lines"]] == [("ESP-001", 3)]
    assert stock_of(api, "ESP-001") == 7


def test_unknown_sku(api, menu):
    status, body = place(api, ("ESP-001", 1), ("XXX-999", 1))
    assert status == 404
    assert body["error"]["details"] == {"skus": ["XXX-999"]}
    assert stock_of(api, "ESP-001") == 10


@pytest.mark.parametrize(
    "payload",
    [{}, {"items": []}, {"items": [{"sku": "ESP-001"}]}, {"items": [{"sku": "ESP-001", "qty": 0}]}, {"items": "x"}],
)
def test_invalid_orders(api, menu, payload):
    assert api.post("/orders", payload)[0] == 400


def test_status_lifecycle(api, menu):
    _, order = place(api, ("ESP-001", 1))
    path = f"/orders/{order['id']}"
    for status in ("PREPARING", "READY", "COMPLETED"):
        code, body = api.patch(path, {"status": status})
        assert code == 200 and body["status"] == status
    assert [h["status"] for h in body["history"]] == ["PLACED", "PREPARING", "READY", "COMPLETED"]

    code, body = api.patch(path, {"status": "CANCELLED"})
    assert code == 409
    assert body["error"]["code"] == "INVALID_TRANSITION"


def test_cannot_skip_states(api, menu):
    _, order = place(api, ("ESP-001", 1))
    code, body = api.patch(f"/orders/{order['id']}", {"status": "COMPLETED"})
    assert code == 409
    assert body["error"]["details"] == {"allowed": ["CANCELLED", "PREPARING"]}


def test_cancel_restocks(api, menu):
    _, order = place(api, ("ESP-001", 4))
    assert stock_of(api, "ESP-001") == 6
    code, body = api.patch(f"/orders/{order['id']}", {"status": "CANCELLED"})
    assert code == 200 and body["status"] == "CANCELLED"
    assert stock_of(api, "ESP-001") == 10
    _, moves = api.get("/stock/movements", query={"sku": "ESP-001"})
    assert moves[0]["reason"] == "order cancelled" and moves[0]["type"] == "IN"


def test_list_and_filter_orders(api, menu):
    _, first = place(api, ("ESP-001", 1))
    place(api, ("LAT-001", 1))
    api.patch(f"/orders/{first['id']}", {"status": "PREPARING"})
    assert len(api.get("/orders")[1]) == 2
    _, preparing = api.get("/orders", query={"status": "PREPARING"})
    assert [o["id"] for o in preparing] == [first["id"]]
    assert api.get("/orders", query={"status": "BOGUS"})[0] == 400


def test_get_order_errors(api):
    assert api.get("/orders/not-a-uuid")[0] == 400
    assert api.get("/orders/00000000-0000-0000-0000-000000000000")[0] == 404
