"""What the agent is allowed to do. The rules live here in code, so no wording can talk the agent past them.

The customer comes from the chat, never from the AI, so one customer can't reach another's orders.
Refunds and cancellations only create a request. Money and orders change when staff approve it.
"""
import sqlite3
from datetime import date

from . import policies
from .config import settings
from .db import now

REASONS = ["changed_mind", "damaged", "wrong_item"]


def _tool(name: str, description: str, **fields: dict) -> dict:
    return {"type": "function", "name": name, "description": description,
            "parameters": {"type": "object", "properties": fields, "required": list(fields)}}


TEXT = {"type": "string"}
TOOLS = [
    _tool("list_orders", "List this customer's orders."),
    _tool("get_order", "Get one order with its items, delivery dates and any refund or cancellation request.", order_id=TEXT),
    _tool("search_policy", "Search the shop's policies. Use this before stating any rule.", query=TEXT),
    _tool("request_refund", "Ask staff to refund one item. This does not refund it. Get the item_id from get_order.",
          item_id={"type": "integer"}, reason={"type": "string", "enum": REASONS}),
    _tool("request_cancellation", "Ask staff to cancel an order. This does not cancel it.", order_id=TEXT),
    _tool("hand_to_person", "Pass the chat to a staff member. Use when the customer asks for a person, "
          "or when the tools and policies can't settle the problem.", summary=TEXT),
]


class Refused(Exception):
    """The tool can't do this. The message goes back to the agent."""


def _order(db: sqlite3.Connection, chat: sqlite3.Row, order_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM orders WHERE shop = ? AND id = ? AND customer_id = ?",
                     (chat["shop"], order_id.strip().lstrip("#"), chat["customer_id"])).fetchone()
    if not row:
        raise Refused("This customer has no order with that number.")
    return row


def list_orders(db, chat) -> dict:
    rows = db.execute("""SELECT o.id AS order_id, o.status, o.ordered_on, group_concat(i.name, ', ') AS items
        FROM orders o JOIN items i ON i.shop = o.shop AND i.order_id = o.id WHERE o.shop = ? AND o.customer_id = ? GROUP BY o.id ORDER BY o.ordered_on DESC""",
                      (chat["shop"], chat["customer_id"]))
    return {"orders": [dict(r) for r in rows]}


def get_order(db, chat, order_id: str) -> dict:
    order = _order(db, chat, order_id)
    items = db.execute("SELECT id AS item_id, name, price, quantity, final_sale, refunded FROM items WHERE shop = ? AND order_id = ?",
                       (chat["shop"], order["id"])).fetchall()
    asked = db.execute("SELECT kind, item_id, amount, status FROM requests WHERE shop = ? AND order_id = ?", (chat["shop"], order["id"]))
    return {"order_id": order["id"], "status": order["status"], "ordered_on": order["ordered_on"], "delivered_on": order["delivered_on"],
            "total": sum(i["price"] * i["quantity"] for i in items),
            "items": [{**dict(i), "total": i["price"] * i["quantity"], "final_sale": bool(i["final_sale"]), "refunded": bool(i["refunded"])} for i in items],
            "requests": [dict(r) for r in asked]}


def search_policy(db, chat, query: str) -> dict:
    return {"sections": policies.search(query)}


def _save_request(db, chat, kind: str, order_id: str, item_id: int | None, amount: int, reason: str) -> dict:
    earlier = db.execute("SELECT status FROM requests WHERE shop = ? AND kind = ? AND order_id = ? AND item_id IS ?",
                         (chat["shop"], kind, order_id, item_id)).fetchone()
    if earlier:
        raise Refused({"pending": "Staff are already looking at this request.",
                       "approved": "Staff have already approved this.",
                       "declined": "Staff declined this request. Offer to pass the chat to a person."}[earlier["status"]])
    # Staff see the customer's own words, not the AI's version, so the AI can't be used to mislead them.
    said = db.execute("SELECT json_extract(body, '$.text') FROM events WHERE chat_id = ? AND kind = 'customer' ORDER BY id DESC LIMIT 3", (chat["id"],))
    details = "\n".join(text[:300] for (text,) in reversed(said.fetchall()))
    db.execute("INSERT INTO requests (chat_id, shop, kind, order_id, item_id, amount, reason, details, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (chat["id"], chat["shop"], kind, order_id, item_id, amount, reason, details, now()))
    return {"status": "waiting_for_staff", "amount": amount,
            "note": "Not approved yet. Say you have asked staff to review it and that they will reply in this chat. Don't say when, or that they will approve it."}


def request_refund(db, chat, item_id: int, reason: str) -> dict:
    row = db.execute("""SELECT i.*, o.status, o.delivered_on FROM items i JOIN orders o ON o.shop = i.shop AND o.id = i.order_id
        WHERE i.shop = ? AND i.id = ? AND o.customer_id = ?""", (chat["shop"], item_id, chat["customer_id"])).fetchone()
    if not row:
        raise Refused("This customer has no item with that ID. Use get_order first.")
    if reason not in REASONS:
        raise Refused("The reason must be one of: " + ", ".join(REASONS) + ".")
    if row["refunded"]:
        raise Refused("This item has already been refunded.")
    if row["status"] != "delivered":
        raise Refused(f"The order is {row['status']}. Only delivered items can be refunded.")
    if (date.today() - date.fromisoformat(row["delivered_on"])).days > settings.refund_days:
        raise Refused(f"The {settings.refund_days}-day refund window has ended.")
    if row["final_sale"] and reason == "changed_mind":
        raise Refused("This is a final sale item. It can only be refunded if it arrived damaged or wrong.")
    return _save_request(db, chat, "refund", row["order_id"], item_id, row["price"] * row["quantity"], reason)


def request_cancellation(db, chat, order_id: str) -> dict:
    order = _order(db, chat, order_id)
    if order["status"] != "processing":
        raise Refused(f"The order is {order['status']}. Only orders that are still processing can be cancelled.")
    total = db.execute("SELECT SUM(price * quantity) FROM items WHERE shop = ? AND order_id = ?", (chat["shop"], order["id"])).fetchone()[0]
    return _save_request(db, chat, "cancel", order["id"], None, total, "cancel")


def hand_to_person(db, chat, summary: str) -> dict:
    db.execute("UPDATE chats SET status = 'with_staff' WHERE id = ?", (chat["id"],))
    return {"status": "passed_to_staff"}


RUN = {f.__name__: f for f in (list_orders, get_order, search_policy, request_refund, request_cancellation, hand_to_person)}
TYPES = {"string": str, "integer": int}


def run(db: sqlite3.Connection, chat: sqlite3.Row, name: str, args) -> dict:
    """Check the AI's arguments, then run the tool. Problems are returned as data so the agent can react."""
    spec = next((t for t in TOOLS if t["name"] == name), None)
    if not spec:
        return {"error": "There is no such tool."}
    fields = spec["parameters"]["properties"]
    if not isinstance(args, dict) or set(args) != set(fields):
        return {"error": "Give exactly these arguments: " + (", ".join(fields) or "none") + "."}
    for key, field in fields.items():
        if type(args[key]) is not TYPES[field["type"]]:
            return {"error": f"{key} must be a {field['type']}."}
        if len(str(args[key])) > (15 if field["type"] == "integer" else 500):
            return {"error": f"{key} is too long."}
    try:
        return RUN[name](db, chat, **args)
    except Refused as e:
        return {"error": str(e)}
