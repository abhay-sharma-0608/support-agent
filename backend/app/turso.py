"""The online database, used when TURSO_DATABASE_URL is set. It runs SQLite, so the app's SQL stays the same.

This small class offers the few parts of Python's sqlite3 connection that the app uses, over Turso's HTTP API.
"""
import time

import httpx

from .config import settings

http = httpx.Client(timeout=15)  # kept open, so each query doesn't need a new connection


class DatabaseError(RuntimeError):
    pass


class Row(tuple):
    """Like sqlite3.Row: read a value by position or by column name."""

    def __new__(cls, names, values):
        row = super().__new__(cls, values)
        row.names = names
        return row

    def __getitem__(self, key):
        return super().__getitem__(self.names.index(key) if isinstance(key, str) else key)

    def keys(self):
        return self.names


class Result:
    def __init__(self, result: dict):
        names = [c["name"] for c in result["cols"]]
        self.rows = [Row(names, [_from(v) for v in row]) for row in result["rows"]]
        self.rowcount = result["affected_row_count"]
        self.lastrowid = int(result["last_insert_rowid"]) if result.get("last_insert_rowid") is not None else None
        self._next = iter(self.rows)

    def __iter__(self):
        return self._next

    def fetchone(self):
        return next(self._next, None)

    def fetchall(self):
        return list(self._next)


def _from(value: dict):
    kind = value["type"]
    return None if kind == "null" else int(value["value"]) if kind == "integer" else value["value"]


def _to(value) -> dict:
    if value is None:
        return {"type": "null"}
    if isinstance(value, int):  # also True and False
        return {"type": "integer", "value": str(int(value))}
    return {"type": "float" if isinstance(value, float) else "text", "value": value}


def _statement(sql: str, args=()) -> dict:
    if isinstance(args, dict):
        return {"sql": sql, "named_args": [{"name": k, "value": _to(v)} for k, v in args.items()]}
    return {"sql": sql, "args": [_to(v) for v in args]}


class Connection:
    def __init__(self):
        self.url, self.baton = settings.turso_database_url.replace("libsql://", "https://").rstrip("/"), None

    def _send(self, *requests: dict) -> list[dict]:
        try:
            r = http.post(f"{self.url}/v2/pipeline", headers={"Authorization": f"Bearer {settings.turso_auth_token}"},
                          json={"baton": self.baton, "requests": list(requests)})
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise DatabaseError(f"The online database didn't answer ({type(e).__name__}).") from e
        self.baton, self.url = body.get("baton"), (body.get("base_url") or self.url).rstrip("/")
        for result in body["results"]:
            if result["type"] == "error":
                raise DatabaseError(result["error"].get("message", "Unknown database error"))
        return [result["response"].get("result") for result in body["results"]]

    def _run(self, *statements: dict) -> list[dict]:
        return self._send(*({"type": "execute", "stmt": s} for s in statements))

    def execute(self, sql: str, args=()) -> Result:
        return Result(self._run(_statement(sql, args))[0])

    def executemany(self, sql: str, rows) -> None:
        self._run(*(_statement(sql, row) for row in rows))

    def begin(self, sql: str) -> None:
        for attempt in range(5):
            try:
                self._run(_statement(sql))
                return
            except DatabaseError as e:
                if attempt == 4 or not any(w in str(e).lower() for w in ("busy", "locked")):
                    raise
                time.sleep(0.2 * (attempt + 1))

    def close(self) -> None:
        if self.baton:
            try:
                self._send({"type": "close"})
            except DatabaseError:
                pass  # Turso closes idle connections by itself
