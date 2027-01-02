from decimal import Decimal

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app import create_app
from app.core.config import Settings
from app.models.book import Book


@pytest.fixture
def book():
    return {
        "slug": "stories-from-home",
        "title_en": "Stories from Home",
        "title_ti": "ዛንታታት ካብ ገዛ",
        "author_en": "Selam Tesfay",
        "author_ti": "ሰላም ተስፋይ",
        "description_en": "A collection of short stories.",
        "description_ti": "እኩብ ሓጸርቲ ዛንታታት። 📚",
        "book_format": "physical",
        "category": "fiction",
        "price_ugx": 36000,
        "price_usd": "10.00",
        "stock_quantity": 3,
    }


def test_health_and_docs(client):
    assert client.get("/api/health").json == {"status": "ok"}
    docs = client.get("/docs", follow_redirects=True)
    assert docs.status_code == 200 and "swagger" in docs.text.lower()
    spec = client.get("/openapi.json").json
    assert spec["info"]["title"] == "Meadi Store API"
    assert {"get", "post"} <= spec["paths"]["/api/books"].keys()
    item = spec["paths"]["/api/books/{identifier}"]
    assert {"get", "patch", "delete"} <= item.keys()
    assert item["get"]["parameters"][0]["schema"]["type"] == "string"
    assert item["patch"]["parameters"][0]["schema"]["type"] == "integer"
    patch_body = item["patch"]["requestBody"]["content"]["application/json"]
    assert patch_body["example"] == {"stock_quantity": 9}
    paths = spec["paths"]
    assert not paths["/api/books"]["get"].get("security")
    for operation in (paths["/api/books"]["post"], item["patch"], item["delete"], paths["/api/admin/books"]["get"]):
        assert operation["security"]
        assert {"401", "403"} <= operation["responses"].keys()


def test_catalog_round_trip(admin_client, book):
    assert admin_client.get("/api/books").json == []
    response = admin_client.post("/api/books", json=book)
    assert response.status_code == 201, response.text
    record = response.json
    assert record["description_ti"] == book["description_ti"]
    assert record["id"] > 0 and record["created_at"]
    assert Decimal(str(record["price_usd"])) == Decimal("10.00")
    item = f"/api/books/{record['id']}"
    slug = "/api/books/" + record["slug"]
    assert admin_client.get(slug).json == record
    for term in ("stories", "ዛንታ", "SELAM", "ተስፋይ"):
        assert admin_client.get("/api/books", query_string={"search": term, "category": "fiction"}).json == [record]
    for query in ({"category": "poetry"}, {"search": "%"}, {"search": "_"}):
        assert admin_client.get("/api/books", query_string=query).json == []
    duplicate = admin_client.post("/api/books", json=book)
    assert duplicate.status_code == 409 and "detail" in duplicate.json
    updated = admin_client.patch(item, json={"title_ti": "ዛንታ", "stock_quantity": 0, "price_usd": "8.99"})
    assert updated.status_code == 200
    assert updated.json["title_en"] == record["title_en"] and updated.json["title_ti"] == "ዛንታ"
    assert updated.json["stock_quantity"] == 0 and updated.json["price_usd"] == "8.99"
    hidden = admin_client.patch(item, json={"is_active": False})
    assert hidden.status_code == 200
    assert admin_client.get("/api/books").json == [] and admin_client.get(slug).status_code == 404
    assert admin_client.delete(item).status_code == 409
    assert admin_client.get("/api/admin/books").json == [hidden.json]
    assert admin_client.patch(item, json={"is_active": True}).status_code == 200


@pytest.mark.parametrize("invalid", [
    {"book_format": "scroll"}, {"slug": "two/parts"}, {"stock_quantity": -1},
    {"price_usd": "1.999"}, {"title_ti": ""}, {"description_ti": "ሀ" * 21846},
])
def test_invalid_create(admin_client, book, invalid):
    response = admin_client.post("/api/books", json=book | invalid)
    assert response.status_code == 422 and response.json["detail"]
    assert admin_client.get("/api/books").json == []


