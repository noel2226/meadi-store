from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import MISSING, AfterValidator, ConfigDict, StringConstraints
from sqlalchemy import Enum, Text
from sqlmodel import Field, SQLModel


def fits_mysql_text(value: str) -> str:
    if len(value.encode("utf-8")) > 65535:
        raise ValueError("Description exceeds the MySQL TEXT limit of 65535 UTF-8 bytes")
    return value


TitleOrName = Annotated[str, Field(min_length=1, max_length=255)]
Description = Annotated[str, Field(min_length=1), AfterValidator(fits_mysql_text)]
Price = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Quantity = Annotated[int, Field(ge=0, le=2147483647)]


class BookBase(SQLModel):
    slug: Annotated[str, StringConstraints(pattern=r"^[\w-]+$")] = Field(
        min_length=1, max_length=191, unique=True
    )
    title_en: TitleOrName
    title_ti: TitleOrName
    author_en: TitleOrName
    author_ti: TitleOrName
    description_en: Description = Field(sa_type=Text)
    description_ti: Description = Field(sa_type=Text)
    book_format: Literal["physical", "ebook"] = Field(
        max_length=8, sa_type=Enum("physical", "ebook", name="book_format")
    )
    pages: int | None = Field(default=None, gt=0, le=2147483647)
    category: str = Field(min_length=1, max_length=100)
    price_ugx: Price
    price_usd: Price
    stock_quantity: Quantity = 0
    cover_image_url: str | None = Field(default=None, max_length=2048)
    is_active: bool = True


class Book(BookBase, table=True):
    __table_args__ = {"mysql_charset": "utf8mb4"}

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BookRead(BookBase):
    id: int
    created_at: datetime


class BookCreate(BookBase):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "slug": "stories-from-home",
                    "title_en": "Stories from Home",
                    "title_ti": "ዛንታታት ካብ ገዛ",
                    "author_en": "Selam Tesfay",
                    "author_ti": "ሰላም ተስፋይ",
                    "description_en": "A collection of short stories.",
                    "description_ti": "እኩብ ሓጸርቲ ዛንታታት።",
                    "book_format": "physical",
                    "pages": 120,
                    "category": "fiction",
                    "price_ugx": 36000,
                    "price_usd": "10.00",
                    "stock_quantity": 8,
                }
            ]
        },
    )


class BookUpdate(SQLModel):
    model_config = ConfigDict(extra="forbid")

    title_en: TitleOrName | MISSING = MISSING
    title_ti: TitleOrName | MISSING = MISSING
    author_en: TitleOrName | MISSING = MISSING
    author_ti: TitleOrName | MISSING = MISSING
    description_en: Description | MISSING = MISSING
    description_ti: Description | MISSING = MISSING
    price_ugx: Price | MISSING = MISSING
    price_usd: Price | MISSING = MISSING
    stock_quantity: Quantity | MISSING = MISSING
    is_active: bool | MISSING = MISSING
