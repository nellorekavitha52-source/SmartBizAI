"""Shared helpers: authentication, CSRF, validation and formatting."""
import hmac
import re
import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from .db import one

CURRENCIES = {
    "INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "AED": "AED ",
    "SGD": "S$", "AUD": "A$", "CAD": "C$", "JPY": "¥",
}
PAYMENT_METHODS = ("Cash", "Card", "UPI", "Bank Transfer")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9 ()-]{6,20}$")


class ValidationError(Exception):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.message, self.field = message, field


# ---------- authentication & CSRF ----------
def load_user():
    g.user = g.settings = None
    uid = session.get("user_id")
    if uid:
        g.user = one("SELECT id, name, email FROM users WHERE id = ?", (uid,))
        if g.user:
            g.settings = one("SELECT * FROM settings WHERE user_id = ?", (uid,))
        else:
            session.clear()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.method != "GET" or request.path.startswith("/api/"):
                abort(401, "Your session has ended. Please log in again.")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)
    return session["csrf"]


def check_csrf():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    if not hmac.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
        abort(400, "Security token expired. Refresh the page and try again.")


# ---------- validation ----------
def text(data, field, label, required=False, max_len=120):
    value = str(data.get(field) or "").strip()
    if required and not value:
        raise ValidationError(f"{label} is required.", field)
    if len(value) > max_len:
        raise ValidationError(f"{label} must be at most {max_len} characters.", field)
    return value


def integer(data, field, label, minimum=0, maximum=1_000_000):
    raw = str(data.get(field, "")).strip()
    if not re.fullmatch(r"-?\d{1,9}", raw):
        raise ValidationError(f"{label} must be a whole number.", field)
    value = int(raw)
    if not minimum <= value <= maximum:
        raise ValidationError(f"{label} must be between {minimum} and {maximum}.", field)
    return value


def hundredths(data, field, label, maximum):
    """Parse a non-negative number with up to 2 decimals into an integer x100."""
    raw = str(data.get(field, "")).strip()
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValidationError(f"{label} must be a number.", field) from None
    if not value.is_finite() or value < 0 or value > maximum:
        raise ValidationError(f"{label} must be between 0 and {maximum}.", field)
    scaled = value * 100
    if scaled != scaled.to_integral_value():
        raise ValidationError(f"{label} can have at most 2 decimal places.", field)
    return int(scaled)


def email(data, field="email", required=False):
    value = text(data, field, "Email", required).lower()
    if value and not EMAIL_RE.match(value):
        raise ValidationError("Enter a valid email address.", field)
    return value


def phone(data, field="phone"):
    value = text(data, field, "Phone", max_len=20)
    if value and not PHONE_RE.match(value):
        raise ValidationError("Enter a valid phone number (6-20 digits).", field)
    return value


def parse_date(value, default):
    try:
        parsed = date.fromisoformat(value or "")
    except ValueError:
        return default
    return parsed if 2000 <= parsed.year <= 2100 else default


# ---------- formatting ----------
def format_amount(cents, currency):
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(int(cents)), 100)
    if currency == "INR" and whole >= 1000:   # Indian grouping: 12,34,567
        head, tail = str(whole)[:-3], str(whole)[-3:]
        head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
        grouped = f"{head},{tail}"
    else:
        grouped = f"{whole:,}"
    return f"{sign}{CURRENCIES.get(currency, currency + ' ')}{grouped}.{frac:02d}"


def money(cents):
    return format_amount(cents or 0, g.settings["currency"] if g.settings else "INR")


def decimal_str(value):
    return f"{value // 100}.{value % 100:02d}"


def pct(basis_points):
    return f"{basis_points / 100:g}%"


def nice_date(value, with_time=True):
    stamp = datetime.fromisoformat(value)
    return stamp.strftime("%d %b %Y, %I:%M %p" if with_time else "%d %b %Y")


def invoice_number(seq):
    return f"INV-{seq:05d}"
