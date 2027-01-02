"""Explicit, repeatable CLI import of legacy cover files into PostgreSQL."""

from pathlib import Path

from sqlmodel import Session, col, select

from app.models.book import Book
from app.models.cover import BookCover
from app.services.image_service import CoverAssociationError, local_cover_filename, prepare_book_cover


def import_legacy_covers(session: Session, directory: Path) -> int:
    directory = Path(directory).resolve()
    imported = 0
    books = session.exec(select(Book).where(col(Book.cover_image_url).is_not(None))).all()
    for book in books:
        filename = local_cover_filename(book.cover_image_url)
        if filename is None:
            continue
        existing = session.get(BookCover, filename)
        if existing:
            if existing.book_id != book.id:
                raise CoverAssociationError("A cover filename belongs to another book.")
            continue
        path = (directory / filename).resolve()
        if path.parent != directory or not path.is_file():
            raise CoverAssociationError("A referenced legacy cover file is missing.")
        data, extension, mime_type = prepare_book_cover(path.read_bytes())
        if not filename.endswith(extension):
            raise CoverAssociationError("A legacy cover extension does not match its image content.")
        session.add(BookCover(filename=filename, book_id=book.id, mime_type=mime_type,
                              original_filename=filename, image_data=data))
        try:
            session.commit()
        except Exception:
            session.rollback()
            raise
        imported += 1
    return imported
