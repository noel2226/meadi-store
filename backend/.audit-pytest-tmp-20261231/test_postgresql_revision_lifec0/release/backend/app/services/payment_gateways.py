"""Fail-closed provider adapter registry.

Providers are deliberately unavailable until their current merchant contract,
credentials, callback verification, and idempotency behavior are implemented.
Database `is_enabled` alone must never make a gateway appear operational.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class GatewayNotConfigured(RuntimeError):
    """An external payment provider has not been integrated and configured."""


@dataclass(frozen=True)
class GatewayPaymentRequest:
    payment_reference: str
    amount: Decimal
    currency: str
    return_url: str


@dataclass(frozen=True)
class GatewayRefundRequest:
    payment_reference: str
    refund_reference: str
    amount: Decimal
    currency: str


@dataclass(frozen=True)
class GatewayResult:
    provider_reference: str
    status: str


class GatewayAdapter(Protocol):
    provider: str
    available: bool

    def initiate_payment(self, request: GatewayPaymentRequest) -> GatewayResult: ...
    def check_status(self, provider_reference: str) -> GatewayResult: ...
    def verify_callback(self, body: bytes, headers: dict[str, str]) -> bool: ...
    def handle_callback(self, body: bytes, headers: dict[str, str]) -> GatewayResult: ...
    def process_refund(self, request: GatewayRefundRequest) -> GatewayResult: ...


class UnavailableGateway:
    provider: str
    available = False

    @property
    def unavailable_reason(self) -> str:
        return f"{self.provider} gateway is not configured for verified payment processing"

    def _unavailable(self):
        raise GatewayNotConfigured(self.unavailable_reason)

    def initiate_payment(self, request: GatewayPaymentRequest) -> GatewayResult:
        self._unavailable()

    def check_status(self, provider_reference: str) -> GatewayResult:
        self._unavailable()

    def verify_callback(self, body: bytes, headers: dict[str, str]) -> bool:
        self._unavailable()

    def handle_callback(self, body: bytes, headers: dict[str, str]) -> GatewayResult:
        self._unavailable()

    def process_refund(self, request: GatewayRefundRequest) -> GatewayResult:
        self._unavailable()


class MTNAdapter(UnavailableGateway):
    provider = "mtn"


class AirtelAdapter(UnavailableGateway):
    provider = "airtel"


class PesapalAdapter(UnavailableGateway):
    provider = "pesapal"


class FlutterwaveAdapter(UnavailableGateway):
    provider = "flutterwave"


ADAPTERS = {provider.provider: provider for provider in
            (MTNAdapter, AirtelAdapter, PesapalAdapter, FlutterwaveAdapter)}


def get_gateway(provider: str) -> GatewayAdapter:
    try:
        return ADAPTERS[provider]()
    except KeyError:
        raise ValueError("Unknown gateway provider") from None


def gateway_is_operational(provider: str) -> bool:
    """Return readiness without attempting network I/O or disclosing secrets."""
    try:
        return bool(get_gateway(provider).available)
    except ValueError:
        return False
