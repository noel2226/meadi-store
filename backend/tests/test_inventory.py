"""Inventory API behavior against disposable test databases only."""

from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def book_data():
    return {
        "slug": "inventory-poems",
        "title_en": "Inventory Poems",
        "title_ti": "ግጥምታት ዕቃ",
        "author_en": "Selam",
        "author_ti": "ሰላም",
        "description_en": "A book of poems.",
        "description_ti": "መጽሓፍ ግጥሚ።",
        "book_format": "physical",
        "category": "poetry",
        "price_ugx": "24000.00",
        "price_usd": "7.50",
        "stock_quantity": 3,
    }


def add_book(admin_client, book_data, **changes):
    response = admin_client.post("/api/books", json=book_data | changes)
    assert response.status_code == 201, response.text
    return response.json


def inventory_path(book):
    return f"/api/admin/inventory/{book['id']}"


def movement_page(admin_client, **filters):
    response = admin_client.get("/api/admin/inventory/movements", query_string=filters)
    assert response.status_code == 200, response.text
    return response.json


def test_inventory_overview_search_and_stock_status(admin_client, book_data):
    low = add_book(admin_client, book_data)
    empty = add_book(
        admin_client, book_data, slug="empty-book", title_en="Empty Book",
        title_ti="ባዶ መጽሓፍ", stock_quantity=0, is_active=False,
    )
    stocked = add_book(
        admin_client, book_data, slug="stocked-book", title_en="Stocked Book",
        title_ti="ዝተኣከበ መጽሓፍ", stock_quantity=12,
    )

    response = admin_client.get("/api/admin/inventory")
    assert response.status_code == 200, response.text
    rows = {row["book_id"]: row for row in response.json}
    assert set(rows) == {low["id"], empty["id"], stocked["id"]}
    for item in (low, empty, stocked):
        row = rows[item["id"]]
        assert row["stock_quantity"] == item["stock_quantity"]
        assert row["low_stock_threshold"] >= 0
        assert row["last_updated"] is not None
    assert rows[empty["id"]]["status"] == "out_of_stock"
    assert rows[low["id"]]["status"] == "low_stock"
    assert rows[stocked["id"]]["status"] == "in_stock"
    assert admin_client.get(inventory_path(empty)).json["status"] == "out_of_stock"

    for status, expected in (
        ("low_stock", low["id"]),
        ("out_of_stock", empty["id"]),
        ("in_stock", stocked["id"]),
    ):
        listed = admin_client.get("/api/admin/inventory", query_string={"status": status})
        assert listed.status_code == 200, listed.text
        assert [row["book_id"] for row in listed.json] == [expected]
    search = admin_client.get("/api/admin/inventory", query_string={"search": "ባዶ"})
    assert search.status_code == 200
    assert [row["book_id"] for row in search.json] == [empty["id"]]


def test_adjustments_and_attributed_movement_history(admin_client, book_data):
    book = add_book(admin_client, book_data)
    path = inventory_path(book)
    expected_stock = 3
    for action, quantity, new_stock, changed in (
        ("increase", 4, 7, 4),
        ("decrease", 2, 5, -2),
        ("set", 1, 1, -4),
    ):
        response = admin_client.post(path + "/adjust", json={
            "action": action, "quantity": quantity,
            "reason": "inventory count", "notes": "Checked by hand",
        })
        assert response.status_code == 200, response.text
        assert response.json["stock_quantity"] == new_stock
        assert response.json["last_updated"]
        expected_stock = new_stock
        assert admin_client.get("/api/books/" + book["slug"]).json["stock_quantity"] == expected_stock

        history = movement_page(admin_client, book_id=book["id"])
        matching = [item for item in history["items"] if item["movement_type"] == action]
        assert len(matching) == 1
        movement = matching[0]
        assert movement["book_id"] == book["id"]
        assert movement["book_title_en"] == book["title_en"]
        assert movement["previous_quantity"] == new_stock - changed
        assert movement["change_quantity"] == changed
        assert movement["new_quantity"] == new_stock
        assert movement["reason"] == "inventory count"
        assert movement["notes"] == "Checked by hand"
        assert movement["administrator"]
        assert movement["created_at"]

    history = movement_page(admin_client, book_id=book["id"], limit=2, offset=0)
    assert history["total"] >= 4  # Creation with initial stock is also recorded.
    assert len(history["items"]) == 2
    assert movement_page(admin_client, book_id=book["id"], limit=2, offset=2)["items"]


@pytest.mark.parametrize("payload", [
    {"action": "increase", "quantity": 0, "reason": "count"},
    {"action": "decrease", "quantity": 0, "reason": "count"},
    {"action": "increase", "quantity": -1, "reason": "count"},
    {"action": "increase", "quantity": 2147483648, "reason": "count"},
    {"action": "decrease", "quantity": 4, "reason": "count"},
    {"action": "set", "quantity": -1, "reason": "count"},
    {"action": "transfer", "quantity": 1, "reason": "count"},
    {"action": "increase", "quantity": 1, "reason": ""},
])
def test_bad_adjustments_do_not_change_stock_or_history(admin_client, book_data, payload):
    book = add_book(admin_client, book_data)
    path = inventory_path(book)
    before = movement_page(admin_client, book_id=book["id"])["total"]
    response = admin_client.post(path + "/adjust", json=payload)
    assert response.status_code in {400, 409, 422}, response.text
    assert admin_client.get(path).json["stock_quantity"] == 3
    assert movement_page(admin_client, book_id=book["id"])["total"] == before


