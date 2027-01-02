from apiflask import APIBlueprint, abort
from flask import request

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.schemas.book import BookCreate, BookQuery, BookRead, BookUpdate
from app.services import books
from app.services.image_service import CoverAssociationError

books_bp = APIBlueprint("books", __name__, tag="Books")
admin_bp = APIBlueprint("book_admin", __name__, tag="Book management")


@admin_bp.before_request
@admin_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    """Authorize every management route before parsing input or looking up a book."""
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@admin_bp.after_request
def prevent_admin_caching(response):
    response.cache_control.no_store = True
    return response


@books_bp.get("/books")
@books_bp.input(BookQuery, location="query")
@books_bp.output(list[BookRead])
@books_bp.doc(responses=[503])
def list_books(query_data: BookQuery):
    """List active books and search English or Tigrinya titles and authors."""
    records = books.list_books(
        get_session(), category=query_data.category, search=query_data.search
    )
    return [BookRead.model_validate(record) for record in records]


@books_bp.get("/books/<identifier>")
@books_bp.output(BookRead)
@books_bp.doc(responses=[404, 503])
def get_book(identifier: str):
    """Read an active book by slug."""
    book = books.active_book_by_slug(get_session(), identifier)
    if book is None:
        abort(404, "Book not found")
    return BookRead.model_validate(book)


@admin_bp.get("/admin/books")
@admin_bp.input(BookQuery, location="query")
@admin_bp.output(list[BookRead])
@admin_bp.doc(responses=[401, 403, 503])
def list_admin_books(query_data: BookQuery):
    """List active and inactive books for catalog management."""
    records = books.list_books(
        get_session(), category=query_data.category, search=query_data.search, include_inactive=True
    )
    return [BookRead.model_validate(record) for record in records]


@admin_bp.post("/books")
@admin_bp.input(BookCreate)
@admin_bp.output(BookRead, status_code=201)
@admin_bp.doc(responses=[401, 403, 409, 415, 503])
def create_book(json_data: BookCreate):
    """Add a bilingual book."""
    try:
        book = books.create_book(get_session(), json_data, bearer_auth.current_user.account_id)
    except books.DuplicateSlugError:
        abort(409, "Book slug already exists")
    except CoverAssociationError as error:
        abort(422, str(error))
    return BookRead.model_validate(book)


@admin_bp.patch("/books/<int:identifier>")
@admin_bp.input(BookUpdate, example={"stock_quantity": 9})
@admin_bp.output(BookRead)
@admin_bp.doc(responses=[401, 403, 404, 409, 415, 503])
def update_book(identifier: int, json_data: BookUpdate):
    """Update only the supplied fields of a book identified by its numeric ID."""
    try:
        book = books.update_book(get_session(), identifier, json_data, bearer_auth.current_user.account_id)
    except books.DuplicateSlugError:
        abort(409, "Book slug already exists")
    except CoverAssociationError as error:
        abort(422, str(error))
    if book is None:
        abort(404, "Book not found")
    return BookRead.model_validate(book)


@admin_bp.delete("/books/<int:identifier>")
@admin_bp.output({}, status_code=204)
@admin_bp.doc(responses=[401, 403, 404, 409, 503])
def delete_book(identifier: int):
    """Delete a book by its numeric ID."""
    try:
        if not books.delete_book(get_session(), identifier):
            abort(404, "Book not found")
    except books.BookHasInventoryHistoryError:
        abort(409, "This book has inventory history and cannot be deleted. Deactivate it instead.")
    return {}
