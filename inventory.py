"""Live stock levels, adjustments and history."""
from flask import Blueprint, flash, g, jsonify, render_template, request, url_for

from . import db, utils
from .products import log_stock, owned_product
from .utils import ValidationError, login_required

bp = Blueprint("inventory", __name__)


def _levels():
    return db.query("""SELECT id,name,sku,quantity,low_stock,price_cents FROM products
                       WHERE user_id=? AND deleted=0 ORDER BY quantity, name""", (g.user["id"],))


@bp.get("/inventory")
@login_required
def index():
    history = db.query("""SELECT m.*, p.name AS product FROM stock_movements m
                          JOIN products p ON p.id=m.product_id
                          WHERE m.user_id=? ORDER BY m.id DESC LIMIT 200""", (g.user["id"],))
    items = _levels()
    return render_template(
        "inventory.html", products=items, history=history,
        units=sum(p["quantity"] for p in items),
        value=sum(p["quantity"] * p["price_cents"] for p in items),
        low=sum(1 for p in items if 0 < p["quantity"] <= p["low_stock"]),
        out=sum(1 for p in items if p["quantity"] == 0))


@bp.get("/api/inventory")
@login_required
def live():
    latest = db.one("SELECT COALESCE(MAX(id),0) n FROM stock_movements WHERE user_id=?", (g.user["id"],))["n"]
    return jsonify(latest=latest, products=[dict(p) for p in _levels()])


@bp.post("/inventory/adjust")
@login_required
def adjust():
    f = request.form
    pid = utils.integer(f, "product_id", "Product", 1, 10**9 - 1)
    mode = f.get("mode")
    if mode not in ("add", "remove", "set"):
        raise ValidationError("Choose an adjustment type.", "mode")
    amount = utils.integer(f, "amount", "Quantity", 0 if mode == "set" else 1)
    note = utils.text(f, "note", "Note", max_len=200)
    with db.transaction() as con:
        product = owned_product(pid)
        old = product["quantity"]
        new = amount if mode == "set" else old + amount if mode == "add" else old - amount
        if new < 0:
            raise ValidationError(f"Only {old} in stock; cannot remove {amount}.", "amount")
        if new > 1_000_000:
            raise ValidationError("Stock cannot exceed 1,000,000.", "amount")
        if new == old:
            raise ValidationError("That would not change the stock level.", "amount")
        con.execute("UPDATE products SET quantity=? WHERE id=?", (new, pid))
        reason = {"add": "Restock", "remove": "Removal", "set": "Stock count"}[mode]
        log_stock(con, pid, new - old, new, reason, note)
    flash(f"Stock updated for {product['name']}.")
    return jsonify(ok=True, redirect=url_for("inventory.index"))
