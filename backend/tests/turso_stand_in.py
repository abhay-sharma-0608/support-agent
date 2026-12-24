"""Answers Turso's HTTP requests from a local SQLite file, so the online path can be tested without an account."""
import json
import sqlite3
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def start(path: str) -> ThreadingHTTPServer:
    streams: dict[str, sqlite3.Connection] = {}

    def value(v):
        return ({"type": "null"} if v is None else {"type": "integer", "value": str(v)} if isinstance(v, int)
                else {"type": "float" if isinstance(v, float) else "text", "value": v})

    def plain(v):
        return None if v["type"] == "null" else int(v["value"]) if v["type"] == "integer" else v["value"]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            assert self.path == "/v2/pipeline" and self.headers["authorization"] == "Bearer test-token"
            db = streams.pop(body["baton"]) if body.get("baton") else sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
            results, open_ = [], True
            for r in body["requests"]:
                if r["type"] == "close":
                    db.close()
                    open_ = False
                    results.append({"type": "ok", "response": {"type": "close"}})
                    continue
                s = r["stmt"]
                args = {a["name"]: plain(a["value"]) for a in s["named_args"]} if "named_args" in s else [plain(a) for a in s.get("args", [])]
                try:
                    if not s["sql"].strip():  # as the real Turso does
                        raise sqlite3.Error("SQL string does not contain any statement")
                    c = db.execute(s["sql"], args)
                    rows = [[value(v) for v in row] for row in c.fetchall()]
                    results.append({"type": "ok", "response": {"type": "execute", "result": {
                        "cols": [{"name": d[0]} for d in c.description or []], "rows": rows,
                        "affected_row_count": max(c.rowcount, 0), "last_insert_rowid": str(c.lastrowid) if c.lastrowid else None}}})
                except sqlite3.Error as e:
                    results.append({"type": "error", "error": {"message": str(e)}})
            baton = uuid.uuid4().hex if open_ else None
            if baton:
                streams[baton] = db
            out = json.dumps({"baton": baton, "base_url": None, "results": results}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.streams = streams
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
