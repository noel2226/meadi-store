from datetime import UTC, datetime
from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class ShoppingCart(SQLModel, table=True):
    __tablename__ = "shopping_cart"
    __table_args__ = (UniqueConstraint("customer_id", name="uq_shopping_cart_customer"),
                      CheckConstraint("currency IN ('UGX','USD')", name="ck_shopping_cart_currency"))
    id: int | None = Field(default=None, primary_key=True)
    customer_id: int = Field(foreign_key="customer.account_id", ondelete="CASCADE", index=True)
    currency: str = Field(default="UGX", sa_type=String(3))
    last_merge_id: str | None = Field(default=None, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    items: list["ShoppingCartItem"] = Relationship(back_populates="cart")


class ShoppingCartItem(SQLModel, table=True):
    __tablename__ = "shopping_cart_item"
    __table_args__ = (UniqueConstraint("cart_id", "book_id", name="uq_shopping_cart_item_book"),
                      CheckConstraint("quantity > 0", name="ck_shopping_cart_item_quantity"))
    id: int | None = Field(default=None, primary_key=True)
    cart_id: int = Field(foreign_key="shopping_cart.id", ondelete="CASCADE", index=True)
    book_id: int = Field(foreign_key="book.id", ondelete="CASCADE", index=True)
    quantity: int
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    cart: ShoppingCart = Relationship(back_populates="items")
