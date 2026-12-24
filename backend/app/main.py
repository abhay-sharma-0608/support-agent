import json
import threading
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import agent, auth, limits, models, turso
from .config import settings
from .db import add_event, connect, fresh_orders, hour_ago, now, open_shop

app = FastAPI(title="Support Agent", docs_url=None, redoc_url=None, openapi_url=None)
# Refuse other web addresses, so a website can't point its own name at this computer and read the staff data.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",") if h.strip()])
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.allowed_origins.split(",") if o.strip()],
                   allow_methods=["GET", "POST"], allow_headers=["content-type"], allow_credentials=True)
staff = APIRouter(prefix="/api/staff", dependencies=[Depends(auth.staff_only)])  # every route added here needs sign-in

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Id = Annotated[int, Field(ge=1, le=2**31)]
busy: set[str] = set()
busy_lock = threading.Lock()


@app.exception_handler(turso.DatabaseError)
def database_down(request, error) -> JSONResponse:
    print("Database problem:", error)  # for the server's log
    return JSONResponse({"detail": "The shop's database isn't answering. Please try again in a minute."}, 503)


@app.exception_handler(RequestValidationError)
def invalid(request, error) -> JSONResponse:
    return JSONResponse({"detail": "Please check what you entered. Messages can have up to 1,000 letters."}, 422)


class NewChat(BaseModel):
    customer_id: Id


class Message(BaseModel):
    text: Text


