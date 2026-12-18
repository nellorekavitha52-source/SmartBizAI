import re
import pytest
from smartbiz import create_app


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "INSTANCE": str(tmp_path)})


def token(client):
    with client.session_transaction() as s:
        s.setdefault("csrf", "t" * 64)
        return s["csrf"]


class Api:
    def __init__(self, app):
        self.c = app.test_client()

    def post(self, url, data=None, json=None):
        t = token(self.c)
        return self.c.post(url, data=data, json=json, headers={"X-CSRF-Token": t})

    def signup(self, email="a@x.com", biz="Acme"):
        return self.post("/signup", {"name": "Ann", "business_name": biz, "email": email,
                                     "password": "password1", "confirm": "password1"})


@pytest.fixture
def a(app):
    api = Api(app)
    assert api.signup().json["ok"]
    return api


def add_product(a, name="Pen", price="10.50", qty="20", low="5"):
    r = a.post("/products", {"name": name, "price": price, "quantity": qty, "low_stock": low})
    assert r.json["ok"], r.json
    from smartbiz import db
    with a.c.application.app_context():
        return db.one("SELECT id FROM products WHERE name=?", (name,))["id"] if False else None


def pid(app, name):
    import sqlite3
    con = sqlite3.connect(app.config["DATABASE"])
    return con.execute("SELECT id FROM products WHERE name=?", (name,)).fetchone()[0]


def qty(app, name):
    import sqlite3
    return sqlite3.connect(app.config["DATABASE"]).execute(
        "SELECT quantity FROM products WHERE name=?", (name,)).fetchone()[0]


def test_auth_flow(app):
    a = Api(app)
    assert a.c.get("/").status_code == 302
    assert a.post("/signup", {"name": "A", "business_name": "B", "email": "bad", "password": "password1", "confirm": "password1"}).status_code == 400
    assert a.post("/signup", {"name": "A", "business_name": "B", "email": "a@x.com", "password": "short", "confirm": "short"}).status_code == 400
    assert a.signup().json["ok"]
    assert a.c.get("/").status_code == 200
    assert a.post("/signup", {"name": "A", "business_name": "B", "email": "a@x.com", "password": "password1", "confirm": "password1"}).status_code == 400
    a.post("/logout")
    assert a.c.get("/").status_code == 302
    assert a.post("/login", {"email": "a@x.com", "password": "wrong"}).status_code == 400
    assert a.post("/login", {"email": "a@x.com", "password": "password1"}).json["ok"]
    import sqlite3
    h = sqlite3.connect(app.config["DATABASE"]).execute("select password_hash from users").fetchone()[0]
    assert "password1" not in h and h.startswith(("scrypt", "pbkdf2"))


def test_csrf_required(app):
    a = Api(app)
    assert a.c.post("/login", data={"email": "a", "password": "b"}).status_code == 400


def test_all_pages_render(app, a):
    add_product(a)
    for url in ["/", "/products", "/inventory", "/billing", "/invoices", "/customers", "/reports",
                "/reports?period=weekly", "/reports?period=monthly", "/reports?period=revenue",
                "/analytics", "/analytics?days=365", "/settings", "/api/stats", "/api/inventory"]:
        assert a.c.get(url).status_code == 200, url


def test_product_validation_and_crud(app, a):
    assert a.post("/products", {"name": "", "price": "1", "quantity": "1", "low_stock": "1"}).status_code == 400
    assert a.post("/products", {"name": "X", "price": "-1", "quantity": "1", "low_stock": "1"}).status_code == 400
    assert a.post("/products", {"name": "X", "price": "1.234", "quantity": "1", "low_stock": "1"}).status_code == 400
    assert a.post("/products", {"name": "X", "price": "1", "quantity": "1.5", "low_stock": "1"}).status_code == 400
    assert a.post("/products", {"name": "X", "price": "nan", "quantity": "1", "low_stock": "1"}).status_code == 400
    add_product(a, "Pen")
    assert a.post("/products", {"name": "Dup", "sku": "S1", "price": "1", "quantity": "1", "low_stock": "1"}).json["ok"]
    assert a.post("/products", {"name": "Dup2", "sku": "s1", "price": "1", "quantity": "1", "low_stock": "1"}).status_code == 400
    p = pid(app, "Pen")
    r = a.post(f"/products/{p}", {"name": "Pen2", "price": "12", "quantity": "25", "original_quantity": "20", "low_stock": "3"})
    assert r.json["ok"] and qty(app, "Pen2") == 25
    assert "Pen2" in a.c.get("/products").get_data(as_text=True)
    assert a.post(f"/products/{p}/delete").json["ok"]
    assert "Pen2" not in a.c.get("/products").get_data(as_text=True)


