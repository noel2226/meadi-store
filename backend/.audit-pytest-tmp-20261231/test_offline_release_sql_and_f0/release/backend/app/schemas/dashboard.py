"""Administrator dashboard response contracts; no credential fields are exposed."""

from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel, Field, field_validator


class DashboardQuery(BaseModel):
    days: int = Field(default=7, ge=7, le=30)

    @field_validator("days")
    @classmethod
    def supported_period(cls, value: int) -> int:
        if value not in {7, 30}:
            raise ValueError("Choose 7 or 30 days")
        return value


class AdminIdentity(BaseModel):
    email: str | None
    username: str | None


class CurrencyTotals(BaseModel):
    UGX: Decimal = Decimal("0.00")
    USD: Decimal = Decimal("0.00")


class BookStatistics(BaseModel):
    total: int
    active: int
    low_stock: int
    out_of_stock: int


class CustomerStatistics(BaseModel):
    total: int
    by_status: dict[str, int]


class StatusStatistics(BaseModel):
    total: int
    by_status: dict[str, int]


class SalesStatistics(BaseModel):
    gross_paid: CurrencyTotals
    completed_refunds: CurrencyTotals
    net_sales: CurrencyTotals
    outstanding: CurrencyTotals


class DailyTrend(BaseModel):
    date: date
    sales: CurrencyTotals
    orders: int


class RecentOrder(BaseModel):
    id: int
    order_number: str
    customer_name: str
    created_at: datetime
    total_amount: Decimal
    currency: str
    status: str
    payment_status: str


class RecentPayment(BaseModel):
    id: int
    reference: str
    order_number: str
    customer_name: str
    method_name: str
    amount: Decimal
    currency: str
    status: str
    updated_at: datetime


class RecentDelivery(BaseModel):
    id: int
    reference: str
    order_number: str
    provider_name: str
    tracking_number: str | None
    status: str
    updated_at: datetime


class InventoryAlert(BaseModel):
    book_id: int
    slug: str
    title_en: str
    stock_quantity: int
    low_stock_threshold: int
    status: str


class RecentStockUpdate(BaseModel):
    book_id: int
    title_en: str
    new_quantity: int
    change_quantity: int
    created_at: datetime


class RecentActivity(BaseModel):
    kind: str
    title: str
    occurred_at: datetime
    href: str


class DashboardSummary(BaseModel):
    period_days: int
    period_start: date
    period_end: date
    books: BookStatistics
    customers: CustomerStatistics
    orders: StatusStatistics
    payments: StatusStatistics
    deliveries: StatusStatistics
    sales: SalesStatistics
    daily_trend: list[DailyTrend]
    recent_orders: list[RecentOrder]
    recent_payments: list[RecentPayment]
    recent_deliveries: list[RecentDelivery]
    inventory_alerts: list[InventoryAlert]
    recent_stock_updates: list[RecentStockUpdate]
    recent_activity: list[RecentActivity]
