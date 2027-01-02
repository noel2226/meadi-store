"""Validate covers and persist sanitized bytes in PostgreSQL."""

import re
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from app.models.cover import BookCover

MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_COVER_PIXELS = 16_000_000
ALLOWED_FORMATS = {"JPEG": (".jpg", "image/jpeg"), "PNG": (".png", "image/png"), "WEBP": (".webp", "image/webp")}
COVER_FILENAME = re.compile(r"[0-9a-f]{32}\.(?:jpg|png|webp)\Z")
COVER_PREFIX = "/uploads/book-covers/"


class ImageValidationError(ValueError):
    """The supplied content cannot be used as a cover."""


class CoverAssociationError(ValueError):
    """A cover reference is missing, malformed, or belongs to another book."""


def prepare_book_cover(file_bytes: bytes) -> tuple[bytes, str, str]:
    if not file_bytes:
        raise ImageValidationError("No image was provided.")
    if len(file_bytes) > MAX_IMAGE_SIZE:
        raise ImageValidationError("Image must not exceed 5 MB.")
    encoded = BytesIO()
    try:
        with Image.open(BytesIO(file_bytes), formats=tuple(ALLOWED_FORMATS)) as image:
            image_format = image.format
            if image.width * image.height > MAX_COVER_PIXELS:
                raise ImageValidationError("Cover images must be 16 megapixels or smaller.")
            image.verify()
        with Image.open(BytesIO(file_bytes), formats=(image_format,)) as image:
            image.load()
            ImageOps.exif_transpose(image, in_place=True)
            mode = "RGBA" if image_format != "JPEG" and image.has_transparency_data else "RGB"
            with image.convert(mode) as cover:
                cover.info.clear()
                cover.save(encoded, format=image_format)
    except ImageValidationError:
        raise
    except UnidentifiedImageError as exc:
        raise ImageValidationError("Choose a valid JPEG, PNG, or WebP image.") from exc
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise ImageValidationError("The cover image is damaged or too large to decode.") from exc
    data = encoded.getvalue()
    if len(data) > MAX_IMAGE_SIZE:
        raise ImageValidationError("The processed image exceeds 5 MB.")
    extension, mime_type = ALLOWED_FORMATS[image_format]
    return data, extension, mime_type


def safe_original_filename(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if char.isprintable() and char not in "\r\n\x00")
    return name[:255] or "cover"


def save_book_cover(session: Session, file_bytes: bytes, original_filename: str) -> str:
    data, extension, mime_type = prepare_book_cover(file_bytes)
    filename = f"{uuid4().hex}{extension}"
    session.add(BookCover(filename=filename, mime_type=mime_type,
                          original_filename=safe_original_filename(original_filename), image_data=data))
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    return filename


def local_cover_filename(url: str | None) -> str | None:
    if not url or not url.startswith(COVER_PREFIX):
        return None
    filename = url[len(COVER_PREFIX):]
    if not COVER_FILENAME.fullmatch(filename):
        raise CoverAssociationError("Choose a valid uploaded cover image.")
    return filename


def bind_book_cover(session: Session, book_id: int, old_url: str | None, new_url: str | None) -> None:
    """Associate an uploaded cover in the book edit's transaction."""
    if old_url == new_url:
        return
    old_name = local_cover_filename(old_url)
    new_name = local_cover_filename(new_url)
    if new_name:
        cover = session.exec(select(BookCover).where(BookCover.filename == new_name).with_for_update()).one_or_none()
        if cover is None or cover.book_id not in (None, book_id):
            raise CoverAssociationError("The selected cover is unavailable.")
    if old_name:
        previous = session.get(BookCover, old_name)
        if previous is not None and previous.book_id == book_id:
            previous.book_id = None
            session.flush()  # Release the unique book_id before attaching the replacement.
    if new_name:
        cover.book_id = book_id
