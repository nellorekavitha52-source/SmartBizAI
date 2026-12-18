"""Products and categories."""
from flask import Blueprint, abort, flash, g, jsonify, render_template, request, url_for

from . import db, utils
from .utils import ValidationError, login_required

bp = Blueprint("products", __name__)


def owned_product(product_id):
    row = db.one("SELECT * FROM products WHERE id=? AND user_id=? AND deleted=0",
                 (product_id, g.user["id"]))
    if not row:
        abort(404, "Product not found.")
    return row


def log_stock(con, product_id, change, balance, reason, note=""):
    con.execute("""INSERT INTO stock_movements (user_id,product_id,change,balance,reason,note,created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (g.user["id"], product_id, change, balance, reason, note, db.now()))


def _form():
    f = request.form
    data = {
        "name": utils.text(f, "name", "Product name", True),
        "sku": utils.text(f, "sku", "SKU", max_len=40),
        "price_cents": utils.hundredths(f, "price", "Price", 10_000_000),
        "quantity": utils.integer(f, "quantity", "Quantity"),
        "low_stock": utils.integer(f, "low_stock", "Low stock level"),
        "category_id": None,
    }
    if f.get("category_id"):
        cat = db.one("SELECT id FROM categories WHERE id=? AND user_id=?",
                     (utils.integer(f, "category_id", "Category", 1, 10**9 - 1), g.user["id"]))
        if not cat:
            raise ValidationError("Choose a valid category.", "category_id")
        data["category_id"] = cat["id"]
    return data


def _check_sku(con, sku, product_id=0):
    if sku and con.execute("""SELECT 1 FROM products WHERE user_id=? AND lower(sku)=lower(?)
                              AND deleted=0 AND id<>?""", (g.user["id"], sku, product_id)).fetchone():
        raise ValidationError("Another product already uses this SKU.", "sku")


def _done(message):
    flash(message)
    return jsonify(ok=True, redirect=url_for("products.index"))


@bp.get("/products")
@login_required
def index():
    uid = g.user["id"]
    items = db.query("""SELECT p.*, c.name AS category FROM products p
                        LEFT JOIN categories c ON c.id=p.category_id
                        WHERE p.user_id=? AND p.deleted=0 ORDER BY p.name COLLATE NOCASE""", (uid,))
    categories = db.query("""SELECT c.id, c.name, COUNT(p.id) AS count FROM categories c
                             LEFT JOIN products p ON p.category_id=c.id AND p.deleted=0
                             WHERE c.user_id=? GROUP BY c.id ORDER BY c.name""", (uid,))
    return render_template("products.html", products=items, categories=categories)


@bp.post("/products")
@login_required
def create():
    d = _form()
    with db.transaction() as con:
        _check_sku(con, d["sku"])
        pid = con.execute(
            """INSERT INTO products (user_id,category_id,name,sku,price_cents,quantity,low_stock,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (g.user["id"], d["category_id"], d["name"], d["sku"], d["price_cents"],
             d["quantity"], d["low_stock"], db.now())).lastrowid
        if d["quantity"]:
            log_stock(con, pid, d["quantity"], d["quantity"], "Opening stock")
    return _done("Product added.")


@bp.post("/products/<int:product_id>")
@login_required
def update(product_id):
    d = _form()
    seen = utils.integer(request.form, "original_quantity", "Original quantity")
    with db.transaction() as con:
        old = owned_product(product_id)
        _check_sku(con, d["sku"], product_id)
        # Only change stock if the user edited it, so a sale made meanwhile isn't overwritten.
        quantity = old["quantity"]
        if d["quantity"] != seen:
            if old["quantity"] != seen:
                raise ValidationError("Stock changed while you were editing. Reload and try again.", "quantity")
            quantity = d["quantity"]
        con.execute("""UPDATE products SET category_id=?,name=?,sku=?,price_cents=?,quantity=?,low_stock=?
                       WHERE id=? AND user_id=?""",
                    (d["category_id"], d["name"], d["sku"], d["price_cents"], quantity,
                     d["low_stock"], product_id, g.user["id"]))
        if quantity != old["quantity"]:
            log_stock(con, product_id, quantity - old["quantity"], quantity, "Manual edit")
    return _done("Product updated.")


@bp.post("/products/<int:product_id>/delete")
@login_required
def delete(product_id):
    owned_product(product_id)
    # Soft delete keeps old invoices and stock history intact.
    db.get_db().execute("UPDATE products SET deleted=1 WHERE id=? AND user_id=?",
                        (product_id, g.user["id"]))
    return _done("Product deleted.")


@bp.post("/categories")
@login_required
def add_category():
    name = utils.text(request.form, "name", "Category name", True, 50)
    with db.transaction() as con:
        if con.execute("SELECT 1 FROM categories WHERE user_id=? AND name=?",
                       (g.user["id"], name)).fetchone():
            raise ValidationError("That category already exists.", "name")
        con.execute("INSERT INTO categories (user_id,name) VALUES (?,?)", (g.user["id"], name))
    return _done("Category added.")


@bp.post("/categories/<int:category_id>/delete")
@login_required
def delete_category(category_id):
    cur = db.get_db().execute("DELETE FROM categories WHERE id=? AND user_id=?",
                              (category_id, g.user["id"]))
    if not cur.rowcount:
        abort(404, "Category not found.")
    return _done("Category deleted. Its products are now uncategorised.")
