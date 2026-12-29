from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, StringConstraints
from sqlalchemy import DateTime, Enum, Text, UniqueConstraint
from sqlmodel import Field, SQLModel


def validate_description_size(value: str) -> str:
    if len(value.encode("utf-8")) > 65535:
        raise ValueError("Description exceeds the catalog limit of 65535 UTF-8 bytes")
    return value


Slug = Annotated[str, StringConstraints(pattern=r"^[\w-]+$"), Field(min_length=1, max_length=191)]
Category = Annotated[str, Field(min_length=1, max_length=100)]
BookFormat = Literal["physical", "ebook"]
PageCount = Annotated[int, Field(gt=0, le=2147483647)]
OptionalCoverURL = Annotated[str | None, Field(max_length=2048)]
TitleOrName = Annotated[str, Field(min_length=1, max_length=255)]
Description = Annotated[str, Field(min_length=1), AfterValidator(validate_description_size)]
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Quantity = Annotated[int, Field(ge=0, le=2147483647)]


class BookBase(SQLModel):
    slug: Slug
    title_en: TitleOrName
    title_ti: TitleOrName
    author_en: TitleOrName
    author_ti: TitleOrName
    description_en: Description = Field(sa_type=Text)
    description_ti: Description = Field(sa_type=Text)
    book_format: BookFormat = Field(
        max_length=8,
        sa_type=Enum("physical", "ebook", name="book_format", native_enum=False, create_constraint=True),
    )
    pages: PageCount | None = None
    category: Category
    price_ugx: Price
    price_usd: Price
    stock_quantity: Quantity = 0
    cover_image_url: OptionalCoverURL = None
    is_active: bool = True


class Book(BookBase, table=True):
    __table_args__ = (UniqueConstraint("slug", name="uq_book_slug"),)

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
