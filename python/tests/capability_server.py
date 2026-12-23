"""A local HTTP server that serves the capability-data fixtures, for tests.

It answers GET with the fixture bytes and an ETag (the SHA-256 of the body),
honours If-None-Match with 304, records every request, and lets a test
replace or remove any file to build negative controls.
"""

from __future__ import annotations

import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "capability-data"


class CapabilityTestServer:
    def __init__(self) -> None:
        self.overrides: Dict[str, Optional[bytes]] = {}
        self.requests: List[dict] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output quiet
                pass

            def do_GET(self):
                path = self.path.split("?", 1)[0].lstrip("/")
                server.requests.append(
                    {
                        "path": path,
                        "if_none_match": self.headers.get("If-None-Match"),
                        "user_agent": self.headers.get("User-Agent"),
                    }
                )
                body = server.body(path)
                if body is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                etag = '"' + hashlib.sha256(body).hexdigest() + '"'
                if self.headers.get("If-None-Match") == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("ETag", etag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def body(self, path: str) -> Optional[bytes]:
        if path in self.overrides:
            return self.overrides[path]
        target = (FIXTURES / path).resolve()
        if FIXTURES not in target.parents or not target.is_file():
            return None
        return target.read_bytes()

    @property
    def base_url(self) -> str:
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}/"

    def start(self) -> "CapabilityTestServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
