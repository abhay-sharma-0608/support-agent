"""Daily caps, so one visitor can't use up the AI for everyone. A day means the last 24 hours.

Visitors are counted by browser and by internet connection, because clearing cookies looks like a new browser.
"""
import hashlib
import ipaddress
import sqlite3
import time

from fastapi import Request

from .config import settings

DAY = 24 * 3600


def network(request: Request) -> str:
    """Stands for the visitor's internet connection. The address itself is never stored."""
    address = request.headers.get(settings.ip_header, "").split(",")[0].strip() if settings.ip_header else ""
    address = address or (request.client.host if request.client else "")
    try:
        ip = ipaddress.ip_address(address)
        if ip.version == 6:  # one home usually has a whole /64 block
            address = str(ipaddress.ip_network(f"{ip}/64", strict=False))
    except ValueError:
        pass
    return hashlib.sha256(f"{settings.groq_api_key}|{address}".encode("utf-8", "replace")).hexdigest()


def add(db: sqlite3.Connection, kind: str, shop: str, net: str) -> None:
    db.execute("DELETE FROM usage WHERE at < ?", (time.time() - DAY,))
    db.execute("INSERT INTO usage VALUES (?, ?, ?, ?)", (time.time(), kind, shop, net))


def _used(db: sqlite3.Connection, kind: str, column: str = "", value: str = "") -> int:
    where = {"": "", "shop": " AND shop = ?", "network": " AND network = ?"}[column]
    return db.execute("SELECT COUNT(*) FROM usage WHERE kind = ? AND at > ?" + where,
                      (kind, time.time() - DAY, *([value] if column else []))).fetchone()[0]


def messages_left(db: sqlite3.Connection, shop: str, net: str, staff: bool) -> tuple[int | None, str]:
    """Messages this visitor can still send today and, at 0, why. None means no personal cap."""
    if _used(db, "ai") >= settings.daily_ai_requests:
        return 0, "The demo has used up its AI for today. Please come back tomorrow."
    if staff:
        return None, ""
    left = min(settings.visitor_messages - _used(db, "message", "shop", shop),
               settings.network_messages - _used(db, "message", "network", net))
    if left <= 0 or _used(db, "ai", "shop", shop) >= settings.visitor_ai_requests:
        return 0, "You've used all your messages for today. Please come back tomorrow."
    return left, ""


def can_open_chat(db: sqlite3.Connection, shop: str, net: str) -> bool:
    return (_used(db, "chat", "shop", shop) < settings.visitor_chats
            and _used(db, "chat", "network", net) < settings.network_chats)
