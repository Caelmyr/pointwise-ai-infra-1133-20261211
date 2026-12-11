import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from codesettle.contracts import Fault, encode, require
from codesettle.station import ACTIONS


class CounterHTTP(ThreadingHTTPServer):
    def __init__(self, host, port, station):
        self.station = station
        super().__init__((host, port), Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def answer(self, status, payload):
        data = encode(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            self.answer(200, {"ready": True})
        elif self.path == "/routes":
            self.answer(200, {"GET": ["/healthz", "/routes"],
                              "POST": [f"/actions/{name}" for name in sorted(ACTIONS)]})
        else:
            self.answer(404, {"error": "no-route"})

    def do_POST(self):
        try:
            route = urlsplit(self.path)
            require(
                route.path.startswith("/actions/") and not route.query,
                "no-route",
                "Use /actions/<action>",
                404,
            )
            length = self.headers.get("Content-Length", "")
            require(
                length.isdecimal() and len(length) <= 8,
                "length",
                "Content-Length is required",
                411,
            )
            length = int(length)
            require(length <= 2**20, "request-size", "Request exceeds 1 MiB", 413)
            self.connection.settimeout(5)
            body = json.loads(self.rfile.read(length))
            result = self.server.station.dispatch(
                route.path.removeprefix("/actions/"), body
            )
        except Fault as exc:
            self.answer(exc.status, exc.payload())
        except (ValueError, TimeoutError):
            self.answer(400, {"error": "json", "detail": "Expected a complete JSON body"})
        else:
            self.answer(200, result)
