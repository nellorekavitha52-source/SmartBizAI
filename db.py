"""SQLite connection handling."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from flask import current_app, g

SCHEMA = Path(__file__).with_name("schema.sql")


def get_db():
    if "db" not in g:
        # isolation_level=None: autocommit; multi-step writes use transaction()
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=10, isolation_level=None)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def transaction():
    """All-or-nothing write. BEGIN IMMEDIATE takes the write lock up front."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def query(sql, params=()):
    return get_db().execute(sql, params).fetchall()


def one(sql, params=()):
    return get_db().execute(sql, params).fetchone()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def init_db(app):
    with sqlite3.connect(app.config["DATABASE"]) as con:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.close()
    app.teardown_appcontext(close_db)
