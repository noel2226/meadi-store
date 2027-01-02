"""SMTP delivery for the private mail worker."""

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import Settings


class MailDeliveryError(Exception):
    """A delivery failure whose message is safe to report."""


def _deliver(settings: Settings, message: EmailMessage) -> None:
    """Send one prepared message over the configured transport.

    Missing or incomplete SMTP configuration fails closed with the same
    generic error as a relay failure. Relay error text is never propagated
    because it can quote the recipient, credentials or message body.
    """
    if not (settings.smtp_host and settings.smtp_from_email):
        raise MailDeliveryError("SMTP delivery failed.")
    if bool(settings.smtp_username) != bool(settings.smtp_password):
        raise MailDeliveryError("SMTP delivery failed.")
    tls = ssl.create_default_context()
    try:
        if settings.smtp_security == "ssl":
            connection = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=10, context=tls
            )
        else:
            connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
        with connection as smtp:
            if settings.smtp_security == "starttls":
                smtp.starttls(context=tls)
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException, UnicodeError):
        # Relay error text can quote the recipient, credentials or message body.
        raise MailDeliveryError("SMTP delivery failed.") from None


def _compose(settings: Settings, email: str, subject: str, body: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = settings.smtp_from_email
    message["To"] = email
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid()
    message["Subject"] = subject
    message.set_content(body)
    return message


def send_reset_code(settings: Settings, email: str, code: str) -> None:
    message = _compose(
        settings, email, "Meadi Store password reset",
        f"Your Meadi Store password reset code is {code}.\n\n"
        "It expires in 10 minutes. Enter it in the password reset form. If you did not request a reset, "
        "you can ignore this email.",
    )
    _deliver(settings, message)


def send_verification_code(settings: Settings, email: str, code: str) -> None:
    message = _compose(
        settings, email, "Verify your Meadi Store email address",
        f"Your Meadi Store verification code is {code}.\n\n"
        "It expires in 10 minutes. Enter it in the registration form to activate your account. "
        "If you did not create a Meadi Store account, you can ignore this email.",
    )
    _deliver(settings, message)


def send_newsletter_confirmation(settings: Settings, email: str,
                                 confirmation_url: str, unsubscribe_url: str) -> None:
    message = _compose(
        settings, email, "Confirm your Meadi Store newsletter subscription",
        "Meadi Store newsletter subscription\n\n"
        "You asked to receive voluntary store updates about books and announcements. "
        "You are not subscribed until you confirm using this link:\n"
        f"{confirmation_url}\n\n"
        "If you did not request this, ignore this email. You may also unsubscribe without signing in:\n"
        f"{unsubscribe_url}\n",
    )
    _deliver(settings, message)
