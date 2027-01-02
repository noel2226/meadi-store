import smtplib
from email.message import EmailMessage

import pytest
from pydantic import SecretStr

from app.core import mail
from app.core.config import Settings


@pytest.mark.parametrize("stage,error", [
    ("connect", OSError("private transport detail")),
    ("starttls", smtplib.SMTPNotSupportedError("private transport detail")),
    ("authenticate", smtplib.SMTPAuthenticationError(535, b"private transport detail")),
    ("transmit", smtplib.SMTPDataError(554, b"private transport detail")),
])
def test_smtp_diagnostics_preserve_cause_without_logging_secrets(stage, error, monkeypatch, caplog):
    settings = Settings(_env_file=None, database_url="postgresql+psycopg://localhost/unused",
                        smtp_host="mail.example.org", smtp_from_email="sender@example.org",
                        smtp_username="private-user", smtp_password=SecretStr("private-password"))
    calls = []

    class Transport:
        def __init__(self, *args, **kwargs):
            self.step("connect")
        def step(self, name):
            calls.append(name)
            if name == stage:
                raise error
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def starttls(self, **kwargs):
            self.step("starttls")
        def login(self, *args):
            self.step("authenticate")
        def send_message(self, *args):
            self.step("transmit")

    monkeypatch.setattr(mail.smtplib, "SMTP", Transport)
    with pytest.raises(mail.MailDeliveryError) as caught:
        mail._deliver(settings, EmailMessage())
    assert caught.value.__cause__ is error
    assert str(caught.value) == "SMTP delivery failed."
    assert f"stage={stage}" in caplog.text and type(error).__name__ in caplog.text
    assert calls[-1] == stage
    for secret in ("private transport detail", "private-password", "private-user", "sender@example.org"):
        assert secret not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


def test_incomplete_smtp_configuration_is_distinguished_without_connecting(monkeypatch, caplog):
    settings = Settings(_env_file=None, database_url="postgresql+psycopg://localhost/unused")
    monkeypatch.setattr(mail.smtplib, "SMTP", lambda *a, **k: pytest.fail("Must not connect"))
    with pytest.raises(mail.MailDeliveryError):
        mail._deliver(settings, EmailMessage())
    assert "configuration incomplete" in caplog.text
