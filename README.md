# SmartBiz – Business Management System

A complete small-business app: billing with PDF invoices, products, live inventory, customers, sales reports, analytics and settings.
**Flask + SQLite + Chart.js**, with a responsive dashboard and light/dark themes.

## Run it in VS Code

**Requirements:** Python 3.9 or newer (check with `python --version`) and the VS Code *Python* extension.

1. Unzip the project, then in VS Code choose **File → Open Folder…** and pick the `SmartBiz` folder.
2. Open a terminal: **Terminal → New Terminal**.
3. Create a virtual environment:
   - Windows: `python -m venv .venv`
   - macOS / Linux: `python3 -m venv .venv`
4. Activate it:
   - Windows (PowerShell): `.venv\Scripts\Activate.ps1`
     (if blocked, run `Set-ExecutionPolicy -Scope Process Bypass` first)
   - Windows (cmd): `.venv\Scripts\activate.bat`
   - macOS / Linux: `source .venv/bin/activate`
5. If VS Code asks to use the new environment, click **Yes**. Otherwise press `Ctrl+Shift+P` → *Python: Select Interpreter* → choose `.venv`.
6. Install the dependencies: `pip install -r requirements.txt`
7. Start the app: `python run.py` (or open `run.py` and press **F5** / the ▶ button).
8. Open **http://127.0.0.1:5000** in your browser, click **Create an admin account**, and sign up.

Stop the server with `Ctrl+C`.

## Using it

1. **Settings**: set your business details, currency and default tax rate.
2. **Products**: add categories, then products (price, quantity, low-stock level).
3. **Customers**: add customers (optional; bills can be for a walk-in customer).
4. **New Bill**: add one or more products, choose customer and payment method, click **Create bill**.
   Stock reduces automatically and a bill that asks for more than the available stock is refused.
5. **Invoices**: view, print, download as PDF, or **void** an invoice (restores stock and removes it from sales totals).
6. **Inventory**: live levels (auto-refresh every 5 s), low-stock alerts, restock / remove / set count, and full update history.
7. **Sales Reports**: daily, weekly, monthly or a custom revenue range, each downloadable as PDF.
8. **Analytics**: revenue and sales trends, best sellers, category and payment breakdowns.

## Where is my data?

Everything is saved in `instance/smartbiz.db` (SQLite), created on first run. It survives restarts.
`instance/secret_key` keeps logins valid across restarts. **Back up or delete the `instance/` folder to keep or reset your data.**
Each account only ever sees its own data; every query is scoped to the logged-in user.

## Project layout

```
SmartBiz/
├── run.py                  # start the server
├── requirements.txt
├── smartbiz/
│   ├── __init__.py         # app factory, error handling, security headers
│   ├── schema.sql          # database tables
│   ├── db.py  utils.py     # database helpers, validation, CSRF, formatting
│   ├── auth.py dashboard.py products.py inventory.py
│   ├── billing.py customers.py reports.py settings.py   # one module per feature
│   ├── pdf.py              # PDF invoices and reports (ReportLab)
│   ├── templates/          # HTML (Jinja2)
│   └── static/             # css/, js/, fonts/
└── tests/test_app.py       # automated tests
```

## Notes

- **Charts need internet** the first time a page loads, because Chart.js comes from the jsDelivr CDN. Offline, the dashboard shows the same figures as lists instead.
- **Money** is stored as whole paise/cents, so totals never suffer floating-point errors. Tax is rounded half-up per bill.
- Changing the currency changes the symbol only; existing amounts are not converted.
- Deleting a product or customer hides it but keeps old invoices and stock history intact.
- Security: passwords are hashed (scrypt via Werkzeug), forms are CSRF-protected, login attempts are rate-limited, and all SQL uses bound parameters.
- This is built for local use. To put it on a network, run it behind a production server (e.g. `waitress`) with HTTPS rather than the built-in development server.

## Run the tests

```
pip install pytest
python -m pytest tests
```