@pytest.mark.parametrize("changes", [
    {"stock_quantity": 9}, {"is_active": True}, {"slug": "ግጥሚ-2"},
    {"category": "history"}, {"book_format": "physical"}, {"pages": 1}, {"pages": None},
    {"cover_image_url": "https://example.org/new.jpg"}, {"cover_image_url": None}, {},
])
def test_single_field_patch_preserves_entire_book(admin_client, changes):
    # Distinct values make accidental use of creation defaults or examples visible.
    created = admin_client.post("/api/books", json={
        "slug": "poems-of-the-sea",
        "title_en": "Poems of the Sea", "title_ti": "ግጥምታት ባሕሪ",
        "author_en": "Dawit", "author_ti": "ዳዊት",
        "description_en": "Poems about the coast.", "description_ti": "ግጥምታት ብዛዕባ ባሕሪ።",
        "book_format": "ebook", "pages": 73, "category": "poetry",
        "price_ugx": "28900.00", "price_usd": "7.85", "stock_quantity": 17,
        "cover_image_url": "https://example.org/covers/sea.jpg", "is_active": False,
    })
    assert created.status_code == 201, created.text
    expected = created.json | changes
    updated = admin_client.patch(f"/api/books/{created.json['id']}", json=changes)
    assert updated.status_code == 200, updated.text
    assert updated.json == expected
    # A separate admin request reads the committed row, including when still inactive.
    assert admin_client.get("/api/admin/books").json == [expected]


def test_partial_update_validation(admin_client, book):
    record = admin_client.post("/api/books", json=book).json
    for changes in (
        {"title_ti": None}, {"stock_quantity": -1}, {"slug": "two/parts"}, {"slug": ""},
        {"slug": None}, {"slug": "s" * 192}, {"category": None}, {"category": ""},
        {"category": "c" * 101}, {"book_format": None}, {"book_format": "audio"},
        {"pages": 0}, {"pages": 2147483648}, {"cover_image_url": "x" * 2049},
        {"id": 123}, {"created_at": "2020-01-01T00:00:00Z"},
        {"stock_quantity": 9, "price_usd": "1.999"},
    ):
        assert admin_client.patch(f"/api/books/{record['id']}", json=changes).status_code == 422
    assert admin_client.get("/api/books/" + book["slug"]).json == record


def test_patch_slug_conflict_is_atomic_and_rename_moves_public_lookup(admin_client, book):
    original = admin_client.post("/api/books", json=book).json
    reserved = admin_client.post("/api/books", json=book | {"slug": "reserved", "is_active": False}).json
    item = f"/api/books/{original['id']}"

    conflict = admin_client.patch(item, json={"slug": reserved["slug"], "stock_quantity": 0})
    assert conflict.status_code == 409
    assert conflict.json["detail"] == "Book slug already exists"
    assert admin_client.get("/api/admin/books").json == [original, reserved]

    unchanged = admin_client.patch(item, json={"slug": original["slug"]})
    assert unchanged.status_code == 200 and unchanged.json == original
    changes = {"slug": "new-name", "category": "poetry", "price_usd": "9.50"}
    renamed = admin_client.patch(item, json=changes)
    assert renamed.status_code == 200 and renamed.json == original | changes
    assert admin_client.get("/api/books/" + original["slug"]).status_code == 404
    assert admin_client.get("/api/books/new-name").json == renamed.json


def test_write_requires_json_content_type(admin_client):
    response = admin_client.post("/api/books", data="{}", content_type="text/plain")
    assert response.status_code == 415
    assert admin_client.post("/api/books", data="{bad", content_type="application/json").status_code == 400


