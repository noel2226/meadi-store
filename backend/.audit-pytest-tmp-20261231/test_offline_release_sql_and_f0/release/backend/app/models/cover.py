"""Book cover bytes live outside catalog rows so listings never load them."""

from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import DateTime, LargeBinary, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class BookCover(SQLModel, table=True):
    __tablename__ = "book_cover"
    __table_args__ = (UniqueConstraint("book_id", name="uq_book_cover_book_id"),)

    filename: str = Field(primary_key=True, max_length=37)
    book_id: int | None = Field(default=None, foreign_key="book.id", ondelete="RESTRICT")
    mime_type: str = Field(max_length=10)
    original_filename: str = Field(max_length=255)
    image_data: bytes = Field(sa_type=LargeBinary, repr=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))

    book: Optional["Book"] = Relationship(back_populates="cover")
