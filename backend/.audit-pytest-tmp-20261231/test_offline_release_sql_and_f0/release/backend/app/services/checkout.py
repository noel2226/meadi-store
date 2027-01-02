"""Customer checkout composed from the existing order/payment/delivery records."""
import secrets
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlmodel import Session, col, select

from app.models.cart import ShoppingCart, ShoppingCartItem
from app.models.customer import Customer, CustomerAddress
from app.models.delivery import Delivery, DeliveryProvider, DeliveryStatusHistory
from app.models.book import Book
from app.models.identity import Account
from app.models.order import Order, OrderItem
from app.models.payment import Payment, PaymentMethod, PaymentStatusHistory
from app.schemas.checkout import (CheckoutOptions, CustomerDelivery, CustomerDeliveryEvent, CustomerOrderItem,
    CustomerOrderRead, CustomerOrderSummary, CustomerPayment, DeliveryOption, PaymentOption)
from app.services import orders, payments
from app.services.payment_gateways import gateway_is_operational


class CheckoutError(Exception):
    def __init__(self, message: str, status: int = 409):
        self.message = message
        self.status = status
        super().__init__(message)


def _safe_tracking_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in {"http", "https"} and parsed.netloc else None
    except ValueError:
        return None


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def get_options(session: Session, currency: str) -> CheckoutOptions:
    if currency not in {"UGX", "USD"}:
        raise CheckoutError("Currency must be UGX or USD", 422)
    providers = session.exec(select(DeliveryProvider).where(DeliveryProvider.is_enabled)
        .order_by(col(DeliveryProvider.display_order), col(DeliveryProvider.id))).all()
    delivery_options = []
    for provider in providers:
        fee = provider.shipping_fee_ugx if currency == "UGX" else provider.shipping_fee_usd
        if fee is None:
            continue
        metadata = provider.public_metadata or {}
        delivery_options.append(DeliveryOption(id=provider.id, code=provider.code,
            name=provider.name, provider_type=provider.provider_type, description=provider.description,
            shipping_fee=fee, currency=currency, estimated_days=metadata.get("estimated_days"),
            instructions=metadata.get("instructions"), service_area=metadata.get("service_area")))
    methods = session.exec(select(PaymentMethod).where(PaymentMethod.is_enabled)
        .order_by(col(PaymentMethod.display_order), col(PaymentMethod.id))).all()
    payment_options = []
    for method in methods:
        metadata = method.public_metadata or {}
        if method.provider != "manual":
            if not gateway_is_operational(method.provider):
                continue
            # No online adapter is currently operational. This guard remains
            # fail-closed if a method is enabled in database configuration.
            continue
        if method.method_type == "cash_on_delivery":
            pass
        elif method.method_type in {"mobile_money", "bank_transfer"} and metadata.get("instructions"):
            pass
        else:
            continue
        payment_options.append(PaymentOption(id=method.id, code=method.code, name=method.name,
            method_type=method.method_type, description=method.description, public_metadata=metadata))
    return CheckoutOptions(currency=currency, delivery_options=delivery_options,
                           payment_methods=payment_options)


def _delivery(session: Session, order: Order) -> CustomerDelivery | None:
    row = session.exec(select(Delivery, DeliveryProvider).join(
        DeliveryProvider, DeliveryProvider.id == Delivery.provider_id).where(Delivery.order_id == order.id)).one_or_none()
    if row is None:
        return None
    delivery, provider = row
    history = session.exec(select(DeliveryStatusHistory).where(
        DeliveryStatusHistory.delivery_id == delivery.id).order_by(col(DeliveryStatusHistory.id))).all()
    return CustomerDelivery(reference=delivery.reference, provider_name=provider.name,
        provider_type=provider.provider_type, status=delivery.status,
        tracking_number=delivery.tracking_number,
        tracking_url=_safe_tracking_url((provider.public_metadata or {}).get("tracking_url")),
        estimated_delivery_date=delivery.estimated_delivery_date,
        shipped_at=delivery.shipped_at, delivered_at=delivery.delivered_at,
        shipping_fee=delivery.shipping_fee, currency=delivery.currency,
        timeline=[CustomerDeliveryEvent(previous_status=item.previous_status, status=item.new_status,
            created_at=item.created_at) for item in history])


def get_customer_order(session: Session, customer_id: int, order_number: str) -> CustomerOrderRead | None:
    order = session.exec(select(Order).options(selectinload(Order.items)).where(
        Order.customer_id == customer_id, Order.order_number == order_number)).one_or_none()
    if order is None:
        return None
    payment_rows = session.exec(select(Payment, PaymentMethod).join(
        PaymentMethod, PaymentMethod.id == Payment.method_id).where(Payment.order_id == order.id)
        .order_by(col(Payment.id))).all()
    payment_records = [CustomerPayment(reference=payment.reference, method_name=method.name,
        method_type=method.method_type, status=payment.status, amount=payment.amount,
        currency=payment.currency, instructions=(method.public_metadata or {}).get("instructions"))
        for payment, method in payment_rows]
    return CustomerOrderRead(order_number=order.order_number, status=order.status,
        payment_status=order.payment_status, fulfillment_status=order.fulfillment_status,
        currency=order.currency, subtotal=order.subtotal, shipping_fee=order.shipping_fee,
        discount_amount=order.discount_amount, total_amount=order.total_amount,
        customer_notes=order.customer_notes, shipping_address=order.shipping_address,
        billing_address=order.billing_address, created_at=order.created_at,
        items=[CustomerOrderItem(id=item.id, book_id=item.book_id, book_title=item.book_title,
            book_title_ti=item.book_title_ti, author=item.author, author_ti=item.author_ti,
            book_cover_image_url=item.book_cover_image_url, book_format=item.book_format,
            quantity=item.quantity, unit_price=item.unit_price, line_subtotal=item.line_subtotal)
            for item in order.items], delivery=_delivery(session, order), payments=payment_records)