def test_cors(client):
    headers = {"Origin": "https://dashboard.example", "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "Authorization, Content-Type"}
    storefront = headers | {"Origin": "https://store.example"}
    dashboard = client.options("/api/books", headers=headers)
    assert dashboard.headers["Access-Control-Allow-Origin"] == headers["Origin"]
    assert "POST" in dashboard.headers["Access-Control-Allow-Methods"]
    assert "authorization" in dashboard.headers["Access-Control-Allow-Headers"].lower()
    assert "POST" not in client.options("/api/books", headers=storefront).headers.get("Access-Control-Allow-Methods", "")
    assert "Access-Control-Allow-Origin" not in client.get("/api/admin/books", headers=storefront).headers
    for path in ("register", "login", "logout", "password-reset/request", "password-reset/confirm"):
        for frontend in (headers, storefront):
            allowed = client.options(f"/api/auth/{path}", headers=frontend)
            assert allowed.status_code == 200
            assert allowed.headers["Access-Control-Allow-Origin"] == frontend["Origin"]
            assert "POST" in allowed.headers["Access-Control-Allow-Methods"]
            assert "content-type" in allowed.headers["Access-Control-Allow-Headers"].lower()
            if path == "logout":
                assert "authorization" in allowed.headers["Access-Control-Allow-Headers"].lower()
    public_read = client.get("/api/books", headers={"Origin": "https://store.example"})
    assert public_read.headers["Access-Control-Allow-Origin"] == "https://store.example"
    denied = client.get("/api/books", headers={"Origin": "https://unrelated.example"})
    assert "Access-Control-Allow-Origin" not in denied.headers


@pytest.mark.parametrize("mode", ["development", "production"])
def test_admin_and_public_permissions(app_factory, book, provision_user, mode):
    app = app_factory(mode)
    if mode == "production":
        setup = app.test_cli_runner().invoke(args=["init-db"])
        assert setup.exit_code == 0, setup.output
    public = app.test_client()
    assert public.get("/api/books").json == []
    _, admin_token = provision_user(public, "librarian", "admin")
    _, customer_token = provision_user(public, "reader")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    created = public.post("/api/books", headers=admin_headers, json=book)
    assert created.status_code == 201 and created.json["id"] > 0
    path = f"/api/books/{created.json['id']}"

    # The guard runs before payload validation, resource lookup or mutation.
    for headers, denied in (({}, 401), ({"Authorization": "Bearer invalid"}, 401),
                            ({"Authorization": f"Bearer {customer_token}", "X-Role": "admin"}, 403)):
        headers = headers | {"Origin": "https://dashboard.example"}
        assert public.post("/api/books", headers=headers, json=book | {"slug": "denied"}).status_code == denied
        assert public.patch(path, headers=headers, json={"stock_quantity": 99}).status_code == denied
        assert public.delete(path, headers=headers).status_code == denied
        assert public.post("/api/books", headers=headers, data="bad", content_type="text/plain").status_code == denied
        assert public.get("/api/admin/books", headers=headers).status_code == denied
    assert public.get("/api/books").json == [created.json]
    assert public.get("/api/books/denied").status_code == 404
    hidden = public.patch(path, headers=admin_headers, json={"is_active": False})
    assert hidden.status_code == 200
    assert public.get("/api/books").json == []
    assert public.get("/api/books/" + book["slug"]).status_code == 404
    assert public.get("/api/admin/books", headers=admin_headers).json == [hidden.json]
    assert public.delete(path, headers=admin_headers).status_code == 409
    assert public.get("/api/admin/books", headers=admin_headers).json == [hidden.json]


def test_database_error_keeps_docs_available():
    settings = Settings(
        _env_file=None,
        app_env="development",
        database_url="postgresql+psycopg://user:private-marker@127.0.0.1:1/unused?connect_timeout=2",
    )
    client = create_app(settings).test_client()
    assert client.get("/docs", follow_redirects=True).status_code == 200
    assert client.get("/api/health").status_code == 200
    response = client.get("/api/books")
    assert response.status_code == 503 and "detail" in response.json
    assert "private-marker" not in response.text and "DATABASE_URL" not in response.text


def test_postgresql_table_definition():
    ddl = str(CreateTable(Book.__table__).compile(dialect=postgresql.dialect()))
    for part in ("UNIQUE (slug)", "title_ti VARCHAR", "author_ti VARCHAR", "description_ti TEXT", "NUMERIC(12, 2)"):
        assert part in ddl
