"""Business profile, currency, tax, theme and password."""
from flask import Blueprint, flash, g, jsonify, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, utils
from .auth import check_password_strength
from .utils import ValidationError, login_required

bp = Blueprint("settings", __name__)


def _done(message):
    flash(message)
    return jsonify(ok=True, redirect=url_for("settings.index"))


@bp.get("/settings")
@login_required
def index():
    return render_template("settings.html")


@bp.post("/settings")
@login_required
def save():
    f = request.form
    currency, theme = f.get("currency"), f.get("theme")
    if currency not in utils.CURRENCIES:
        raise ValidationError("Choose a supported currency.", "currency")
    if theme not in ("light", "dark"):
        raise ValidationError("Choose a theme.", "theme")
    db.get_db().execute(
        """UPDATE settings SET business_name=?,address=?,phone=?,email=?,tax_id=?,currency=?,tax_bp=?,
               theme=?,invoice_note=? WHERE user_id=?""",
        (utils.text(f, "business_name", "Business name", True, 80),
         utils.text(f, "address", "Address", max_len=300), utils.phone(f), utils.email(f),
         utils.text(f, "tax_id", "Tax ID", max_len=40), currency,
         utils.hundredths(f, "tax_rate", "Tax rate", 100), theme,
         utils.text(f, "invoice_note", "Invoice note", max_len=200), g.user["id"]))
    return _done("Settings saved.")


@bp.post("/settings/theme")
@login_required
def theme():
    value = (request.get_json(silent=True) or {}).get("theme")
    if value not in ("light", "dark"):
        raise ValidationError("Invalid theme.")
    db.get_db().execute("UPDATE settings SET theme=? WHERE user_id=?", (value, g.user["id"]))
    return jsonify(ok=True)


@bp.post("/settings/password")
@login_required
def password():
    f = request.form
    stored = db.one("SELECT password_hash FROM users WHERE id=?", (g.user["id"],))["password_hash"]
    if not check_password_hash(stored, f.get("current", "")):
        raise ValidationError("Current password is incorrect.", "current")
    new = f.get("password", "")
    check_password_strength(new)
    if new != f.get("confirm", ""):
        raise ValidationError("Passwords do not match.", "confirm")
    db.get_db().execute("UPDATE users SET password_hash=? WHERE id=?",
                        (generate_password_hash(new), g.user["id"]))
    return _done("Password changed.")
