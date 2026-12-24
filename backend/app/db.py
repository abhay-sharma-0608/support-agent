"""A made-up shop. Every customer, order and product here is invented.

Each browser gets its own copy of the orders, so visitors can't use up or see each other's refunds. "shop" says which copy.
"""
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException

from . import turso
from .config import settings

SCHEMA = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE orders (shop TEXT NOT NULL, id TEXT NOT NULL, customer_id INTEGER NOT NULL REFERENCES customers (id),
    status TEXT NOT NULL CHECK (status IN ('processing', 'shipped', 'delivered', 'cancelled')),
    ordered_on TEXT NOT NULL, delivered_on TEXT, PRIMARY KEY (shop, id));
CREATE TABLE items (shop TEXT NOT NULL, id INTEGER NOT NULL, order_id TEXT NOT NULL, name TEXT NOT NULL,
    price INTEGER NOT NULL, quantity INTEGER NOT NULL, final_sale INTEGER NOT NULL, refunded INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (shop, id), FOREIGN KEY (shop, order_id) REFERENCES orders (shop, id));
CREATE TABLE chats (id TEXT PRIMARY KEY, shop TEXT NOT NULL, customer_id INTEGER NOT NULL REFERENCES customers (id),
    status TEXT NOT NULL DEFAULT 'open', history TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL);
CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL REFERENCES chats (id),
    kind TEXT NOT NULL CHECK (kind IN ('customer', 'agent', 'tool', 'staff')), body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE requests (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL REFERENCES chats (id),
    shop TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('refund', 'cancel')), order_id TEXT NOT NULL,
    item_id INTEGER, amount INTEGER NOT NULL, reason TEXT NOT NULL, details TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'declined')),
    created_at TEXT NOT NULL, decided_at TEXT,
    FOREIGN KEY (shop, order_id) REFERENCES orders (shop, id), FOREIGN KEY (shop, item_id) REFERENCES items (shop, id));
CREATE TABLE sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL, visitor TEXT);
CREATE TABLE failed_sign_ins (at REAL NOT NULL);
CREATE UNIQUE INDEX one_request_per_item ON requests (shop, kind, order_id, COALESCE(item_id, 0));
"""

CUSTOMERS = [(1, "Meera Nair"), (2, "Kabir Rao"), (3, "Tara Das")]
# id, customer, status, ordered days ago, delivered days ago, [(item, price, quantity, final sale)]
ORDERS = [
    ("1001", 1, "delivered", 12, 6, [("Ceramic table lamp", 1299, 1, 0), ("Cotton cushion cover", 349, 2, 0)]),
    ("1002", 1, "shipped", 3, None, [("Wooden serving tray", 799, 1, 0)]),
    ("1003", 1, "delivered", 70, 62, [("Wall clock", 899, 1, 0)]),
    ("1004", 2, "processing", 1, None, [("Steel water bottle", 499, 2, 0)]),
    ("1005", 2, "delivered", 15, 9, [("Clearance photo frame", 249, 1, 1)]),
    ("1006", 3, "delivered", 20, 14, [("Bamboo bookshelf", 3499, 1, 0)]),
    ("1007", 3, "cancelled", 25, None, [("Desk organiser", 599, 1, 0)]),
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hour_ago() -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")


ready: set[str] = set()  # databases whose tables are known to exist


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """One transaction: everything inside is saved together, or not at all. Use write=False when only reading."""
    if settings.vercel and not settings.turso_database_url:
        raise HTTPException(503, "The shop's database isn't connected yet.")
    where = settings.turso_database_url or settings.database_path
    if where not in ready:
        with _transaction("BEGIN IMMEDIATE") as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'customers'").fetchone():
                _create(db)
            db.execute("CREATE TABLE IF NOT EXISTS usage (at REAL NOT NULL, kind TEXT NOT NULL, shop TEXT NOT NULL, network TEXT NOT NULL)")
        ready.add(where)
    with _transaction("BEGIN IMMEDIATE" if write else "BEGIN") as db:
        yield db


@contextmanager
def _transaction(begin: str) -> Iterator[sqlite3.Connection]:
    if settings.turso_database_url:
        db = turso.Connection()
    else:
        db = sqlite3.connect(settings.database_path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
    try:
        db.begin(begin) if settings.turso_database_url else db.execute(begin)
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
    finally:
        db.close()


def _create(db: sqlite3.Connection) -> None:
    for statement in filter(str.strip, SCHEMA.split(";")):  # Turso refuses blank commands
        db.execute(statement)
    db.executemany("INSERT INTO customers VALUES (?, ?)", CUSTOMERS)


def fresh_orders() -> list[dict]:
    """The orders every new shop starts with, dated from today."""
    def ago(days: int | None) -> str | None:
        return None if days is None else (date.today() - timedelta(days=days)).isoformat()

    number = iter(range(1, 1000))
    return [{"id": order_id, "customer_id": customer, "status": status, "ordered_on": ago(ordered), "delivered_on": ago(delivered),
             "items": [{"id": next(number), "name": n, "price": p, "quantity": q, "final_sale": f, "refunded": 0} for n, p, q, f in items]}
            for order_id, customer, status, ordered, delivered, items in ORDERS]


def open_shop(db: sqlite3.Connection, shop: str) -> None:
    """Make this browser's copy of the shop, unless it already has one."""
    if db.execute("SELECT 1 FROM orders WHERE shop = ?", (shop,)).fetchone():
        return
    for o in fresh_orders():
        db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)",
                   (shop, o["id"], o["customer_id"], o["status"], o["ordered_on"], o["delivered_on"]))
        db.executemany("INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       [(shop, i["id"], o["id"], i["name"], i["price"], i["quantity"], i["final_sale"], i["refunded"]) for i in o["items"]])


def add_event(db: sqlite3.Connection, chat_id: str, kind: str, body: dict) -> int:
    return db.execute("INSERT INTO events (chat_id, kind, body, created_at) VALUES (?, ?, ?, ?)",
               (chat_id, kind, json.dumps(body, ensure_ascii=False), now())).lastrowid
