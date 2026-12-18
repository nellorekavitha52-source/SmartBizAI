"""Sales reports, analytics and the shared sales queries."""
from datetime import date, timedelta

from flask import Blueprint, Response, g, render_template, request

from . import db, pdf, utils
from .utils import login_required

bp = Blueprint("reports", __name__)
PERIODS = ("daily", "weekly", "monthly", "revenue")


def summary(start, end):
    """Totals for paid invoices between two dates (inclusive)."""
    row = db.one(
        """SELECT COUNT(*) AS sales, COALESCE(SUM(total_cents),0) AS revenue,
                  COALESCE(SUM(tax_cents),0) AS tax, COALESCE(SUM(subtotal_cents),0) AS net
           FROM invoices WHERE user_id=? AND status='paid' AND date(created_at) BETWEEN ? AND ?""",
        (g.user["id"], start.isoformat(), end.isoformat()))
    data = dict(row)
    data["average"] = round(data["revenue"] / data["sales"]) if data["sales"] else 0
    data["units"] = db.one(
        """SELECT COALESCE(SUM(it.quantity),0) AS n FROM invoice_items it
           JOIN invoices i ON i.id=it.invoice_id
           WHERE i.user_id=? AND i.status='paid' AND date(i.created_at) BETWEEN ? AND ?""",
        (g.user["id"], start.isoformat(), end.isoformat()))["n"]
    return data


def series(start, end, by_month=False):
    """One entry per day (or month), including periods with no sales."""
    size = 7 if by_month else 10
    rows = db.query(
        f"""SELECT substr(created_at,1,{size}) AS k, COUNT(*) AS sales, SUM(total_cents) AS revenue,
                   SUM(tax_cents) AS tax
            FROM invoices WHERE user_id=? AND status='paid' AND date(created_at) BETWEEN ? AND ?
            GROUP BY k""", (g.user["id"], start.isoformat(), end.isoformat()))
    found = {r["k"]: r for r in rows}
    out, day = [], start
    while day <= end:
        key = day.isoformat()[:size]
        r = found.get(key)
        out.append({"key": key, "label": day.strftime("%b %Y" if by_month else "%d %b"),
                    "sales": r["sales"] if r else 0, "revenue": r["revenue"] if r else 0,
                    "tax": r["tax"] if r else 0})
        day = (day.replace(day=1) + timedelta(days=32)).replace(day=1) if by_month \
            else day + timedelta(days=1)
    return out


def top_products(start, end, limit=8):
    return [dict(r) for r in db.query(
        """SELECT it.product_name AS name, SUM(it.quantity) AS units, SUM(it.line_total_cents) AS revenue
           FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id
           WHERE i.user_id=? AND i.status='paid' AND date(i.created_at) BETWEEN ? AND ?
           GROUP BY it.product_id ORDER BY units DESC, revenue DESC LIMIT ?""",
        (g.user["id"], start.isoformat(), end.isoformat(), limit))]


def _build_report():
    today = date.today()
    period = request.args.get("period", "daily")
    if period not in PERIODS:
        period = "daily"
    anchor = utils.parse_date(request.args.get("date"), today)
    start = end = anchor
    if period == "weekly":                         # Monday to Sunday
        start = anchor - timedelta(days=anchor.weekday())
        end = start + timedelta(days=6)
    elif period == "monthly":
        start = anchor.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    elif period == "revenue":
        start = utils.parse_date(request.args.get("from"), today.replace(month=1, day=1))
        end = utils.parse_date(request.args.get("to"), today)
        if start > end:
            start, end = end, start
        if (end - start).days > 1830:
            start = end - timedelta(days=1830)
    by_month = period == "revenue" and (end - start).days > 62
    invoices = db.query(
        """SELECT * FROM invoices WHERE user_id=? AND status='paid'
           AND date(created_at) BETWEEN ? AND ? ORDER BY created_at DESC, id DESC""",
        (g.user["id"], start.isoformat(), end.isoformat()))
    fmt = "%d %b %Y"
    label = start.strftime(fmt) if start == end else f"{start.strftime(fmt)} – {end.strftime(fmt)}"
    return {"period": period, "anchor": anchor, "start": start, "end": end, "label": label,
            "title": {"daily": "Daily Sales Report", "weekly": "Weekly Sales Report",
                      "monthly": "Monthly Sales Report", "revenue": "Revenue Report"}[period],
            "summary": summary(start, end), "series": series(start, end, by_month),
            "top": top_products(start, end), "invoices": invoices}


@bp.get("/reports")
@login_required
def index():
    return render_template("reports.html", r=_build_report())


@bp.get("/reports/pdf")
@login_required
def download():
    report = _build_report()
    name = f"{report['period']}-report-{report['start']}-to-{report['end']}.pdf"
    return Response(pdf.report_pdf(report, g.settings), mimetype="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.get("/analytics")
@login_required
def analytics():
    days = request.args.get("days", default=30, type=int)
    if days not in (7, 30, 90, 365):
        days = 30
    end = date.today()
    start = end - timedelta(days=days - 1)
    current = summary(start, end)
    previous = summary(start - timedelta(days=days), start - timedelta(days=1))
    change = None
    if previous["revenue"]:
        change = round((current["revenue"] - previous["revenue"]) * 100 / previous["revenue"], 1)

    def breakdown(sql):
        return [dict(r) for r in db.query(sql, (g.user["id"], start.isoformat(), end.isoformat()))]

    categories = breakdown(
        """SELECT COALESCE(c.name,'Uncategorised') AS name, SUM(it.line_total_cents) AS revenue
           FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id
           JOIN products p ON p.id=it.product_id LEFT JOIN categories c ON c.id=p.category_id
           WHERE i.user_id=? AND i.status='paid' AND date(i.created_at) BETWEEN ? AND ?
           GROUP BY 1 ORDER BY 2 DESC""")
    payments = breakdown(
        """SELECT payment_method AS name, SUM(total_cents) AS revenue FROM invoices
           WHERE user_id=? AND status='paid' AND date(created_at) BETWEEN ? AND ?
           GROUP BY 1 ORDER BY 2 DESC""")
    charts = {"series": series(start, end, by_month=days > 90), "top": top_products(start, end),
              "categories": categories, "payments": payments}
    return render_template("analytics.html", days=days, current=current, change=change, charts=charts)