def list_customer_orders(session: Session, customer_id: int) -> list[CustomerOrderSummary]:
    orders_found = session.exec(select(Order).options(selectinload(Order.items)).where(
        Order.customer_id == customer_id).order_by(col(Order.created_at).desc(), col(Order.id).desc()).limit(100)).all()
    return [CustomerOrderSummary(order_number=order.order_number, status=order.status,
        payment_status=order.payment_status, currency=order.currency, total_amount=order.total_amount,
        created_at=order.created_at, item_count=sum(item.quantity for item in order.items))
        for order in orders_found]


def place_order(session: Session, customer_id: int, data) -> CustomerOrderRead:
    try:
        identity = session.exec(select(Account, Customer).join(Customer, Customer.account_id == Account.id)
            .where(Account.id == customer_id, Account.role == "customer").with_for_update()).one_or_none()
        if identity is None:
            raise CheckoutError("Customer account not found", 401)
        account, customer = identity
        if not account.is_active or not account.email_verified or not account.email or customer.status != "active":
            raise CheckoutError("Customer account is not eligible to order", 403)
        previous = session.exec(select(Order.id).where(Order.customer_id == customer_id,
            Order.checkout_key == data.idempotency_key)).one_or_none()
        if previous is not None:
            existing_order = session.exec(select(Order.order_number).where(Order.id == previous)).one()
            result = get_customer_order(session, customer_id, existing_order)
            session.commit()
            return result

        cart = session.exec(select(ShoppingCart).where(ShoppingCart.customer_id == customer_id)
                            .with_for_update()).one_or_none()
        if cart is None:
            raise CheckoutError("Your cart is empty", 422)
        if cart.currency != data.currency:
            raise CheckoutError("Cart currency changed; refresh checkout and try again", 409)
        entries = session.exec(select(ShoppingCartItem).where(ShoppingCartItem.cart_id == cart.id)
                               .order_by(col(ShoppingCartItem.book_id)).with_for_update()).all()
        if not entries:
            raise CheckoutError("Your cart is empty", 422)

        def resolve_address(address_id, new_address):
            if address_id is not None:
                return orders._address(session, customer_id, address_id)
            snapshot = new_address.model_dump(exclude={"is_default_shipping", "is_default_billing"})
            if data.save_new_addresses:
                saved = CustomerAddress(customer_id=customer_id, **new_address.model_dump())
                session.add(saved)
                session.flush()
                return orders._snapshot(saved)
            return snapshot

        shipping = resolve_address(data.shipping_address_id, data.shipping_address)
        if (data.billing_address is not None and data.shipping_address is not None and
                data.billing_address == data.shipping_address):
            billing = shipping
        else:
            billing = resolve_address(data.billing_address_id, data.billing_address)
        books = session.exec(select(Book).where(col(Book.id).in_(
            sorted({entry.book_id for entry in entries}))).order_by(col(Book.id)).with_for_update()).all()
        by_id = {book.id: book for book in books}
        if len(by_id) != len(entries):
            raise CheckoutError("A book in your cart is no longer available", 409)
        lines, subtotal = [], Decimal("0.00")
        for entry in entries:
            book = by_id[entry.book_id]
            if not book.is_active or entry.quantity > book.stock_quantity:
                raise CheckoutError(f"Book {book.title_en} is unavailable or exceeds current stock", 409)
            price = book.price_ugx if data.currency == "UGX" else book.price_usd
            if price is None:
                raise CheckoutError(f"Book {book.title_en} has no {data.currency} price", 409)
            line = price * entry.quantity
            subtotal += line
            lines.append((entry, book, price, line))
        needs_delivery = any(book.book_format == "physical" for _, book, _, _ in lines)
        provider = None
        shipping_fee = Decimal("0.00")
        if needs_delivery:
            provider = session.exec(select(DeliveryProvider).where(
                DeliveryProvider.id == data.delivery_provider_id).with_for_update()).one_or_none()
            if provider is None or not provider.is_enabled:
                raise CheckoutError("Selected delivery method is unavailable", 409)
            configured_fee = provider.shipping_fee_ugx if data.currency == "UGX" else provider.shipping_fee_usd
            if configured_fee is None:
                raise CheckoutError("Selected delivery method has no configured fee for this currency", 409)
            shipping_fee = configured_fee
        total = orders._check_money(subtotal, shipping_fee, Decimal("0.00"))
        method = None
        if data.payment_method_id is not None:
            method = session.exec(select(PaymentMethod).where(
                PaymentMethod.id == data.payment_method_id).with_for_update()).one_or_none()
            if method is None or method.id not in {option.id for option in get_options(session, data.currency).payment_methods}:
                raise CheckoutError("Selected payment method is unavailable", 409)
        elif total > 0:
            raise CheckoutError("Choose an available payment method", 422)

        now = datetime.now(UTC)
        name = " ".join(filter(None, [customer.first_name, customer.last_name])) or account.email
        order = Order(order_number=f"MEA-{now:%Y%m%d}-{secrets.token_hex(8).upper()}",
            customer_id=customer_id, checkout_key=data.idempotency_key, customer_name=name,
            customer_email=account.email, customer_phone=customer.phone, status="pending",
            payment_status="unpaid", fulfillment_status="pending", currency=data.currency,
            subtotal=subtotal, shipping_fee=shipping_fee, discount_amount=Decimal("0.00"),
            total_amount=total, shipping_address=shipping, billing_address=billing,
            customer_notes=data.customer_notes)
        session.add(order)
        session.flush()
        for entry, book, price, line in lines:
            session.add(OrderItem(order_id=order.id, book_id=book.id, book_title=book.title_en,
                book_title_ti=book.title_ti, author=book.author_en, author_ti=book.author_ti,
                book_cover_image_url=book.cover_image_url, book_format=book.book_format,
                quantity=entry.quantity, unit_price=price, currency=data.currency, line_subtotal=line))
        if provider is not None:
            delivery = Delivery(reference=f"DEL-{now:%Y%m%d}-{secrets.token_hex(8).upper()}",
                order_id=order.id, provider_id=provider.id, status="pending",
                recipient_name=shipping["recipient_name"], recipient_phone=shipping["phone"],
                address_snapshot=shipping, shipping_fee=shipping_fee, currency=data.currency,
                created_by=account.id, updated_by=account.id)
            session.add(delivery)
            session.flush()
            session.add(DeliveryStatusHistory(delivery_id=delivery.id, previous_status=None,
                new_status="pending", changed_by=account.id, reason="Customer order placed"))
        if method is not None and total > 0:
            payment = Payment(reference=f"PAY-{now:%Y%m%d}-{secrets.token_hex(8).upper()}",
                order_id=order.id, method_id=method.id, amount=total, currency=data.currency,
                status="pending", source="manual", recorded_by=account.id)
            session.add(payment)
            session.flush()
            payments.sync_order_status(session, order)
        for entry in entries:
            session.delete(entry)
        cart.updated_at = now
        session.commit()
        return get_customer_order(session, customer_id, order.order_number)
    except IntegrityError as error:
        session.rollback()
        existing = session.exec(select(Order.order_number).where(Order.customer_id == customer_id,
            Order.checkout_key == data.idempotency_key)).one_or_none()
        if existing:
            return get_customer_order(session, customer_id, existing)
        raise CheckoutError("Checkout could not be completed", 409) from error
    except Exception:
        session.rollback()
        raise


