from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from pydantic import SecretStr
from sqlmodel import Session, select

from app.models.newsletter import NewsletterSubscriber
from app.services import newsletter
from app.core.mail import MailDeliveryError


def configured(client):
    settings = client.application.extensions["meadi_settings"]
    settings.smtp_host = "smtp.example.org"
    settings.smtp_from_email = "store@example.org"
    settings.newsletter_token_secret = SecretStr("n" * 48)
    settings.storefront_base_url = "https://store.example.org/"
    return settings


def test_newsletter_double_opt_in_and_resubscribe(client, engine, monkeypatch):
    configured(client)
    messages = []
    monkeypatch.setattr(newsletter, "send_newsletter_confirmation",
                        lambda settings, email, confirm_url, unsubscribe_url: messages.append((email, confirm_url, unsubscribe_url)))
    response = client.post("/api/newsletter/subscribe", json={"email": " Reader@Example.org ", "consent": True})
    assert response.status_code == 202 and "confirmation" in response.json["message"]
    assert messages[0][0] == "reader@example.org"
    token = parse_qs(urlparse(messages[0][1]).query)["token"][0]
    with Session(engine) as session:
        row = session.exec(select(NewsletterSubscriber)).one()
        assert row.status == "pending" and token not in (row.confirmation_token_hash or "")
        assert len(row.confirmation_token_hash) == 64
    assert client.get("/api/newsletter/confirm", query_string={"token": token}).json == {"status": "subscribed"}
    assert client.get("/api/newsletter/confirm", query_string={"token": token}).json == {"status": "already_confirmed"}
    unsubscribe_token = parse_qs(urlparse(messages[0][2]).query)["token"][0]
    assert client.post("/api/newsletter/unsubscribe", json={"token": unsubscribe_token}).json == {"status": "unsubscribed"}
    assert client.post("/api/newsletter/unsubscribe", json={"token": unsubscribe_token}).json == {"status": "invalid"}
    assert client.post("/api/newsletter/subscribe", json={"email": "reader@example.org", "consent": True}).status_code == 202
    assert len(messages) == 2
    with Session(engine) as session:
        row = session.exec(select(NewsletterSubscriber)).one()
        assert row.status == "pending" and row.unsubscribed_at is None and row.consent_at


def test_newsletter_rejects_bad_email_and_missing_consent(client):
    configured(client)
    assert client.post("/api/newsletter/subscribe", json={"email": "not-an-email", "consent": True}).status_code == 422
    assert client.post("/api/newsletter/subscribe", json={"email": "reader@example.org", "consent": False}).status_code == 422
    assert client.post("/api/newsletter/subscribe", json={"email": "reader@example.org"}).status_code == 422


def test_newsletter_expiry_duplicate_ack_and_rate_limit(client, engine, monkeypatch):
    configured(client)
    monkeypatch.setattr(newsletter, "send_newsletter_confirmation", lambda *args: None)
    body = {"email": "reader@example.org", "consent": True}
    first = client.post("/api/newsletter/subscribe", json=body)
    second = client.post("/api/newsletter/subscribe", json=body)
    assert first.status_code == second.status_code == 202
    assert first.json == second.json
    with Session(engine) as session:
        row = session.exec(select(NewsletterSubscriber)).one()
        token = newsletter._token(configured(client), "confirm", row.id, row.confirmation_nonce)
        row.confirmation_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.add(row)
        session.commit()
    assert client.get("/api/newsletter/confirm", query_string={"token": token}).json == {"status": "expired"}
    responses = [client.post("/api/newsletter/subscribe", json=body).status_code for _ in range(4)]
    assert responses == [202, 202, 202, 429]


def test_newsletter_delivery_failure_is_not_reported_as_success(client, engine, monkeypatch):
    configured(client)
    def fail(*args):
        raise MailDeliveryError("private SMTP details")
    monkeypatch.setattr(newsletter, "send_newsletter_confirmation", fail)
    response = client.post("/api/newsletter/subscribe", json={"email": "reader@example.org", "consent": True})
    assert response.status_code == 503
    assert "private SMTP details" not in response.text
    with Session(engine) as session:
        row = session.exec(select(NewsletterSubscriber)).one()
        assert row.status == "pending" and row.delivery_attempts == 1


def test_newsletter_admin_auth_listing_and_export(client, admin_client, engine):
    with Session(engine) as session:
        session.add(NewsletterSubscriber(email="member@example.org", status="subscribed"))
        session.add(NewsletterSubscriber(email="pending@example.org", status="pending"))
        session.commit()
    anonymous = client.application.test_client(use_cookies=False)
    assert anonymous.get("/api/admin/newsletter/subscribers").status_code == 401
    page = admin_client.get("/api/admin/newsletter/subscribers", query_string={"search": "member", "status": "subscribed"})
    assert page.status_code == 200 and page.json["total"] == 1
    assert page.json["stats"]["pending"] == 1 and page.json["stats"]["subscribed"] == 1
    assert "confirmation_token_hash" not in page.text and "unsubscribe_token_hash" not in page.text
    export = admin_client.get("/api/admin/newsletter/subscribers/export")
    assert export.status_code == 200 and export.mimetype == "text/csv"
    assert "member@example.org" in export.text and "pending@example.org" not in export.text
