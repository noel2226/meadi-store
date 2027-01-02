"""Register all persistent models with SQLModel.metadata."""

from app.models.book import Book
from app.models.cart import ShoppingCart, ShoppingCartItem
from app.models.cover import BookCover
from app.models.customer import Customer, CustomerAddress
from app.models.delivery import Delivery, DeliveryProvider, DeliveryStatusHistory
from app.models.identity import AccessSession, Account, EmailVerification, PasswordReset, ResetRateLimit
from app.models.inventory import StockMovement
from app.models.order import Order, OrderItem
from app.models.newsletter import NewsletterSubscriber, NewsletterSubscriptionEvent
from app.models.payment import Payment, PaymentMethod, PaymentRefund, PaymentStatusHistory

__all__ = ["AccessSession", "Account", "Book", "BookCover", "ShoppingCart", "ShoppingCartItem", "Customer", "CustomerAddress", "Delivery", "DeliveryProvider", "DeliveryStatusHistory", "EmailVerification", "Order", "OrderItem", "Payment", "PaymentMethod", "PaymentRefund", "PaymentStatusHistory", "PasswordReset", "ResetRateLimit", "StockMovement"]
