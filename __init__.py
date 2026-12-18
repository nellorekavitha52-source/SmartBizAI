"""SmartBiz - Business Management System."""
import os
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request, session
from werkzeug.exceptions import HTTPException

from . import db, utils


def _secret_key(folder):
    """Create the session key once and reuse it, so logins survive restarts."""
    path = Path(folder) / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    if test_config and test_config.get("INSTANCE"):
        app.instance_path = test_config["INSTANCE"]
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.update(
        SECRET_KEY=_secret_key(app.instance_path),
        DATABASE=os.path.join(app.instance_path, "smartbiz.db"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=256 * 1024,
    )
    app.config.update(test_config or {})
    db.init_db(app)

    app.before_request(utils.load_user)
    app.before_request(utils.check_csrf)
    app.jinja_env.filters["money"] = utils.money
    app.jinja_env.filters["pct"] = utils.pct
    app.jinja_env.filters["nicedate"] = utils.nice_date
    app.jinja_env.filters["invno"] = utils.invoice_number
    app.jinja_env.filters["decimal"] = utils.decimal_str

    @app.context_processor
    def inject():
        return {"csrf_token": utils.csrf_token, "biz": g.get("settings"),
                "user": g.get("user"), "currencies": utils.CURRENCIES,
                "payment_methods": utils.PAYMENT_METHODS}

    from . import auth, billing, customers, dashboard, inventory, products, reports, settings
    for module in (auth, dashboard, products, inventory, billing, customers, reports, settings):
        app.register_blueprint(module.bp)

    def fail(message, code, field=None):
        if request.method != "GET" or request.path.startswith("/api/"):
            return jsonify(ok=False, error=message, field=field), code
        return render_template("error.html", code=code, message=message), code

    @app.errorhandler(utils.ValidationError)
    def invalid(error):
        return fail(error.message, 400, error.field)

    @app.errorhandler(HTTPException)
    def http_error(error):
        return fail(error.description, error.code)

    @app.errorhandler(sqlite3.OperationalError)
    def database_busy(error):
        app.logger.exception(error)
        return fail("The database is busy or unavailable. Please try again.", 503)

    @app.after_request
    def headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if session.get("user_id"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
