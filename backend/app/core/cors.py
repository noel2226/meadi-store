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

    # Flask applies after_request handlers in reverse order. The dashboard policy
    # is evaluated first, including for OPTIONS on shared catalog URLs.
    CORS(
        app, resources={
            r"^/api/(?:health|books(?:/[^/]+)?)$": {"methods": ["GET", "HEAD"], "allow_headers": []},
            r"^/api/auth/(?:register|login|password-reset/request|password-reset/confirm)$": {
                "methods": ["POST"], "allow_headers": ["Content-Type"],
            },
            r"^/api/auth/logout$": {"methods": ["POST"], "allow_headers": ["Authorization", "Content-Type"]},
        },
        origins=exact_origins(settings.cors_origins), always_send=False, intercept_exceptions=False,
    )
    CORS(
        app, resources=r"^/api/.*$", origins=exact_origins(settings.admin_cors_origins),
        methods=["GET", "HEAD", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"], always_send=False,
        intercept_exceptions=False,
    )
