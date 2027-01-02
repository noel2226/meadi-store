# Payment provider readiness

Meadi's payment ledger and manual verification flow are operational. External methods remain hidden from customer checkout unless an adapter reports that it is fully configured. Enabling an external `PaymentMethod` record by itself does not activate payments. The current adapter registry fails closed; it cannot create or confirm a gateway payment.

## Manual methods

- Bank Transfer is available only when an administrator creates/enables a `provider=manual`, `method_type=bank_transfer` record and supplies customer-facing transfer instructions.
- Cash on Delivery is available only when an administrator creates/enables a `provider=manual`, `method_type=cash_on_delivery` record.
- Both are recorded as pending; only the existing administrator verification workflow can mark a received payment paid. The local database currently has Cash on Delivery configured and no eligible delivery provider priced for either UGX or USD. Physical-book checkout remains unavailable until an administrator configures a provider fee in each currency the store intends to accept.

## Online methods

### MTN Mobile Money

MTN's current developer platform requires a product-specific application and approval. MTN says authentication may be API-key or OAuth depending on the selected product; the public general documentation does not establish the current Uganda collections contract for this merchant. Select the Uganda collections product in the [official MTN developer portal](https://developers.mtn.com/), obtain its current product documentation, sandbox application, and credentials, and supply the callback/authentication requirements before enabling an adapter. No endpoint or request shape has been guessed here.

### Airtel Money

Airtel's official portal manages applications by operating country and exposes the API library after merchant sign-in. Airtel describes merchant collection APIs, but the current Uganda-specific endpoint, payload, authentication, status-enquiry, and callback-signature contract is not public on the logged-out documentation pages. Obtain that contract and Uganda sandbox merchant credentials from the [official Airtel developer portal](https://developers.airtel.africa/). The adapter remains unavailable until those exact materials are available.

### Visa and Mastercard

Pesapal API 3.0 publicly documents a hosted payment page, order submission, transaction status lookup, and IPN notifications. Its docs say browser redirects and IPNs do not contain a payment result; the backend must call status lookup and only accept the provider's completed status. Pesapal is a real candidate for hosted card acceptance, but Meadi has no merchant credentials, registered production callback/IPN URL, or verified supported-currency configuration. No Pesapal checkout is exposed yet. See the [Pesapal API overview](https://developer.pesapal.com/overview/), [submit order](https://developer.pesapal.com/api/submit-order/), [transaction status](https://developer.pesapal.com/api/transaction-status/), and [IPN handling](https://developer.pesapal.com/guides/ipn/).

Until provider-specific onboarding is supplied and tested, MTN, Airtel, Visa, and Mastercard are unavailable. Do not create enabled gateway method records to work around this gate. Payment-method setup is not payment processing, and a callback URL or browser return must never be treated as proof of payment.

## Activation checklist

Before activating an online provider, add its real server-side adapter and environment-backed credentials; define its idempotency and reconciliation behavior; validate callback authenticity or fetch status from the provider; persist provider references and status history transactionally; test duplicate, delayed, failed, and replayed events in sandbox; and only then expose its methods through checkout. Do not place provider secrets in Vite variables or `PaymentMethod.public_metadata`.
