"""Local development server mirroring Vercel static (public/) + /api/scrape routes."""

from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from api.scrape import build_response_payload
import json

PUBLIC_DIR = Path(__file__).resolve().parent / "public"


class LocalVercelHandler(SimpleHTTPRequestHandler):
    """Serve static assets from public/ and route /api/scrape to Python handler logic."""

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/scrape":
            status, payload = build_response_payload(parsed.query)
            body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> None:
    port = 8000
    handler_cls = partial(LocalVercelHandler, directory=str(PUBLIC_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    print(f"Local preview running at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down local server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
