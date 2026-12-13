"""Vercel Python serverless endpoint for cached and live scraping."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import sys
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import scraper  # noqa: E402


def _load_cached_quotes() -> dict[str, Any]:
    """Load pre-scraped quotes.json and compute summary analytics."""
    path = ROOT_DIR / "quotes.json"
    if not path.exists():
        raise FileNotFoundError("quotes.json not found in bundle")

    raw_items = json.loads(path.read_text(encoding="utf-8"))
    records = [
        scraper.QuoteRecord(
            text=item.get("text", ""),
            author=item.get("author", "Unknown"),
            tags=list(item.get("tags", [])),
            author_url=item.get("author_url"),
            page=int(item.get("page", 1)),
        )
        for item in raw_items
    ]
    pages_fetched = max((r.page for r in records), default=0)
    return {
        "source": scraper.SELECTORS["quotes"]["base_url"],
        "mode": "cached",
        "robots_note": "Pre-scraped snapshot respecting robots.txt and 1.0s polite delay.",
        "summary": scraper.summarize_quotes(records, pages_fetched=pages_fetched),
        "items": raw_items,
    }


def _load_cached_headlines() -> dict[str, Any]:
    """Load pre-scraped headlines.json and compute summary analytics."""
    path = ROOT_DIR / "headlines.json"
    if not path.exists():
        raise FileNotFoundError("headlines.json not found in bundle")

    raw_items = json.loads(path.read_text(encoding="utf-8"))
    records = [
        scraper.HeadlineRecord(
            rank=item.get("rank"),
            title=item.get("title", ""),
            url=item.get("url", ""),
            domain=item.get("domain", ""),
            points=item.get("points"),
            author=item.get("author", "unknown"),
            age=item.get("age", ""),
            comments_count=item.get("comments_count"),
            comments_url=item.get("comments_url"),
            story_id=item.get("story_id"),
        )
        for item in raw_items
    ]
    return {
        "source": scraper.SELECTORS["headlines"]["base_url"],
        "mode": "cached",
        "robots_note": "Pre-scraped snapshot respecting Hacker News robots.txt (1 page).",
        "summary": scraper.summarize_headlines(records, pages_fetched=1 if records else 0),
        "items": raw_items,
    }


def build_response_payload(query_string: str) -> tuple[int, dict[str, Any]]:
    """Resolve query parameters into an HTTP status code and JSON-serializable payload."""
    params = parse_qs(query_string)
    source = params.get("source", ["quotes"])[0].lower()
    mode = params.get("mode", ["cached"])[0].lower()

    raw_pages = params.get("pages", ["2"])[0]
    try:
        pages = max(1, min(int(raw_pages), 3))
    except ValueError:
        return 400, {"error": "Invalid 'pages' parameter; expected an integer between 1 and 3."}

    if source not in ("quotes", "headlines"):
        return 400, {"error": "Invalid 'source' parameter; use 'quotes' or 'headlines'."}
    if mode not in ("cached", "live"):
        return 400, {"error": "Invalid 'mode' parameter; use 'cached' or 'live'."}

    try:
        if mode == "cached":
            payload = _load_cached_quotes() if source == "quotes" else _load_cached_headlines()
            return 200, payload

        if source == "quotes":
            payload = scraper.scrape_quotes(max_pages=pages, delay=1.0, timeout=6)
            payload["mode"] = "live"
            return 200, payload

        payload = scraper.scrape_headlines(max_pages=1, delay=1.0, timeout=6)
        payload["mode"] = "live"
        return 200, payload
    except FileNotFoundError as exc:
        return 404, {"error": str(exc)}
    except scraper.ScraperError as exc:
        return 502, {"error": str(exc)}
    except Exception as exc:  # pragma: no cover - defensive serverless boundary
        return 500, {"error": f"Unexpected server error: {exc}"}


class handler(BaseHTTPRequestHandler):
    """Vercel Python Serverless Function entrypoint."""

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        status, payload = build_response_payload(parsed.query)
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress default stderr HTTP logging in serverless / test output.
        return