def test_threshold_updates_and_validation(admin_client, book_data):
    book = add_book(admin_client, book_data, stock_quantity=4)
    path = inventory_path(book)
    updated = admin_client.patch(path + "/threshold", json={"low_stock_threshold": 2})
    assert updated.status_code == 200, updated.text
    assert updated.json["low_stock_threshold"] == 2
    assert updated.json["status"] == "in_stock"
    assert admin_client.get(path).json["status"] == "in_stock"
    for invalid in (-1, 2147483648, "not an integer", None):
        response = admin_client.patch(path + "/threshold", json={"low_stock_threshold": invalid})
        assert response.status_code == 422
        assert admin_client.get(path).json["low_stock_threshold"] == 2


def test_legacy_book_patch_is_audited_and_delete_is_restricted(admin_client, book_data):
    book = add_book(admin_client, book_data)
    path = inventory_path(book)
    before = movement_page(admin_client, book_id=book["id"])["total"]
    changed = admin_client.patch(f"/api/books/{book['id']}", json={"stock_quantity": 9, "title_en": "Renamed"})
    assert changed.status_code == 200, changed.text
    assert changed.json["stock_quantity"] == 9
    history = movement_page(admin_client, book_id=book["id"])
    assert history["total"] == before + 1
    assert any(item["previous_quantity"] == 3 and item["new_quantity"] == 9
               and item["change_quantity"] == 6 for item in history["items"])

    deactivated = admin_client.patch(f"/api/books/{book['id']}", json={"is_active": False})
    assert deactivated.status_code == 200
    assert movement_page(admin_client, book_id=book["id"])["total"] == before + 1
    refused = admin_client.delete(f"/api/books/{book['id']}")
    assert refused.status_code == 409
    assert admin_client.get(path).json["stock_quantity"] == 9
    assert movement_page(admin_client, book_id=book["id"])["total"] == before + 1


def test_inventory_requires_admin_and_cookie_csrf(client, provision_user, book_data):
    password, token = provision_user(client, "inventory-operator", "admin")
    admin = client.application.test_client(use_cookies=False)
    book = admin.post("/api/books", headers={"Authorization": f"Bearer {token}"}, json=book_data).json
    path = inventory_path(book)

    anonymous = client.application.test_client(use_cookies=False)
    for method, url, body in (
        ("get", "/api/admin/inventory", None),
        ("get", path, None),
        ("get", "/api/admin/inventory/movements", None),
        ("post", path + "/adjust", {"action": "increase", "quantity": 1, "reason": "count"}),
        ("patch", path + "/threshold", {"low_stock_threshold": 2}),
    ):
        assert getattr(anonymous, method)(url, json=body).status_code == 401

    _, customer_token = provision_user(client, "inventory-reader", "customer")
    customer = client.application.test_client(use_cookies=False)
    headers = {"Authorization": f"Bearer {customer_token}"}
    assert customer.get("/api/admin/inventory", headers=headers).status_code == 403
    assert customer.post(path + "/adjust", json={
        "action": "increase", "quantity": 1, "reason": "count",
    }, headers=headers).status_code == 403

    cookie_client = client.application.test_client()
    login = cookie_client.post("/api/auth/login", json={
        "email": "inventory-operator@example.org", "password": password,
    })
    assert login.status_code == 200
    assert cookie_client.post(path + "/adjust", json={
        "action": "increase", "quantity": 1, "reason": "count",
    }).status_code == 403
    csrf = cookie_client.get_cookie("meadi_csrf").value
    succeeded = cookie_client.post(path + "/adjust", json={
        "action": "increase", "quantity": 1, "reason": "count",
    }, headers={"X-CSRF-Token": csrf})
    assert succeeded.status_code == 200, succeeded.text
    assert succeeded.json["stock_quantity"] == 4


def test_inventory_cross_origin_preflight_uses_dashboard_policy(client):
    origin = "https://dashboard.example"
    response = client.options(
        "/api/admin/inventory/1/adjust",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-csrf-token",
        },
    )
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == origin
    assert response.headers["Access-Control-Allow-Credentials"] == "true"
    assert "x-csrf-token" in response.headers["Access-Control-Allow-Headers"].lower()
    # A CORS preflight grants browser access to attempt the request, never auth.
    assert client.get("/api/admin/inventory", headers={"Origin": origin}).status_code == 401


def test_concurrent_increases_do_not_lose_units(admin_client, book_data, engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("Row locking requires PostgreSQL")
    book = add_book(admin_client, book_data, stock_quantity=0)
    path = inventory_path(book)
    token = admin_client.environ_base["HTTP_AUTHORIZATION"]

    def add_one(_index):
        browser = admin_client.application.test_client(use_cookies=False)
        response = browser.post(path + "/adjust", headers={"Authorization": token}, json={
            "action": "increase", "quantity": 1, "reason": "simultaneous count",
        })
        return response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(add_one, range(2)))
    assert statuses == [200, 200]
    assert admin_client.get(path).json["stock_quantity"] == 2
    history = movement_page(admin_client, book_id=book["id"])
    assert sum(item["change_quantity"] for item in history["items"]) == 2
