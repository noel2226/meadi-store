from datetime import datetime

from pydantic import MISSING, BaseModel, ConfigDict
from sqlmodel import SQLModel

from app.models.book import (
    BookBase, BookFormat, Category, Description, OptionalCoverURL, PageCount,
    Price, Quantity, Slug, TitleOrName,
)


class BookQuery(BaseModel):
    category: str | None = None
    search: str | None = None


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

    slug: Slug | MISSING = MISSING
    category: Category | MISSING = MISSING
    book_format: BookFormat | MISSING = MISSING
    pages: PageCount | None | MISSING = MISSING
    cover_image_url: OptionalCoverURL | MISSING = MISSING
    title_en: TitleOrName | MISSING = MISSING
    title_ti: TitleOrName | MISSING = MISSING
    author_en: TitleOrName | MISSING = MISSING
    author_ti: TitleOrName | MISSING = MISSING
    description_en: Description | MISSING = MISSING
    description_ti: Description | MISSING = MISSING
    price_ugx: Price | MISSING = MISSING
    price_usd: Price | MISSING = MISSING
    stock_quantity: Quantity | MISSING = MISSING
    low_stock_threshold: Quantity | MISSING = MISSING
    is_active: bool | MISSING = MISSING