def cancel_customer_order(session: Session, customer_id: int, order_number: str) -> CustomerOrderRead:
    """Cancel an order while it remains pending and no payment is processing or paid."""
    try:
        order = session.exec(select(Order).where(Order.customer_id == customer_id,
            Order.order_number == order_number).with_for_update()).one_or_none()
        if order is None:
            raise CheckoutError("Order not found", 404)
        if order.status != "pending" or order.inventory_deducted:
            raise CheckoutError("This order can no longer be cancelled online", 409)
        payment_rows = session.exec(select(Payment).where(Payment.order_id == order.id)
            .order_by(col(Payment.id)).with_for_update()).all()
        if any(item.status in {"processing", "paid", "partially_refunded", "refunded"} for item in payment_rows):
            raise CheckoutError("Contact the store to cancel an order with a processed payment", 409)

        from app.services.orders import stage_status_change
        stage_status_change(session, order, "cancelled", customer_id, from_delivery=True)
        delivery = session.exec(select(Delivery).where(Delivery.order_id == order.id)
            .with_for_update()).one_or_none()
        if delivery is not None and delivery.status == "pending":
            delivery.status = "cancelled"
            delivery.updated_by = customer_id
            delivery.updated_at = datetime.now(UTC)
            session.add(delivery)
            session.add(DeliveryStatusHistory(delivery_id=delivery.id, previous_status="pending",
                new_status="cancelled", changed_by=customer_id, reason="Customer cancelled pending order"))
        for payment in payment_rows:
            if payment.status == "pending":
                payment.status = "cancelled"
                payment.updated_at = datetime.now(UTC)
                session.add(payment)
                session.add(PaymentStatusHistory(payment_id=payment.id,
                    previous_status="pending", new_status="cancelled", changed_by=customer_id,
                    reason="Customer cancelled pending order"))
        payments.sync_order_status(session, order)
        session.commit()
        return get_customer_order(session, customer_id, order_number)
    except Exception:
        session.rollback()
        raise
