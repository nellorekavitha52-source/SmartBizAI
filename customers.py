"""Customers and their purchase history."""
from flask import Blueprint, abort, flash, g, jsonify, render_template, request, url_for

from . import db, utils
from .utils import login_required

bp = Blueprint("customers", __name__)


def owned_customer(customer_id):
    row = db.one("SELECT * FROM customers WHERE id=? AND user_id=? AND deleted=0",
                 (customer_id, g.user["id"]))
    if not row:
        abort(404, "Customer not found.")
    return row


def _form():
    f = request.form
    return (utils.text(f, "name", "Customer name", True), utils.phone(f),
            utils.email(f), utils.text(f, "address", "Address", max_len=300))


@bp.get("/customers")
@login_required
def index():
    rows = db.query(
        """SELECT c.*, COUNT(i.id) AS orders, COALESCE(SUM(i.total_cents),0) AS spent
           FROM customers c LEFT JOIN invoices i ON i.customer_id=c.id AND i.status='paid'
           WHERE c.user_id=? AND c.deleted=0 GROUP BY c.id ORDER BY c.name COLLATE NOCASE""",
        (g.user["id"],))
    return render_template("customers.html", customers=rows)


@bp.post("/customers")
@login_required
def create():
    values = _form()
    db.get_db().execute("INSERT INTO customers (user_id,name,phone,email,address,created_at) VALUES (?,?,?,?,?,?)",
                        (g.user["id"], *values, db.now()))
    flash("Customer added.")
    target = "billing.new" if request.form.get("next") == "billing" else "customers.index"
    return jsonify(ok=True, redirect=url_for(target))


@bp.post("/customers/<int:customer_id>")
@login_required
def update(customer_id):
    owned_customer(customer_id)
    db.get_db().execute("UPDATE customers SET name=?,phone=?,email=?,address=? WHERE id=? AND user_id=?",
                        (*_form(), customer_id, g.user["id"]))
    flash("Customer updated.")
    back = url_for("customers.detail", customer_id=customer_id) if request.form.get("next") == "detail" \
        else url_for("customers.index")
    return jsonify(ok=True, redirect=back)


@bp.post("/customers/<int:customer_id>/delete")
@login_required
def delete(customer_id):
    owned_customer(customer_id)
    db.get_db().execute("UPDATE customers SET deleted=1 WHERE id=? AND user_id=?", (customer_id, g.user["id"]))
    flash("Customer deleted. Past invoices are kept.")
    return jsonify(ok=True, redirect=url_for("customers.index"))


@bp.get("/customers/<int:customer_id>")
@login_required
def detail(customer_id):
    customer = owned_customer(customer_id)
    invoices = db.query("SELECT * FROM invoices WHERE customer_id=? AND user_id=? ORDER BY id DESC",
                        (customer_id, g.user["id"]))
    paid = [i for i in invoices if i["status"] == "paid"]
    return render_template("customer.html", c=customer, invoices=invoices, orders=len(paid),
                           spent=sum(i["total_cents"] for i in paid))
