"""Browser access policies for the storefront and the dashboard."""

import re

from apiflask import APIFlask
from flask import request
from flask_cors import CORS

from app.core.config import Settings


def init_cors(app: APIFlask, settings: Settings) -> None:
    def exact_origins(values: list[str]):
        return [re.compile(r"^" + re.escape(value) + r"\Z", re.IGNORECASE) for value in values]

    @app.after_request
    def vary_by_origin(response):
        if request.path.startswith("/api/"):
            response.vary.add("Origin")
        return response

    # Public catalog reads: anonymous, no credentials involved.
    CORS(
        app, resources={
            r"^/api/(?:health|books(?:/[^/]+)?)$": {"methods": ["GET", "HEAD"], "allow_headers": []},
            r"^/api/newsletter/(?:subscribe|confirm|unsubscribe)$": {
                "methods": ["GET", "POST"], "allow_headers": ["Content-Type"],
            },
        },
        origins=exact_origins(settings.cors_origins), always_send=False, intercept_exceptions=False,
    )
    # Authentication endpoints: credentialed so the HttpOnly session cookie can
    # be set and sent back. Origins stay exact — credentials are never combined
    # with wildcards. X-CSRF-Token precedes the CSRF protection phase.
    CORS(
        app, resources={
            r"^/api/auth/(?:register|login|password-reset/request|password-reset/confirm|verify-email/request|verify-email/confirm)$": {
                "methods": ["POST"], "allow_headers": ["Content-Type"],
            },
            r"^/api/auth/logout$": {
                "methods": ["POST"], "allow_headers": ["Authorization", "Content-Type", "X-CSRF-Token"],
            },
            r"^/api/auth/session$": {"methods": ["GET"], "allow_headers": []},
            r"^/api/customer/me(?:/addresses(?:/[0-9]+)?|/password)?$": {
                "methods": ["GET", "POST", "PATCH", "DELETE"],
                "allow_headers": ["Content-Type", "X-CSRF-Token"],
            },
            r"^/api/customer/cart(?:/items(?:/[0-9]+)?|/currency|/merge)?$": {
                "methods": ["GET", "POST", "PATCH", "DELETE"],
                "allow_headers": ["Content-Type", "X-CSRF-Token"],
            },
            r"^/api/customer/checkout/options$": {"methods": ["GET"], "allow_headers": []},
            r"^/api/customer/orders(?:/[^/]+(?:/(?:tracking|cancel))?)?$": {
                "methods": ["GET", "POST"],
                "allow_headers": ["Content-Type", "X-CSRF-Token"],
            },
        },
        origins=exact_origins(settings.cors_origins), supports_credentials=True,
        always_send=False, intercept_exceptions=False,
    )
    # Dashboard policy, evaluated first by Flask's reverse handler order.
    # Credentials flow for the session cookie during cross-origin development;
    # the production admin origin list stays empty by default.
    CORS(
        app, resources=r"^/api/.*$", origins=exact_origins(settings.admin_cors_origins),
        methods=["GET", "HEAD", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
        supports_credentials=True, always_send=False, intercept_exceptions=False,
    )
