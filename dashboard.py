"""Dashboard with live statistics."""
from datetime import date, timedelta

from flask import Blueprint, g, jsonify, render_template

from . import db, reports
from .utils import login_required, money

bp = Blueprint("dashboard", __name__)


def stats():
    uid = g.user["id"]
    row = db.one("""SELECT COALESCE(SUM(total_cents),0) AS revenue, COUNT(*) AS sales
                    FROM invoices WHERE user_id=? AND status='paid'""", (uid,))
    return {
        "revenue": money(row["revenue"]),
        "sales": row["sales"],
        "products": db.one("SELECT COUNT(*) n FROM products WHERE user_id=? AND deleted=0", (uid,))["n"],
        "customers": db.one("SELECT COUNT(*) n FROM customers WHERE user_id=? AND deleted=0", (uid,))["n"],
        "today": money(reports.summary(date.today(), date.today())["revenue"]),
    }


@bp.get("/")
@login_required
def index():
    uid, today = g.user["id"], date.today()
    recent = db.query("SELECT * FROM invoices WHERE user_id=? ORDER BY id DESC LIMIT 8", (uid,))
    low = db.query("""SELECT * FROM products WHERE user_id=? AND deleted=0 AND quantity<=low_stock
                      ORDER BY quantity LIMIT 6""", (uid,))
    charts = {"series": reports.series(today - timedelta(days=13), today),
              "top": reports.top_products(today - timedelta(days=29), today, 5)}
    return render_template("dashboard.html", stats=stats(), recent=recent, low=low, charts=charts)


@bp.get("/api/stats")
@login_required
def api_stats():
    return jsonify(stats())
