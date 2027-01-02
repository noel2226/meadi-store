"""Customer cart ownership, pricing, stock validation and guest merge."""

from werkzeug.http import parse_cookie

import pytest
from sqlmodel import Session, select

from app.core.auth import issue_csrf_token
from app.models.book import Book
from app.models.cart import ShoppingCart, ShoppingCartItem


@pytest.fixture
def book():
    return {
        "slug": "cart-stories", "title_en": "Cart Stories", "title_ti": "መጽሓፍ",
        "author_en": "Reader", "author_ti": "ደራሲ", "description_en": "Stories.",
        "description_ti": "ዛንታታት።", "book_format": "physical", "category": "fiction",
        "price_ugx": "36000.00", "price_usd": "10.00", "stock_quantity": 3,
    }


def add_book(client, payload):
    response = client.post("/api/books", json=payload)
    assert response.status_code == 201, response.text
    return response.json


def login_customer(client, provision_user, email):
    password, token = provision_user(client, email, "customer")
    login_client = client.application.test_client(use_cookies=False)
    response = login_client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {token}", "X-CSRF-Token": issue_csrf_token(parse_cookie(response.headers["Set-Cookie"])["meadi_session"])}


def test_guest_merge_persistence_current_pricing_currency_and_stock(client, admin_client, engine, book, provision_user):
    record = add_book(admin_client, book)
    headers = login_customer(client, provision_user, "cart-reader@example.org")
    path = "/api/customer/cart"
    assert client.get(path, headers=headers).json == {
        "id": 1, "currency": "UGX", "items": [], "item_count": 0, "subtotal": "0"
    }
    payload = {"currency": "UGX", "merge_id": "guest-cart-id-000001", "items": [{"book_id": record["id"], "quantity": 1}]}
    merged = client.post(path + "/merge", json=payload, headers=headers)
    assert merged.status_code == 200
    assert merged.json["item_count"] == 1 and merged.json["subtotal"] == "36000.00"
    duplicate = client.post(path + "/merge", json=payload, headers=headers)
    assert duplicate.status_code == 200 and duplicate.json["items"][0]["quantity"] == 1
    second_merge = payload | {"merge_id": "guest-cart-id-000002"}
    assert client.post(path + "/merge", json=second_merge, headers=headers).json["items"][0]["quantity"] == 2
    changed = client.patch(path + "/currency", json={"currency": "USD"}, headers=headers)
    assert changed.status_code == 200 and changed.json["subtotal"] == "20.00"
    item_id = changed.json["items"][0]["id"]
    over_stock = client.patch(f"{path}/items/{item_id}", json={"quantity": 4}, headers=headers)
    assert over_stock.status_code == 409
    updated = client.patch(f"{path}/items/{item_id}", json={"quantity": 3}, headers=headers)
    assert updated.status_code == 200 and updated.json["subtotal"] == "30.00"
    assert client.get(path, headers=headers).json["item_count"] == 3
    with Session(engine) as session:
        stored_book = session.get(Book, record["id"])
        cart = session.exec(select(ShoppingCart)).one()
        cart_item = session.exec(select(ShoppingCartItem)).one()
        assert stored_book.stock_quantity == book["stock_quantity"]
        assert cart_item.quantity == 3 and cart.currency == "USD"


def test_customer_cart_ownership_and_validation(client, admin_client, book, provision_user):
    record = add_book(admin_client, book)
    first = login_customer(client, provision_user, "first-cart@example.org")
    second = login_customer(client, provision_user, "second-cart@example.org")
    path = "/api/customer/cart"
    created = client.post(path + "/items", json={"book_id": record["id"], "quantity": 1}, headers=first)
    assert created.status_code == 200
    item_id = created.json["items"][0]["id"]
    assert client.patch(f"{path}/items/{item_id}", json={"quantity": 2}, headers=second).status_code == 404
    assert client.delete(f"{path}/items/{item_id}", headers=second).status_code == 404
    assert client.post(path + "/items", json={"book_id": record["id"], "quantity": 0}, headers=first).status_code == 422
    assert client.post(path + "/items", json={"book_id": record["id"], "quantity": 99}, headers=first).status_code == 409
    assert client.get(path).status_code == 403
    assert client.get("/api/customer/cart", headers={"Authorization": admin_client.environ_base["HTTP_AUTHORIZATION"]}).status_code == 403
    assert client.delete(path, headers=first).status_code == 200
    assert client.get(path, headers=first).json["items"] == []


def test_inactive_books_and_currency_switch_are_handled(client, admin_client, book, provision_user):
    record = add_book(admin_client, book)
    headers = login_customer(client, provision_user, "currency-cart@example.org")
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 1}, headers=headers).status_code == 200
    currency = client.patch("/api/customer/cart/currency", json={"currency": "USD"}, headers=headers)
    assert currency.status_code == 200 and currency.json["subtotal"] == "10.00"
    assert client.patch(f"/api/books/{record['id']}", json={"is_active": False}, headers={"Authorization": admin_client.environ_base["HTTP_AUTHORIZATION"]}).status_code == 200
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 1}, headers=headers).status_code == 409

