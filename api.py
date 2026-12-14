"""Read-only HTTP demo for the local PSEO release."""

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl

from earnings import KEY_FIELDS, build_index, lookup, payload, read_sources, valid_key, verified_json


class LoopbackServer(HTTPServer):
    def __init__(self, port, index):
        self.index = index
        super().__init__(("127.0.0.1", port), Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        return connection, address


class Handler(BaseHTTPRequestHandler):
    server_version = "PSEO-Lab"
    sys_version = ""

    def log_message(self, format, *args):
        pass

    def respond(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        error = {"error": HTTPStatus(code).phrase}
        self.respond(code, json.dumps(error).encode("utf-8"))

    def do_GET(self):
        port = self.server.server_port
        if self.headers.get_all("Host") not in ([f"127.0.0.1:{port}"], [f"localhost:{port}"]):
            self.send_error(400)
            return
        if self.headers.get("Transfer-Encoding") is not None or self.headers.get_all("Content-Length") not in (None, ["0"]):
            self.send_error(400)
            return
        if len(self.path) > 256 or not self.path.startswith("/") or "#" in self.path:
            self.send_error(400)
            return
        path, _, query_string = self.path.partition("?")
        if path != "/v1/earnings":
            self.send_error(404)
            return
        try:
            pairs = parse_qsl(query_string, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
            query = dict(pairs)
            if len(pairs) != 3 or query.keys() != set(KEY_FIELDS):
                raise ValueError("Expected three unique cohort keys")
            key = tuple(query[name] for name in KEY_FIELDS)
            if not valid_key(*key):
                raise ValueError("Invalid cohort keys")
        except ValueError:
            self.send_error(400)
            return
        index = self.server.index
        record = lookup(index, key)
        try:
            body = verified_json(payload(record), index, key)
        except (TypeError, ValueError):
            self.send_error(500)
            return
        self.respond(404 if record.status == "not_found" else 200, body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    index = build_index(read_sources())
    with LoopbackServer(args.port, index) as server:
        print(f"Serving {len(index)} cohorts at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
