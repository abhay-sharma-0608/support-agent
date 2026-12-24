"""Staff sign-in. The password from .env opens the whole desk. The demo login needs no password, but only reaches chats
started in the same browser. Both use random cookies that the page's code can't read."""
import hashlib
import hmac
import secrets
import time

from fastapi import HTTPException, Request, Response

from .config import settings
from .db import connect

COOKIE, VISITOR = "staff", "visitor"
HOURS = 8
MIN_LENGTH = 10
MAX_FAILURES, WINDOW = 10, 15 * 60  # wrong passwords allowed per 15 minutes, across everyone


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()  # a leaked database can't be used to sign in


def _set_cookie(name: str, value: str, request: Request, response: Response) -> None:
    response.set_cookie(name, value, max_age=HOURS * 3600, httponly=True, samesite="strict", path="/api",
                        secure=bool(settings.vercel) or request.url.hostname not in ("localhost", "127.0.0.1"))


def known_visitor(request: Request) -> str | None:
    mark = request.cookies.get(VISITOR) or ""
    return _hash(mark) if len(mark) >= 32 else None


def visitor(request: Request, response: Response) -> str:
    """A private mark for this browser, made on first use. Only its hash is stored."""
    mark = request.cookies.get(VISITOR) or ""
    if len(mark) < 32:
        mark = secrets.token_urlsafe(32)
    _set_cookie(VISITOR, mark, request, response)
    return _hash(mark)


def _start_session(db, owner: str | None) -> str:
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    db.execute("INSERT INTO sessions (token, expires, visitor) VALUES (?, ?, ?)", (_hash(token), time.time() + HOURS * 3600, owner))
    return token


def demo_sign_in(request: Request, response: Response) -> None:
    if not settings.demo_login:
        raise HTTPException(403, "The demo login is turned off.")
    owner = visitor(request, response)
    with connect() as db:
        token = _start_session(db, owner)
    _set_cookie(COOKIE, token, request, response)


def sign_in(password: str, request: Request, response: Response) -> None:
    if len(settings.staff_password) < MIN_LENGTH:
        raise HTTPException(503, f"The staff desk is locked. Set STAFF_PASSWORD in backend/.env ({MIN_LENGTH} or more characters) and restart the backend.")
    now, right = time.time(), False
    with connect() as db:
        db.execute("DELETE FROM failed_sign_ins WHERE at < ?", (now - WINDOW,))
        blocked = db.execute("SELECT COUNT(*) FROM failed_sign_ins").fetchone()[0] >= MAX_FAILURES
        if not blocked:
            right = hmac.compare_digest(password.encode(), settings.staff_password.encode())
            if right:
                token = _start_session(db, None)
            else:
                db.execute("INSERT INTO failed_sign_ins VALUES (?)", (now,))
    if blocked:
        raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.")
    if not right:
        raise HTTPException(403, "That password isn't right.")
    _set_cookie(COOKIE, token, request, response)


def sign_out(request: Request, response: Response) -> None:
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token = ?", (_hash(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE, path="/api")


def is_staff(request: Request) -> bool:
    """Signed in with the password. A demo login doesn't count."""
    with connect(write=False) as db:
        return len(settings.staff_password) >= MIN_LENGTH and bool(db.execute(
            "SELECT 1 FROM sessions WHERE token = ? AND expires > ? AND visitor IS NULL",
            (_hash(request.cookies.get(COOKIE, "")), time.time())).fetchone())


def staff_only(request: Request) -> None:
    """Runs before every staff route. request.state.visitor is None for real staff, or the browser a demo login belongs to."""
    with connect(write=False) as db:
        session = db.execute("SELECT visitor FROM sessions WHERE token = ? AND expires > ?",
                             (_hash(request.cookies.get(COOKIE, "")), time.time())).fetchone()
        owner = session["visitor"] if session else None
        if not session or not (settings.demo_login if owner else len(settings.staff_password) >= MIN_LENGTH):
            raise HTTPException(401, "Please sign in as staff.")
        request.state.visitor = owner
        if owner and request.path_params:  # a demo login can only touch its own chats and their requests
            chat_id, request_id = request.path_params.get("chat_id"), request.path_params.get("request_id")
            if request_id is not None:
                found = db.execute("SELECT chat_id FROM requests WHERE CAST(id AS TEXT) = ?", (str(request_id),)).fetchone()
                chat_id = found["chat_id"] if found else None
            if not db.execute("SELECT 1 FROM chats WHERE id = ? AND shop = ?", (chat_id, owner)).fetchone():
                raise HTTPException(404, "This isn't one of your demo chats.")
