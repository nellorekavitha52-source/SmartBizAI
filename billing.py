"""Bill creation, invoice history, voiding and PDF download."""
import re

from flask import Blueprint, Response, abort, flash, g, jsonify, render_template, request, url_for

from . import db, pdf, utils
from .products import log_stock
from .utils import ValidationError, login_required

bp = Blueprint("billing", __name__)


def owned_invoice(invoice_id):
    row = db.one("SELECT * FROM invoices WHERE id=? AND user_id=?", (invoice_id, g.user["id"]))
    if not row:
        abort(404, "Invoice not found.")
    return row


def items_for(invoice_id):
    return db.query("SELECT * FROM invoice_items WHERE invoice_id=? ORDER BY id", (invoice_id,))


@bp.get("/billing")
@login_required
def new():
    uid = g.user["id"]
    products = [dict(r) for r in db.query(
        """SELECT id,name,sku,price_cents,quantity FROM products
           WHERE user_id=? AND deleted=0 ORDER BY name COLLATE NOCASE""", (uid,))]
    customers = db.query("""SELECT id,name,phone FROM customers WHERE user_id=? AND deleted=0
                            ORDER BY name COLLATE NOCASE""", (uid,))
    return render_template("billing.html", products=products, customers=customers,
                           preselect=request.args.get("customer", type=int))


@bp.get("/invoices")
@login_required
def history():
    rows = db.query("SELECT * FROM invoices WHERE user_id=? ORDER BY id DESC", (g.user["id"],))
    return render_template("invoices.html", invoices=rows)


def _parse_lines(raw):
    if not isinstance(raw, list) or not raw:
        raise ValidationError("Add at least one product to the bill.", "items")
    if len(raw) > 100:
        raise ValidationError("A bill can have at most 100 lines.", "items")
    wanted = {}
    for line in raw:
        if not isinstance(line, dict):
            raise ValidationError("Invalid bill line.", "items")
        pid = utils.integer(line, "product_id", "Product", 1, 10**9 - 1)
        qty = utils.integer(line, "quantity", "Quantity", 1)
        wanted[pid] = wanted.get(pid, 0) + qty      # merge duplicate lines before the stock check
    return wanted


@bp.post("/billing")
@login_required
def create():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Invalid request.")
    uid = g.user["id"]
    wanted = _parse_lines(data.get("items"))
    tax_bp = utils.hundredths(data, "tax_rate", "Tax rate", 100)
    method = data.get("payment_method")
    if method not in utils.PAYMENT_METHODS:
        raise ValidationError("Choose a payment method.", "payment_method")
    request_id = str(data.get("request_id", ""))
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", request_id):
        raise ValidationError("Refresh the page and try again.")

    with db.transaction() as con:
        duplicate = con.execute("SELECT id FROM invoices WHERE user_id=? AND request_id=?",
                                (uid, request_id)).fetchone()
        if duplicate:
            return jsonify(ok=True, redirect=url_for("billing.view", invoice_id=duplicate["id"]))

        customer_id, name, phone = None, "Walk-in Customer", ""
        if data.get("customer_id"):
            cid = utils.integer(data, "customer_id", "Customer", 1, 10**9 - 1)
            customer = con.execute("SELECT * FROM customers WHERE id=? AND user_id=? AND deleted=0",
                                   (cid, uid)).fetchone()
            if not customer:
                raise ValidationError("Choose a valid customer.", "customer_id")
            customer_id, name, phone = customer["id"], customer["name"], customer["phone"]

        lines = []
        for pid, qty in wanted.items():
            p = con.execute("SELECT * FROM products WHERE id=? AND user_id=? AND deleted=0",
                            (pid, uid)).fetchone()
            if not p:
                raise ValidationError("A product on this bill no longer exists. Reload the page.", "items")
            if qty > p["quantity"]:
                raise ValidationError(
                    f"Insufficient stock for {p['name']}: {p['quantity']} available, {qty} requested.", "items")
            lines.append((p, qty, p["price_cents"] * qty))

        subtotal = sum(line[2] for line in lines)
        tax = (subtotal * tax_bp + 5000) // 10000          # round half up
        seq = con.execute("SELECT COALESCE(MAX(seq),0)+1 FROM invoices WHERE user_id=?", (uid,)).fetchone()[0]
        invoice_id = con.execute(
            """INSERT INTO invoices (user_id,seq,request_id,customer_id,customer_name,customer_phone,
                   subtotal_cents,tax_bp,tax_cents,total_cents,payment_method,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (uid, seq, request_id, customer_id, name, phone, subtotal, tax_bp, tax,
             subtotal + tax, method, db.now())).lastrowid
        for p, qty, total in lines:
            con.execute("""INSERT INTO invoice_items (invoice_id,product_id,product_name,unit_price_cents,
                               quantity,line_total_cents) VALUES (?,?,?,?,?,?)""",
                        (invoice_id, p["id"], p["name"], p["price_cents"], qty, total))
            con.execute("UPDATE products SET quantity=quantity-? WHERE id=?", (qty, p["id"]))
            log_stock(con, p["id"], -qty, p["quantity"] - qty, "Sale", utils.invoice_number(seq))
    flash(f"{utils.invoice_number(seq)} created and stock updated.")
    return jsonify(ok=True, redirect=url_for("billing.view", invoice_id=invoice_id))


@bp.get("/invoices/<int:invoice_id>")
@login_required
def view(invoice_id):
    return render_template("invoice.html", inv=owned_invoice(invoice_id), items=items_for(invoice_id))


@bp.get("/invoices/<int:invoice_id>/pdf")
@login_required
def download(invoice_id):
    inv = owned_invoice(invoice_id)
    name = f"{utils.invoice_number(inv['seq'])}.pdf"
    return Response(pdf.invoice_pdf(inv, items_for(invoice_id), g.settings), mimetype="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.post("/invoices/<int:invoice_id>/void")
@login_required
def void(invoice_id):
    with db.transaction() as con:
        inv = owned_invoice(invoice_id)
        if inv["status"] == "void":
            raise ValidationError("This invoice is already void.")
        for item in items_for(invoice_id):
            con.execute("UPDATE products SET quantity=quantity+? WHERE id=?",
                        (item["quantity"], item["product_id"]))
            balance = con.execute("SELECT quantity FROM products WHERE id=?",
                                  (item["product_id"],)).fetchone()[0]
            log_stock(con, item["product_id"], item["quantity"], balance, "Void",
                      utils.invoice_number(inv["seq"]))
        con.execute("UPDATE invoices SET status='void' WHERE id=?", (invoice_id,))
    flash("Invoice voided and stock restored.")
    return jsonify(ok=True, redirect=url_for("billing.view", invoice_id=invoice_id))
