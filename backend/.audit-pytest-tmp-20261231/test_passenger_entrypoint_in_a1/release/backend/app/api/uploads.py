from apiflask import APIBlueprint, abort
from flask import Response, current_app, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import RequestEntityTooLarge

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.models.cover import BookCover
from app.services.image_service import COVER_FILENAME, ImageValidationError, MAX_IMAGE_SIZE, save_book_cover


uploads_bp = APIBlueprint("uploads", __name__, tag="Uploads")
covers_bp = APIBlueprint("covers", __name__)


@uploads_bp.before_request
def limit_upload_size():
    request.max_content_length = MAX_IMAGE_SIZE + 64 * 1024  # Multipart headers and boundary.
    request.max_form_parts = 4


@uploads_bp.after_request
def prevent_upload_caching(response):
    response.cache_control.no_store = True
    return response


@uploads_bp.errorhandler(RequestEntityTooLarge)
def handle_large_upload(_error):
    return {"detail": "Image must not exceed 5 MB."}, 413


@uploads_bp.post("/uploads/book-covers")
@uploads_bp.auth_required(bearer_auth, roles=["admin"])
@uploads_bp.doc(responses=[201, 400, 401, 403, 413, 415, 503])
def upload_book_cover():
    """Upload a JPEG, PNG, or WebP cover in the multipart file field."""
    if request.mimetype != "multipart/form-data":
        abort(415, "Send the image as multipart/form-data.")
    files = request.files.getlist("file")
    if len(files) != 1 or not files[0].filename:
        abort(400, "Select one cover image.")
    content = files[0].read(MAX_IMAGE_SIZE + 1)
    if len(content) > MAX_IMAGE_SIZE:
        abort(413, "Image must not exceed 5 MB.")
    try:
        filename = save_book_cover(get_session(), content, files[0].filename)
    except ImageValidationError as exc:
        abort(400, str(exc))
    except SQLAlchemyError:
        current_app.logger.error("Unable to store book cover in database.")
        abort(503, "Could not store the cover image. Please try again.")
    return {"filename": filename, "url": url_for("covers.book_cover", filename=filename)}, 201


@covers_bp.get("/uploads/book-covers/<filename>")
def book_cover(filename: str):
    """Serve a public cover from PostgreSQL without loading catalog rows."""
    if not COVER_FILENAME.fullmatch(filename):
        abort(404, "Cover not found.")
    row = get_session().execute(
        select(BookCover.image_data, BookCover.mime_type).where(BookCover.filename == filename)
    ).one_or_none()
    if row is None:
        abort(404, "Cover not found.")
    response = Response(row.image_data, content_type=row.mime_type)
    response.cache_control.public = True
    response.cache_control.max_age = 31536000
    response.headers["Content-Disposition"] = f'inline; filename="{filename}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