def test_categories(app, a):
    assert a.post("/categories", {"name": "Stationery"}).json["ok"]
    assert a.post("/categories", {"name": "stationery"}).status_code == 400
    assert "Stationery" in a.c.get("/products").get_data(as_text=True)


def test_billing_updates_stock_and_totals(app, a):
    add_product(a, "Pen", "10.50", "20")
    p = pid(app, "Pen")
    r = a.post("/billing", json={"items": [{"product_id": p, "quantity": 3}, {"product_id": p, "quantity": 2}],
                                 "tax_rate": "18", "payment_method": "Cash", "request_id": "req-12345678"})
    assert r.json["ok"], r.json
    assert qty(app, "Pen") == 15
    import sqlite3
    row = sqlite3.connect(app.config["DATABASE"]).execute(
        "select subtotal_cents,tax_cents,total_cents from invoices").fetchone()
    assert row == (5250, 945, 6195)
    # duplicate submit does not double-sell
    r2 = a.post("/billing", json={"items": [{"product_id": p, "quantity": 5}], "tax_rate": "18",
                                  "payment_method": "Cash", "request_id": "req-12345678"})
    assert r2.json["ok"] and qty(app, "Pen") == 15
    assert "₹52.50" in a.c.get("/").get_data(as_text=True) or "₹61.95" in a.c.get("/").get_data(as_text=True)


def test_insufficient_stock_blocked(app, a):
    add_product(a, "Pen", "10", "5")
    p = pid(app, "Pen")
    r = a.post("/billing", json={"items": [{"product_id": p, "quantity": 3}, {"product_id": p, "quantity": 3}],
                                 "tax_rate": "0", "payment_method": "Cash", "request_id": "req-aaaaaaaa"})
    assert r.status_code == 400 and "Insufficient stock" in r.json["error"]
    assert qty(app, "Pen") == 5
    for bad in ({"items": []}, {"items": [{"product_id": p, "quantity": 0}]}, {"items": [{"product_id": p, "quantity": -2}]}):
        body = {"tax_rate": "0", "payment_method": "Cash", "request_id": "req-bbbbbbbb", **bad}
        assert a.post("/billing", json=body).status_code == 400
    assert a.post("/billing", json={"items": [{"product_id": p, "quantity": 1}], "tax_rate": "0",
                                    "payment_method": "Bitcoin", "request_id": "req-cccccccc"}).status_code == 400


def test_void_restores_stock(app, a):
    add_product(a, "Pen", "10", "5")
    p = pid(app, "Pen")
    a.post("/billing", json={"items": [{"product_id": p, "quantity": 4}], "tax_rate": "0",
                             "payment_method": "UPI", "request_id": "req-dddddddd"})
    assert qty(app, "Pen") == 1
    assert a.post("/invoices/1/void").json["ok"] and qty(app, "Pen") == 5
    assert a.post("/invoices/1/void").status_code == 400
    assert a.c.get("/api/stats").json["sales"] == 0


def test_inventory_adjust_and_history(app, a):
    add_product(a, "Pen", "10", "5")
    p = pid(app, "Pen")
    assert a.post("/inventory/adjust", {"product_id": p, "mode": "add", "amount": "10", "note": "supplier"}).json["ok"]
    assert qty(app, "Pen") == 15
    assert a.post("/inventory/adjust", {"product_id": p, "mode": "remove", "amount": "99"}).status_code == 400
    assert a.post("/inventory/adjust", {"product_id": p, "mode": "set", "amount": "2"}).json["ok"]
    page = a.c.get("/inventory").get_data(as_text=True)
    assert "Restock" in page and "Stock count" in page and "Opening stock" in page and "Low stock" in page


def test_customers_and_history(app, a):
    assert a.post("/customers", {"name": "Bob", "phone": "abc"}).status_code == 400
    assert a.post("/customers", {"name": "Bob", "phone": "+91 98765 43210", "email": "b@x.com"}).json["ok"]
    add_product(a, "Pen", "10", "5")
    p = pid(app, "Pen")
    a.post("/billing", json={"items": [{"product_id": p, "quantity": 1}], "customer_id": "1", "tax_rate": "0",
                             "payment_method": "Card", "request_id": "req-eeeeeeee"})
    assert "INV-00001" in a.c.get("/customers/1").get_data(as_text=True)
    assert a.post("/customers/1", {"name": "Bobby"}).json["ok"]
    assert a.post("/customers/1/delete").json["ok"]
    assert a.c.get("/customers/1").status_code == 404
    assert a.c.get("/invoices/1").status_code == 200       # history kept


