"""Signup, login and logout."""
import time

from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, utils
from .utils import ValidationError

bp = Blueprint("auth", __name__)
_failures = {}                 # email -> [timestamps]; slows password guessing
MAX_FAILURES, WINDOW = 5, 300
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def check_password_strength(password, field="password"):
    if len(password) < 8 or len(password) > 128:
        raise ValidationError("Password must be 8-128 characters.", field)
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise ValidationError("Password needs at least one letter and one number.", field)


def _start_session(user_id):
    session.clear()
    session.permanent = True
    session["user_id"] = user_id


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return redirect(url_for("dashboard.index")) if g.user else render_template("signup.html")
    f = request.form
    name = utils.text(f, "name", "Your name", True, 80)
    business = utils.text(f, "business_name", "Business name", True, 80)
    address = utils.email(f, required=True)
    password = f.get("password", "")
    check_password_strength(password)
    if password != f.get("confirm", ""):
        raise ValidationError("Passwords do not match.", "confirm")
    hashed = generate_password_hash(password)
    with db.transaction() as con:
        if con.execute("SELECT 1 FROM users WHERE email = ?", (address,)).fetchone():
            raise ValidationError("An account with this email already exists.", "email")
        uid = con.execute(
            "INSERT INTO users (name, email, password_hash, created_at) VALUES (?,?,?,?)",
            (name, address, hashed, db.now())).lastrowid
        con.execute("INSERT INTO settings (user_id, business_name, email) VALUES (?,?,?)",
                    (uid, business, address))
    _start_session(uid)
    flash("Welcome to SmartBiz! Add your first product to get started.")
    return jsonify(ok=True, redirect=url_for("dashboard.index"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return redirect(url_for("dashboard.index")) if g.user else render_template("login.html")
    address = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    if not address or not password:
        raise ValidationError("Enter your email and password.", "email" if not address else "password")
    recent = [t for t in _failures.get(address, []) if time.time() - t < WINDOW]
    if len(recent) >= MAX_FAILURES:
        raise ValidationError("Too many failed attempts. Try again in a few minutes.")
    user = db.one("SELECT * FROM users WHERE email = ?", (address,))
    valid = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
    if not user or not valid:
        _failures[address] = recent + [time.time()]
        raise ValidationError("Incorrect email or password.", "password")
    _failures.pop(address, None)
    _start_session(user["id"])
    return jsonify(ok=True, redirect=url_for("dashboard.index"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