class Password(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class Decision(BaseModel):
    decision: Literal["approved", "declined"]


REQUESTS = """SELECT r.id, r.chat_id, r.kind, r.order_id, r.amount, r.reason, r.details, r.status, r.created_at, i.name AS item, c.name AS customer
    FROM requests r JOIN chats h ON h.id = r.chat_id JOIN customers c ON c.id = h.customer_id
    LEFT JOIN items i ON i.shop = r.shop AND i.id = r.item_id"""


def _chat(chat_id: str, staff: bool) -> dict:
    with connect(write=False) as db:
        chat = db.execute("SELECT h.id, h.status, c.name AS customer FROM chats h JOIN customers c ON c.id = h.customer_id WHERE h.id = ?", (chat_id,)).fetchone()
        if not chat:
            raise HTTPException(404, "This chat doesn't exist.")
        events = [{"id": e["id"], "kind": e["kind"], "at": e["created_at"], **json.loads(e["body"])}
                  for e in db.execute("SELECT * FROM events WHERE chat_id = ? ORDER BY id", (chat_id,))]
        requests = [dict(r) for r in db.execute(REQUESTS + " WHERE r.chat_id = ? ORDER BY r.id", (chat_id,))]
    if not staff:  # customers see the conversation, not the agent's working or staff notes
        events = [{k: v for k, v in e.items() if k != "problem"} for e in events if e["kind"] != "tool"]
        requests = [{k: r[k] for k in ("id", "kind", "order_id", "item", "amount", "status")} for r in requests]
    return {**dict(chat), "events": events, "requests": requests}


@app.get("/api/config")
def config() -> dict:
    with connect(write=False) as db:
        customers = [dict(r) for r in db.execute("SELECT id, name FROM customers ORDER BY id")]
    return {"customers": customers, "ai": models.current().label, "demo_login": settings.demo_login}  # ai is None in practice mode


@app.get("/api/customers/{customer_id}/orders")
def customer_orders(customer_id: Id, request: Request) -> list[dict]:
    """Fills the "Your orders" strip from this browser's shop. Anyone can pick a made-up customer."""
    shop = auth.known_visitor(request)
    with connect(write=False) as db:
        orders = [{**dict(o), "items": [dict(i) for i in db.execute("SELECT * FROM items WHERE shop = ? AND order_id = ? ORDER BY id", (shop, o["id"]))]}
                  for o in db.execute("SELECT * FROM orders WHERE shop = ?", (shop,)).fetchall()]
    mine = [o for o in orders or fresh_orders() if o["customer_id"] == customer_id]  # a new visitor's shop is made with their first chat
    return [{**{k: o[k] for k in ("id", "status", "ordered_on", "delivered_on")},
             "items": [{k: i[k] for k in ("name", "price", "quantity", "refunded")} for i in o["items"]]}
            for o in sorted(mine, key=lambda o: o["ordered_on"], reverse=True)]


@app.get("/api/usage")
def usage(request: Request) -> dict:
    staff_member = auth.is_staff(request)
    with connect(write=False) as db:
        left, why = limits.messages_left(db, auth.known_visitor(request) or "", limits.network(request), staff_member)
    return {"left": left, "why": why}  # left is None for staff, who have no personal cap


@app.post("/api/chats", status_code=201)
def new_chat(body: NewChat, request: Request, response: Response) -> dict:
    chat_id, shop = str(uuid.uuid4()), auth.visitor(request, response)
    net, staff_member = limits.network(request), auth.is_staff(request)
    with connect() as db:
        if not db.execute("SELECT 1 FROM customers WHERE id = ?", (body.customer_id,)).fetchone():
            raise HTTPException(404, "This customer doesn't exist.")
        if db.execute("SELECT COUNT(*) FROM chats WHERE created_at > ?", (hour_ago(),)).fetchone()[0] >= settings.hourly_chats:
            raise HTTPException(429, "Too many new chats right now. Please try again later.")
        if not staff_member:
            if not limits.can_open_chat(db, shop, net):
                raise HTTPException(429, "You've started as many chats as you can today. Please come back tomorrow.")
            limits.add(db, "chat", shop, net)
        open_shop(db, shop)
        db.execute("INSERT INTO chats (id, shop, customer_id, created_at) VALUES (?, ?, ?, ?)", (chat_id, shop, body.customer_id, now()))
    return _chat(chat_id, staff=False)


@app.get("/api/chats/{chat_id}")
def get_chat(chat_id: str) -> dict:
    return _chat(chat_id, staff=False)


@app.post("/api/chats/{chat_id}/messages")
def send_message(chat_id: str, body: Message, request: Request) -> dict:
    with busy_lock:
        if chat_id in busy:
            raise HTTPException(409, "The agent is still answering your last message.")
        busy.add(chat_id)
    try:
        agent.handle(chat_id, body.text, limits.network(request), auth.is_staff(request))
    except agent.ChatError as e:
        raise HTTPException(422, str(e)) from e
    finally:
        busy.discard(chat_id)
    return _chat(chat_id, staff=False)


@app.post("/api/sign-in")
def sign_in(body: Password, request: Request, response: Response) -> dict:
    auth.sign_in(body.password, request, response)
    return {"signed_in": True}


@app.post("/api/demo-sign-in")
def demo_sign_in(request: Request, response: Response) -> dict:
    auth.demo_sign_in(request, response)
    return {"signed_in": True}


@app.post("/api/sign-out")
def sign_out(request: Request, response: Response) -> dict:
    auth.sign_out(request, response)
    return {"signed_in": False}


@staff.get("")
def staff_home(request: Request) -> dict:
    owner = {"visitor": request.state.visitor}
    with connect(write=False) as db:
        requests = [dict(r) for r in db.execute(REQUESTS + """
            WHERE (:visitor IS NULL OR h.shop = :visitor) ORDER BY r.status != 'pending', r.id DESC LIMIT 50""", owner)]
        chats = [dict(r) for r in db.execute("""SELECT h.id, h.status, h.created_at, c.name AS customer,
            (SELECT json_extract(body, '$.text') FROM events e WHERE e.chat_id = h.id AND e.kind = 'customer' ORDER BY e.id LIMIT 1) AS first
            FROM chats h JOIN customers c ON c.id = h.customer_id WHERE first IS NOT NULL
            AND (:visitor IS NULL OR h.shop = :visitor) ORDER BY h.status != 'with_staff', h.created_at DESC LIMIT 50""", owner)]
    return {"requests": requests, "chats": chats, "demo": owner["visitor"] is not None}


@staff.get("/chats/{chat_id}")
def staff_chat(chat_id: str) -> dict:
    return _chat(chat_id, staff=True)


@staff.post("/chats/{chat_id}/reply")
def staff_reply(chat_id: str, body: Message) -> dict:
    with connect() as db:
        if not db.execute("UPDATE chats SET status = 'with_staff' WHERE id = ?", (chat_id,)).rowcount:
            raise HTTPException(404, "This chat doesn't exist.")
        add_event(db, chat_id, "staff", {"text": body.text})
    return _chat(chat_id, staff=True)


@staff.post("/requests/{request_id}")
def decide(request_id: Id, body: Decision) -> dict:
    """The only place where a refund or cancellation actually happens."""
    with connect() as db:
        r = db.execute(REQUESTS + " WHERE r.id = ?", (request_id,)).fetchone()
        if not db.execute("UPDATE requests SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
                          (body.decision, now(), request_id)).rowcount:
            raise HTTPException(409, "This request doesn't exist or was already decided.")
        what = f"refund of ₹{r['amount']:,} for the {r['item']}" if r["kind"] == "refund" else f"cancellation of order {r['order_id']}"
        if body.decision == "approved":
            if r["kind"] == "refund":
                changed = db.execute("""UPDATE items SET refunded = 1 WHERE refunded = 0 AND (shop, id) =
                    (SELECT shop, item_id FROM requests WHERE id = ?)""", (request_id,)).rowcount
            else:
                changed = db.execute("UPDATE orders SET status = 'cancelled' WHERE status = 'processing' AND (shop, id) = (SELECT shop, order_id FROM requests WHERE id = ?)", (request_id,)).rowcount
            if not changed:  # raising undoes the decision too
                raise HTTPException(409, "The order has changed since this was requested, so it can't be approved.")
        add_event(db, r["chat_id"], "staff", {"text": f"Your {what} was {body.decision}."})
    return {"id": request_id, "status": body.decision}


app.include_router(staff)
