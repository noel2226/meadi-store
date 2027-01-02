"""Database-backed cover uploads and legacy import behavior."""

from io import BytesIO

from PIL import Image
from sqlalchemy import select
from sqlmodel import Session

from app.models.cover import BookCover


def png_bytes(color="red"):
    output = BytesIO()
    Image.new("RGB", (12, 16), color).save(output, format="PNG")
    return output.getvalue()


def book_payload(url):
    return {
        "slug": "cover-test", "title_en": "Cover Test", "title_ti": "መጽሓፍ",
        "author_en": "Author", "author_ti": "ደራሲ",
        "description_en": "Description", "description_ti": "መግለጺ",
        "category": "fiction", "book_format": "physical",
        "price_ugx": "10000.00", "price_usd": "4.00",
        "cover_image_url": url,
    }


def upload(client, data, name="cover.png"):
    return client.post("/api/uploads/book-covers", data={"file": (BytesIO(data), name)})


def test_cover_upload_bind_retrieve_replace_and_remove(admin_client, engine):
    first = upload(admin_client, png_bytes(), "../../first.png")
    assert first.status_code == 201, first.text
    assert first.json["url"].startswith("/uploads/book-covers/")
    image = admin_client.get(first.json["url"])
    assert image.status_code == 200 and image.mimetype == "image/png"
    assert image.headers["X-Content-Type-Options"] == "nosniff"
    assert image.data.startswith(b"\x89PNG")
    created = admin_client.post("/api/books", json=book_payload(first.json["url"]))
    assert created.status_code == 201, created.text
    assert created.json["cover_image_url"] == first.json["url"]
    assert "image_data" not in admin_client.get("/api/admin/books").text
    with Session(engine) as session:
        cover = session.get(BookCover, first.json["filename"])
        assert cover.book_id == created.json["id"]
        assert cover.original_filename == "first.png"

    second = upload(admin_client, png_bytes("blue"))
    changed = admin_client.patch(f"/api/books/{created.json['id']}", json={"cover_image_url": second.json["url"]})
    assert changed.status_code == 200, changed.text
    with Session(engine) as session:
        assert session.get(BookCover, first.json["filename"]).book_id is None
        assert session.get(BookCover, second.json["filename"]).book_id == created.json["id"]
    assert admin_client.get(first.json["url"]).status_code == 200
    removed = admin_client.patch(f"/api/books/{created.json['id']}", json={"cover_image_url": None})
    assert removed.status_code == 200
    with Session(engine) as session:
        assert session.get(BookCover, second.json["filename"]).book_id is None


def test_cover_upload_security_and_missing_image(client, admin_client, engine):
    assert upload(client.application.test_client(use_cookies=False), png_bytes()).status_code == 401
    assert upload(admin_client, b"not an image").status_code == 400
    assert upload(admin_client, b"x" * (5 * 1024 * 1024 + 1)).status_code in {413, 400}
    assert admin_client.get("/uploads/book-covers/" + "a" * 32 + ".png").status_code == 404
    assert admin_client.get("/uploads/book-covers/../../secret").status_code == 404
    with Session(engine) as session:
        assert session.execute(select(BookCover.filename)).all() == []


def test_legacy_import_keeps_files_and_book_urls(admin_client, engine, tmp_path):
    name = "b" * 32 + ".png"
    directory = tmp_path / "book-covers"
    directory.mkdir()
    old = directory / name
    old.write_bytes(png_bytes())
    url = "/uploads/book-covers/" + name
    # The older catalog already stored the URL before image bytes moved to SQL.
    created = admin_client.post("/api/books", json=book_payload(None))
    with Session(engine) as session:
        from app.models.book import Book
        book = session.get(Book, created.json["id"])
        book.cover_image_url = url
        session.commit()
    result = admin_client.application.test_cli_runner().invoke(
        args=["migrate-book-covers", "--directory", str(directory)]
    )
    assert result.exit_code == 0, result.output
    assert old.is_file()
    assert admin_client.get(url).status_code == 200
    with Session(engine) as session:
        assert session.get(BookCover, name).book_id == created.json["id"]
    again = admin_client.application.test_cli_runner().invoke(
        args=["migrate-book-covers", "--directory", str(directory)]
    )
    assert again.exit_code == 0 and "Imported 0" in again.output
