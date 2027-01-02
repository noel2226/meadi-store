"""Administrative delivery records and order fulfillment synchronization."""

import secrets
from datetime import UTC, date, datetime, time, timedelta
from functools import wraps

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.models.delivery import Delivery, DeliveryProvider, DeliveryStatusHistory
from app.models.order import Order, OrderItem
from app.schemas.delivery import (AddressSnapshot, DeliveryPage, DeliveryRead, DeliverySummary,
                                  HistoryRead, ProviderDeleteResult, ProviderRead)
from app.services import orders


TRANSITIONS = {
    "pending": {"preparing", "cancelled"},
    "preparing": {"ready_for_pickup", "failed", "cancelled"},
    "ready_for_pickup": {"shipped", "failed", "cancelled"},
    "shipped": {"in_transit", "out_for_delivery", "delivered", "failed", "returned"},
    "in_transit": {"out_for_delivery", "delivered", "failed", "returned"},
    "out_for_delivery": {"delivered", "failed", "returned"},
    "failed": {"preparing", "in_transit", "out_for_delivery", "returned", "cancelled"},
    "delivered": set(), "returned": set(), "cancelled": set(),
}
TERMINAL = {"delivered", "returned", "cancelled"}


class DeliveryError(Exception):
    def __init__(self, message: str, status: int = 422):
        self.message = message
        self.status = status
        super().__init__(message)


def atomic(operation):
    @wraps(operation)
    def wrapped(session: Session, *args, **kwargs):
        try:
            return operation(session, *args, **kwargs)
        except Exception:
            session.rollback()
            raise
    return wrapped


def _new_reference() -> str:
    return f"DEL-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(8).upper()}"


def list_providers(session: Session) -> list[ProviderRead]:
    providers = session.exec(select(DeliveryProvider).order_by(
        col(DeliveryProvider.display_order), col(DeliveryProvider.id))).all()
    return [ProviderRead.model_validate(provider, from_attributes=True) for provider in providers]


@atomic
def create_provider(session: Session, data) -> ProviderRead:
    provider = DeliveryProvider(**data.model_dump(mode="json"))
    session.add(provider)
    try:
        session.commit()
    except IntegrityError as error:
        raise DeliveryError("Delivery provider code already exists", 409) from error
    session.refresh(provider)
    return ProviderRead.model_validate(provider, from_attributes=True)


@atomic
def update_provider(session: Session, provider_id: int, changes: dict) -> ProviderRead | None:
    provider = session.exec(select(DeliveryProvider).where(DeliveryProvider.id == provider_id)
                            .with_for_update()).one_or_none()
    if provider is None:
        return None
    for key, value in changes.items():
        setattr(provider, key, value)
    provider.updated_at = datetime.now(UTC)
    session.add(provider)
    session.commit()
    return ProviderRead.model_validate(provider, from_attributes=True)


@atomic
def delete_provider(session: Session, provider_id: int) -> ProviderDeleteResult | None:
    provider = session.exec(select(DeliveryProvider).where(DeliveryProvider.id == provider_id)
                            .with_for_update()).one_or_none()
    if provider is None:
        return None
    used = session.exec(select(func.count(Delivery.id)).where(Delivery.provider_id == provider_id)).one()
    if used:
        provider.is_enabled = False
        provider.updated_at = datetime.now(UTC)
        session.add(provider)
        session.commit()
        return ProviderDeleteResult(deleted=False,
                                    provider=ProviderRead.model_validate(provider, from_attributes=True))
    session.delete(provider)
    session.commit()
    return ProviderDeleteResult(deleted=True, provider=None)


def _read(session: Session, delivery: Delivery) -> DeliveryRead:
    order = session.get(Order, delivery.order_id)
    provider = session.get(DeliveryProvider, delivery.provider_id)
    history = session.exec(select(DeliveryStatusHistory).where(DeliveryStatusHistory.delivery_id == delivery.id)
                           .order_by(col(DeliveryStatusHistory.id))).all()
    return DeliveryRead(id=delivery.id, reference=delivery.reference, order_id=order.id,
        order_number=order.order_number, customer_name=order.customer_name,
        customer_email=order.customer_email, provider_id=provider.id, provider_name=provider.name,
        provider_type=provider.provider_type, tracking_number=delivery.tracking_number,
        status=delivery.status, recipient_name=delivery.recipient_name,
        recipient_phone=delivery.recipient_phone, address_snapshot=delivery.address_snapshot,
        shipping_fee=delivery.shipping_fee, currency=delivery.currency,
        estimated_delivery_date=delivery.estimated_delivery_date, shipped_at=delivery.shipped_at,
        delivered_at=delivery.delivered_at, delivery_notes=delivery.delivery_notes,
        administrator_notes=delivery.administrator_notes, created_by=delivery.created_by,
        updated_by=delivery.updated_by, created_at=delivery.created_at, updated_at=delivery.updated_at,
        order_status=order.status, order_fulfillment_status=order.fulfillment_status,
        order_payment_status=order.payment_status,
        history=[HistoryRead.model_validate(item, from_attributes=True) for item in history])


