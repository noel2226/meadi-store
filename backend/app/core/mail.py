"""SMTP delivery for the private mail worker."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import Settings


logger = logging.getLogger(__name__)


class MailDeliveryError(Exception):
    """A delivery failure whose message is safe to report."""


def _deliver(settings: Settings, message: EmailMessage) -> None:
    """Send one prepared message over the configured transport.

    Missing or incomplete SMTP configuration fails closed with the same
    generic error as a relay failure. Relay error text is never propagated
    because it can quote the recipient, credentials or message body.
    """
    if not (settings.smtp_host and settings.smtp_from_email):
        logger.warning("Mail configuration incomplete: SMTP host or sender missing.")
        raise MailDeliveryError("SMTP delivery failed.")
    if bool(settings.smtp_username) != bool(settings.smtp_password):
        logger.warning("Mail configuration incomplete: SMTP credentials must be configured together.")
        raise MailDeliveryError("SMTP delivery failed.")
    stage = "tls_context"
    try:
        tls = ssl.create_default_context()
        stage = "connect"
        if settings.smtp_security == "ssl":
            connection = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=10, context=tls
            )
        else:
            connection = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
        with connection as smtp:
            if settings.smtp_security == "starttls":
                stage = "starttls"
                smtp.starttls(context=tls)
            if settings.smtp_username:
                stage = "authenticate"
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            stage = "transmit"
            smtp.send_message(message)
            stage = "close"
    except (OSError, smtplib.SMTPException, UnicodeError) as error:
        # Never log raw exception text, recipient maps, or tracebacks: SMTP
        # replies can contain credentials, recipients and message content.
        code = getattr(error, "smtp_code", None)
        logger.warning("Mail transport failed (stage=%s, type=%s, smtp_code=%s).",
                       stage, type(error).__name__, code if type(code) is int else "unknown")
        raise MailDeliveryError("SMTP delivery failed.") from error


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
