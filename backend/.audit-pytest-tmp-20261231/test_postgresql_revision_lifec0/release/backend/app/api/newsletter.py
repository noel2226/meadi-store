"""Public double opt-in newsletter routes and administrator reporting."""

import click
from apiflask import APIBlueprint, abort
from flask import current_app, make_response, request
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.schemas.newsletter import (NewsletterAcknowledgement, NewsletterActionResult,
                                    NewsletterSubscribe, NewsletterSubscriberDetail,
                                    NewsletterSubscriberPage, NewsletterUnsubscribe,
                                    SubscriberQuery)
from app.services import newsletter

newsletter_bp = APIBlueprint("newsletter", __name__, tag="Newsletter")
newsletter_admin_bp = APIBlueprint("newsletter_admin", __name__, tag="Newsletter administration")


@newsletter_bp.after_request
def no_store(response):
    response.cache_control.no_store = True
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@newsletter_bp.post("/newsletter/subscribe")
@newsletter_bp.input(NewsletterSubscribe)
@newsletter_bp.output(NewsletterAcknowledgement, status_code=202)
def subscribe(json_data: NewsletterSubscribe):
    settings = current_app.extensions["meadi_settings"]
    if not settings.newsletter_configured:
        abort(503, "Newsletter confirmation is temporarily unavailable.")
    session = get_session()
    try:
        subscriber_id = newsletter.subscribe(session, settings, json_data.email, request.remote_addr or "unknown")
        _, failed = newsletter.send_pending_confirmations(session, settings, 1, subscriber_id)
    except newsletter.NewsletterError as error:
        abort(error.status, error.message)
    except SQLAlchemyError:
        session.rollback()
        current_app.logger.warning("Newsletter subscription request failed (database error).")
        abort(503, "Newsletter subscription is temporarily unavailable.")
    if failed:
        abort(503, "Newsletter confirmation could not be sent. Please try again later.")
    # Same response for new, pending, and already subscribed email addresses.
    return {"message": "If a confirmation is needed, check your email for the link to finish subscribing."}


@newsletter_bp.get("/newsletter/confirm")
@newsletter_bp.output(NewsletterActionResult)
def confirm():
    token = request.args.get("token", "")
    return {"status": newsletter.confirm(get_session(), token)}


@newsletter_bp.post("/newsletter/unsubscribe")
@newsletter_bp.input(NewsletterUnsubscribe)
@newsletter_bp.output(NewsletterActionResult)
def unsubscribe(json_data: NewsletterUnsubscribe):
    return {"status": newsletter.unsubscribe(get_session(), json_data.token)}


@newsletter_admin_bp.before_request
@newsletter_admin_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    pass


@newsletter_admin_bp.after_request
def no_admin_cache(response):
    response.cache_control.no_store = True
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@newsletter_admin_bp.get("/admin/newsletter/subscribers")
@newsletter_admin_bp.input(SubscriberQuery, location="query")
@newsletter_admin_bp.output(NewsletterSubscriberPage)
def list_subscribers(query_data: SubscriberQuery):
    return newsletter.list_subscribers(get_session(), search=query_data.search, status=query_data.status,
                                       page=query_data.page, per_page=query_data.per_page)


@newsletter_admin_bp.get("/admin/newsletter/subscribers/export")
def export_subscribers():
    response = make_response(newsletter.subscribed_csv(get_session()))
    response.mimetype = "text/csv"
    response.headers["Content-Disposition"] = 'attachment; filename="newsletter-subscribers.csv"'
    response.cache_control.no_store = True
    return response


@newsletter_admin_bp.get("/admin/newsletter/subscribers/<int:subscriber_id>")
@newsletter_admin_bp.output(NewsletterSubscriberDetail)
def get_subscriber(subscriber_id: int):
    result = newsletter.get_subscriber(get_session(), subscriber_id)
    if result is None:
        abort(404, "Subscriber not found")
    return result


@click.command("send-pending-newsletter-confirmations")
@click.option("--limit", type=click.IntRange(1, 500), default=50, show_default=True)
def send_pending_newsletter_confirmations_command(limit: int):
    """Deliver queued newsletter confirmation emails (safe for cron use)."""
    settings = current_app.extensions["meadi_settings"]
    try:
        sent, failed = newsletter.send_pending_confirmations(get_session(), settings, limit)
    except (newsletter.NewsletterError, SQLAlchemyError) as error:
        current_app.logger.error("Newsletter delivery run failed (%s).", type(error).__name__)
        raise click.ClickException("Newsletter delivery could not complete.") from None
    click.echo(f"Newsletter confirmations delivered: {sent}; failed: {failed}.")
    if failed:
        raise click.ClickException("One or more newsletter confirmation emails failed.")