def get_delivery(session: Session, delivery_id: int) -> DeliveryRead | None:
    delivery = session.get(Delivery, delivery_id)
    return _read(session, delivery) if delivery else None


def list_deliveries(session: Session, query) -> DeliveryPage:
    conditions = []
    if query.status:
        conditions.append(Delivery.status == query.status)
    if query.provider_id:
        conditions.append(Delivery.provider_id == query.provider_id)
    if query.date_from:
        conditions.append(Delivery.created_at >= datetime.combine(query.date_from, time.min, tzinfo=UTC))
    if query.date_to and query.date_to != date.max:
        conditions.append(Delivery.created_at < datetime.combine(query.date_to + timedelta(days=1), time.min, tzinfo=UTC))
    if query.search and query.search.strip():
        term = query.search.strip()
        conditions.append(or_(col(Delivery.reference).icontains(term, autoescape=True),
                              col(Delivery.tracking_number).icontains(term, autoescape=True),
                              col(Order.order_number).icontains(term, autoescape=True),
                              col(Order.customer_name).icontains(term, autoescape=True),
                              col(Order.customer_email).icontains(term, autoescape=True),
                              col(DeliveryProvider.name).icontains(term, autoescape=True)))
    base = (select(Delivery, Order.order_number, Order.customer_name, DeliveryProvider.name)
            .join(Order, Order.id == Delivery.order_id)
            .join(DeliveryProvider, DeliveryProvider.id == Delivery.provider_id).where(*conditions))
    total = session.exec(select(func.count()).select_from(base.subquery())).one()
    sort_column = {"created_at": Delivery.created_at, "estimated_delivery_date": Delivery.estimated_delivery_date,
                   "status": Delivery.status}[query.sort_by]
    order_by = sort_column.asc().nulls_last() if query.sort_direction == "asc" else sort_column.desc().nulls_last()
    records = session.exec(base.order_by(order_by, col(Delivery.id).desc())
                           .offset((query.page - 1) * query.per_page).limit(query.per_page)).all()
    return DeliveryPage(items=[DeliverySummary(id=delivery.id, reference=delivery.reference,
        order_id=delivery.order_id, order_number=order_number, customer_name=customer_name,
        provider_id=delivery.provider_id, provider_name=provider_name,
        tracking_number=delivery.tracking_number, status=delivery.status,
        estimated_delivery_date=delivery.estimated_delivery_date, created_at=delivery.created_at)
        for delivery, order_number, customer_name, provider_name in records],
        total=total, page=query.page, per_page=query.per_page)


@atomic
def create_delivery(session: Session, data, admin_id: int) -> DeliveryRead:
    # Serialize against order status changes and other delivery creation.
    order = session.exec(select(Order).where(Order.id == data.order_id).with_for_update()).one_or_none()
    if order is None:
        raise DeliveryError("Order not found", 404)
    if order.status != "ready_for_shipment" or not order.inventory_deducted:
        raise DeliveryError("Order must be ready for shipment before creating a delivery", 409)
    physical = session.exec(select(func.count(OrderItem.id)).where(
        OrderItem.order_id == order.id, OrderItem.book_format == "physical")).one()
    if not physical:
        raise DeliveryError("An ebook-only order does not need a delivery", 409)
    if session.exec(select(Delivery.id).where(Delivery.order_id == order.id)).first() is not None:
        raise DeliveryError("This order already has a delivery", 409)
    provider = session.exec(select(DeliveryProvider).where(DeliveryProvider.id == data.provider_id)
                            .with_for_update()).one_or_none()
    if provider is None:
        raise DeliveryError("Delivery provider not found", 404)
    if not provider.is_enabled:
        raise DeliveryError("Delivery provider is disabled", 409)
    if (data.currency is not None and data.currency != order.currency) or (
            data.shipping_fee is not None and data.shipping_fee != order.shipping_fee):
        raise DeliveryError("Delivery currency and shipping fee must match the order", 422)
    address = AddressSnapshot.model_validate(data.address_snapshot or order.shipping_address)
    delivery = Delivery(reference=_new_reference(), order_id=order.id, provider_id=provider.id,
                        tracking_number=data.tracking_number, recipient_name=data.recipient_name or address.recipient_name,
                        recipient_phone=data.recipient_phone or address.phone,
                        address_snapshot=address.model_dump(), shipping_fee=order.shipping_fee,
                        currency=order.currency, estimated_delivery_date=data.estimated_delivery_date,
                        delivery_notes=data.delivery_notes, administrator_notes=data.administrator_notes,
                        created_by=admin_id, updated_by=admin_id)
    session.add(delivery)
    try:
        session.flush()
    except IntegrityError as error:
        raise DeliveryError("This order or tracking number already has a delivery", 409) from error
    session.add(DeliveryStatusHistory(delivery_id=delivery.id, previous_status=None,
                                      new_status="pending", changed_by=admin_id,
                                      reason="Delivery created"))
    session.commit()
    return get_delivery(session, delivery.id)