def test_pdfs(app, a):
    add_product(a, "Pen ₹ <b>x</b>", "10", "5")
    p = pid(app, "Pen ₹ <b>x</b>")
    a.post("/billing", json={"items": [{"product_id": p, "quantity": 1}], "tax_rate": "5",
                             "payment_method": "Cash", "request_id": "req-ffffffff"})
    for url in ["/invoices/1/pdf", "/reports/pdf?period=daily", "/reports/pdf?period=monthly", "/reports/pdf?period=revenue"]:
        r = a.c.get(url)
        assert r.status_code == 200 and r.data.startswith(b"%PDF") and "attachment" in r.headers["Content-Disposition"], url


def test_reports_numbers(app, a):
    add_product(a, "Pen", "10", "50")
    p = pid(app, "Pen")
    for i in range(2):
        a.post("/billing", json={"items": [{"product_id": p, "quantity": 2}], "tax_rate": "10",
                                 "payment_method": "Cash", "request_id": f"req-gggggg{i}x"})
    html = a.c.get("/reports").get_data(as_text=True)
    assert "₹44.00" in html
    assert a.c.get("/reports?period=weekly&date=garbage").status_code == 200


def test_data_isolation(app, a):
    add_product(a, "Secret", "10", "5")
    p = pid(app, "Secret")
    a.post("/customers", {"name": "Private Person"})
    a.post("/billing", json={"items": [{"product_id": p, "quantity": 1}], "tax_rate": "0",
                             "payment_method": "Cash", "request_id": "req-hhhhhhhh"})
    b = Api(app)
    assert b.signup("b@x.com", "Other").json["ok"]
    for url in ["/invoices/1", "/invoices/1/pdf", "/customers/1"]:
        assert b.c.get(url).status_code == 404, url
    assert b.post(f"/products/{p}/delete").status_code == 404
    assert b.post(f"/products/{p}", {"name": "h", "price": "1", "quantity": "1", "original_quantity": "1", "low_stock": "1"}).status_code == 404
    assert b.post("/invoices/1/void").status_code == 404
    assert b.post("/inventory/adjust", {"product_id": p, "mode": "add", "amount": "5"}).status_code == 404
    assert b.post("/billing", json={"items": [{"product_id": p, "quantity": 1}], "tax_rate": "0",
                                    "payment_method": "Cash", "request_id": "req-iiiiiiii"}).status_code == 400
    assert b.post("/customers/1", {"name": "pwned"}).status_code == 404
    page = b.c.get("/products").get_data(as_text=True) + b.c.get("/customers").get_data(as_text=True)
    assert "Secret" not in page and "Private Person" not in page
    assert b.c.get("/api/stats").json["sales"] == 0


def test_settings_theme_currency(app, a):
    base = {"business_name": "New Name", "currency": "USD", "tax_rate": "7.5", "theme": "dark"}
    assert a.post("/settings", base).json["ok"]
    html = a.c.get("/settings").get_data(as_text=True)
    assert 'data-theme="dark"' in html and "New Name" in html
    assert a.post("/settings", {**base, "currency": "XXX"}).status_code == 400
    assert a.post("/settings", {**base, "tax_rate": "101"}).status_code == 400
    assert a.post("/settings/theme", json={"theme": "light"}).json["ok"]
    assert a.post("/settings/password", {"current": "bad", "password": "newpass12", "confirm": "newpass12"}).status_code == 400
    assert a.post("/settings/password", {"current": "password1", "password": "newpass12", "confirm": "newpass12"}).json["ok"]


def test_persistence_after_restart(tmp_path):
    inst = str(tmp_path)
    a = Api(create_app({"TESTING": True, "INSTANCE": inst}))
    a.signup()
    add_product(a, "Keep", "5", "5")
    b = Api(create_app({"TESTING": True, "INSTANCE": inst}))      # "restart"
    assert b.post("/login", {"email": "a@x.com", "password": "password1"}).json["ok"]
    assert "Keep" in b.c.get("/products").get_data(as_text=True)
