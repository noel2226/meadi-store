"""Validate and store public book cover images."""

from io import BytesIO
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import DEFAULT_BOOK_COVER_DIR


MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_COVER_PIXELS = 16_000_000
ALLOWED_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


class ImageValidationError(ValueError):
    """The supplied content cannot be used as a cover."""


def save_book_cover(file_bytes: bytes, directory: Path = DEFAULT_BOOK_COVER_DIR) -> str:
    if not file_bytes:
        raise ImageValidationError("No image was provided.")
    if len(file_bytes) > MAX_IMAGE_SIZE:
        raise ImageValidationError("Image must not exceed 5 MB.")

    # Inspect the container, then decode and re-encode pixels. Never publish the
    # original stream, its metadata, or trailing data. Covers use the first frame.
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

    directory.mkdir(parents=True, exist_ok=True)
    while True:
        destination = directory / f"{uuid4().hex}{ALLOWED_FORMATS[image_format]}"
        try:
            output = destination.open("xb")
        except FileExistsError:
            continue
        try:
            with output:
                output.write(encoded.getbuffer())
        except OSError:
            destination.unlink(missing_ok=True)
            raise
        return destination.name