def _locked_delivery_and_order(session: Session, delivery_id: int) -> tuple[Delivery, Order]:
    order_id = session.exec(select(Delivery.order_id).where(Delivery.id == delivery_id)).one_or_none()
    if order_id is None:
        raise DeliveryError("Delivery not found", 404)
    order = session.exec(select(Order).where(Order.id == order_id).with_for_update()).one()
    delivery = session.exec(select(Delivery).where(Delivery.id == delivery_id).with_for_update()).one()
    return delivery, order


@atomic
def update_delivery(session: Session, delivery_id: int, changes: dict, admin_id: int) -> DeliveryRead:
    delivery, order = _locked_delivery_and_order(session, delivery_id)
    correction_reason = changes.pop("address_correction_reason", None)
    correction = {"address_snapshot", "recipient_name", "recipient_phone"}.intersection(changes)
    if correction and (delivery.shipped_at is not None or delivery.status in TERMINAL):
        raise DeliveryError("Delivery contact and address cannot change after shipment", 409)
    if correction and not correction_reason:
        raise DeliveryError("A reason is required to correct the delivery address or contact")
    if "provider_id" in changes:
        if delivery.shipped_at is not None or delivery.status in TERMINAL:
            raise DeliveryError("Delivery provider cannot change after shipment", 409)
        provider = session.exec(select(DeliveryProvider).where(DeliveryProvider.id == changes["provider_id"])
                                .with_for_update()).one_or_none()
        if provider is None:
            raise DeliveryError("Delivery provider not found", 404)
        if not provider.is_enabled:
            raise DeliveryError("Delivery provider is disabled", 409)
    if delivery.status in TERMINAL and set(changes) - {"administrator_notes"}:
        raise DeliveryError("Only private notes can change on a terminal delivery", 409)
    for key, value in changes.items():
        setattr(delivery, key, value)
    if correction:
        session.add(DeliveryStatusHistory(delivery_id=delivery.id, previous_status=delivery.status,
                                          new_status=delivery.status, changed_by=admin_id,
                                          reason=f"Address/contact corrected: {correction_reason}"))
    delivery.updated_by = admin_id
    delivery.updated_at = datetime.now(UTC)
    session.add(delivery)
    try:
        session.commit()
    except IntegrityError as error:
        raise DeliveryError("Tracking number is already used for this provider", 409) from error
    return get_delivery(session, delivery_id)


def next_statuses(delivery: Delivery) -> set[str]:
    options = TRANSITIONS[delivery.status]
    if delivery.status == "failed":
        return options.intersection({"in_transit", "out_for_delivery", "returned"} if delivery.shipped_at else
                                    {"preparing", "cancelled"})
    return options


@atomic
def change_status(session: Session, delivery_id: int, status: str, reason: str | None,
                  admin_id: int) -> DeliveryRead:
    delivery, order = _locked_delivery_and_order(session, delivery_id)
    if status not in next_statuses(delivery):
        raise DeliveryError("Invalid delivery status transition", 409)
    if status in {"failed", "returned", "cancelled"} or delivery.status == "failed":
        if not reason:
            raise DeliveryError("A reason is required for this delivery status change")
    if order.status == "cancelled":
        raise DeliveryError("Cannot change delivery status for a cancelled order", 409)
    if status in {"shipped", "delivered"}:
        try:
            orders.stage_status_change(session, order, status, admin_id, from_delivery=True)
        except orders.OrderError as error:
            raise DeliveryError(error.message, error.status) from error
    previous = delivery.status
    delivery.status = status
    now = datetime.now(UTC)
    if status == "shipped" and delivery.shipped_at is None:
        delivery.shipped_at = now
    if status == "delivered" and delivery.delivered_at is None:
        delivery.delivered_at = now
    delivery.updated_by = admin_id
    delivery.updated_at = now
    session.add(delivery)
    session.add(DeliveryStatusHistory(delivery_id=delivery.id, previous_status=previous,
                                      new_status=status, changed_by=admin_id, reason=reason))
    session.commit()
    return get_delivery(session, delivery_id)
