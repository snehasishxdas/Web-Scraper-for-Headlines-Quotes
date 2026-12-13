"""Polite web scraper for quotes (quotes.toscrape.com) and tech headlines (news.ycombinator.com).

Follows ethical scraping practices:
- Checks robots.txt rules and Crawl-delay directives before fetching pages.
- Sends a descriptive User-Agent header and enforces request timeouts.
- Sleeps politely between paginated requests and handles missing HTML nodes safely.
- Exports structured JSON and human-readable text files with summary analytics.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup, Tag


DEFAULT_TIMEOUT = 10
MIN_POLITE_DELAY = 1.0
USER_AGENT = "HeadlinesQuotesScraper/1.0 (+educational-project; polite-bot)"

# Centralized CSS selectors so HTML structure updates only require editing one place.
SELECTORS: dict[str, dict[str, str]] = {
    "quotes": {
        "base_url": "https://quotes.toscrape.com",
        "start_path": "/",
        "card": "div.quote",
        "text": "span.text",
        "author": "small.author",
        "author_link": "a[href*='/author/']",
        "tags": "div.tags a.tag",
        "next_link": "li.next a",
    },
    "headlines": {
        "base_url": "https://news.ycombinator.com",
        "start_path": "/",
        "row": "tr.athing",
        "rank": "span.rank",
        "title_link": "span.titleline > a",
        "domain": "span.sitebit span.sitestr",
        "score": "span.score",
        "submitter": "a.hnuser, a[href^='user?id=']",
        "age": "span.age",
        "next_link": "a.morelink",
    },
}


@dataclass
class QuoteRecord:
    """Structured representation of a single scraped quote."""

    text: str
    author: str
    tags: list[str]
    author_url: str | None = None
    page: int = 1


@dataclass
class HeadlineRecord:
    """Structured representation of a single tech headline."""

    rank: int | None
    title: str
    url: str
    domain: str
    points: int | None
    author: str
    age: str
    comments_count: int | None
    comments_url: str | None
    story_id: str | None


class ScraperError(RuntimeError):
    """Raised when a scraping target fails validation or network retrieval."""


def build_session(user_agent: str = USER_AGENT) -> requests.Session:
    """Create a configured requests.Session with a descriptive User-Agent."""
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    return session


def check_robots_policy(
    session: requests.Session,
    base_url: str,
    target_url: str,
    user_agent: str = USER_AGENT,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[bool, float | None, str]:
    """Fetch and evaluate /robots.txt for a target URL.

    Returns (allowed, crawl_delay_seconds, note).
    If /robots.txt returns 404, crawling public pages is treated as permitted.
    """
    robots_url = urljoin(base_url, "/robots.txt")
    parser = RobotFileParser()
    parser.set_url(robots_url)

    try:
        resp = session.get(robots_url, timeout=timeout)
    except requests.RequestException as exc:
        return False, None, f"Could not verify robots.txt ({exc})"

    if resp.status_code == 404:
        return True, None, "No robots.txt found (HTTP 404); public sandbox allows polite scraping."

    if resp.status_code >= 400:
        return False, None, f"robots.txt returned HTTP {resp.status_code}; skipping to stay polite."

    lines = resp.text.splitlines()
    parser.parse(lines)
    allowed = parser.can_fetch(user_agent, target_url)
    crawl_delay = parser.crawl_delay(user_agent)
    delay_val = float(crawl_delay) if crawl_delay is not None else None
    note = f"robots.txt checked (allowed={allowed}, crawl_delay={delay_val})"
    return allowed, delay_val, note


def fetch_html(session: requests.Session, url: str, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Fetch a web page safely, verifying status code and raising ScraperError on failure."""
    try:
        response = session.get(url, timeout=timeout)
        if response.status_code >= 400:
            response.raise_for_status()
        response.encoding = response.apparent_encoding or response.encoding or "utf-8"
        return response.text
    except requests.Timeout as exc:
        raise ScraperError(f"Request timed out after {timeout}s for {url}") from exc
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "unknown"
        raise ScraperError(f"HTTP {status} error while fetching {url}") from exc
    except requests.RequestException as exc:
        raise ScraperError(f"Network error while fetching {url}: {exc}") from exc


def safe_text(parent: Tag | BeautifulSoup, selector: str, default: str = "") -> str:
    """Safely extract stripped text from the first matching selector, guarding against None."""
    node = parent.select_one(selector)
    if node is None:
        return default
    return node.get_text(strip=True)


def parse_quotes_page(html: str, base_url: str, page: int = 1) -> tuple[list[QuoteRecord], str | None]:
    """Parse one quotes.toscrape.com HTML page and return (records, next_page_url)."""
    cfg = SELECTORS["quotes"]
    soup = BeautifulSoup(html, "html.parser")
    records: list[QuoteRecord] = []

    for card in soup.select(cfg["card"]):
        text = safe_text(card, cfg["text"])
        author = safe_text(card, cfg["author"], default="Unknown")
        if not text:
            continue

        tags = [tag.get_text(strip=True) for tag in card.select(cfg["tags"]) if tag.get_text(strip=True)]
        author_node = card.select_one(cfg["author_link"])
        author_href = author_node.get("href") if author_node is not None else None
        author_url = urljoin(base_url, str(author_href)) if author_href else None

        records.append(
            QuoteRecord(
                text=text,
                author=author,
                tags=tags,
                author_url=author_url,
                page=page,
            )
        )

    next_node = soup.select_one(cfg["next_link"])
    next_href = next_node.get("href") if next_node is not None else None
    next_url = urljoin(base_url, str(next_href)) if next_href else None
    return records, next_url


def _parse_leading_int(raw: str) -> int | None:
    """Extract leading integer from strings like '1.', '384 points', or '174 comments'."""
    digits = []
    for ch in raw.strip():
        if ch.isdigit():
            digits.append(ch)
        elif digits:
            break
    return int("".join(digits)) if digits else None


def parse_headlines_page(html: str, base_url: str) -> tuple[list[HeadlineRecord], str | None]:
    """Parse one Hacker News front page and return (records, next_page_url)."""
    cfg = SELECTORS["headlines"]
    soup = BeautifulSoup(html, "html.parser")
    records: list[HeadlineRecord] = []

    for row in soup.select(cfg["row"]):
        title_node = row.select_one(cfg["title_link"])
        if title_node is None:
            continue

        title = title_node.get_text(strip=True)
        raw_href = str(title_node.get("href") or "")
        story_url = urljoin(base_url, raw_href) if raw_href else base_url
        domain = safe_text(row, cfg["domain"]) or urlparse(story_url).netloc or "news.ycombinator.com"
        rank = _parse_leading_int(safe_text(row, cfg["rank"]))
        story_id = str(row.get("id")) if row.get("id") else None

        subrow = row.find_next_sibling("tr")
        points: int | None = None
        author = "unknown"
        age = ""
        comments_count: int | None = None
        comments_url: str | None = urljoin(base_url, f"item?id={story_id}") if story_id else None

        if subrow is not None:
            points = _parse_leading_int(safe_text(subrow, cfg["score"]))
            author = safe_text(subrow, cfg["submitter"], default="unknown")
            age = safe_text(subrow, cfg["age"])

            for link in subrow.select("a"):
                link_text = link.get_text(" ", strip=True).lower()
                if "comment" in link_text or link_text == "discuss":
                    comments_count = 0 if link_text == "discuss" else _parse_leading_int(link_text)
                    href = link.get("href")
                    if href:
                        comments_url = urljoin(base_url, str(href))

        records.append(
            HeadlineRecord(
                rank=rank,
                title=title,
                url=story_url,
                domain=domain,
                points=points,
                author=author,
                age=age,
                comments_count=comments_count,
                comments_url=comments_url,
                story_id=story_id,
            )
        )

    next_node = soup.select_one(cfg["next_link"])
    next_href = next_node.get("href") if next_node is not None else None
    next_url = urljoin(base_url, str(next_href)) if next_href else None
    return records, next_url


def scrape_quotes(
    max_pages: int | None = None,
    delay: float = MIN_POLITE_DELAY,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Scrape quotes across paginated pages of quotes.toscrape.com."""
    cfg = SELECTORS["quotes"]
    base_url = cfg["base_url"]
    next_url: str | None = urljoin(base_url, cfg["start_path"])
    polite_delay = max(delay, MIN_POLITE_DELAY)

    active_session = session or build_session()
    allowed, crawl_delay, robots_note = check_robots_policy(
        active_session, base_url, next_url, timeout=timeout
    )
    if not allowed:
        raise ScraperError(f"Blocked by robots policy for {base_url}: {robots_note}")
    if crawl_delay is not None:
        polite_delay = max(polite_delay, crawl_delay)

    all_quotes: list[QuoteRecord] = []
    pages_fetched = 0

    while next_url:
        if max_pages is not None and pages_fetched >= max_pages:
            break

        html = fetch_html(active_session, next_url, timeout=timeout)
        pages_fetched += 1
        page_quotes, next_url = parse_quotes_page(html, base_url, page=pages_fetched)
        all_quotes.extend(page_quotes)

        if next_url and (max_pages is None or pages_fetched < max_pages):
            time.sleep(polite_delay)

    summary = summarize_quotes(all_quotes, pages_fetched=pages_fetched)
    return {
        "source": base_url,
        "robots_note": robots_note,
        "delay_seconds": polite_delay,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "items": [asdict(item) for item in all_quotes],
    }


def scrape_headlines(
    max_pages: int = 1,
    delay: float = MIN_POLITE_DELAY,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
    respect_crawl_delay: bool = True,
) -> dict[str, Any]:
    """Scrape latest tech headlines from Hacker News while respecting robots.txt."""
    cfg = SELECTORS["headlines"]
    base_url = cfg["base_url"]
    next_url: str | None = urljoin(base_url, cfg["start_path"])
    polite_delay = max(delay, MIN_POLITE_DELAY)

    active_session = session or build_session()
    allowed, crawl_delay, robots_note = check_robots_policy(
        active_session, base_url, next_url, timeout=timeout
    )
    if not allowed:
        raise ScraperError(f"Blocked by robots policy for {base_url}: {robots_note}")

    if crawl_delay is not None and respect_crawl_delay:
        polite_delay = max(polite_delay, crawl_delay)

    # Keep multi-page requests bounded when Crawl-delay is high (e.g., 30s on HN).
    effective_max_pages = 1 if (crawl_delay is not None and crawl_delay > 10 and max_pages > 1) else max_pages

    all_headlines: list[HeadlineRecord] = []
    pages_fetched = 0

    while next_url and pages_fetched < effective_max_pages:
        html = fetch_html(active_session, next_url, timeout=timeout)
        pages_fetched += 1
        page_items, next_url = parse_headlines_page(html, base_url)
        all_headlines.extend(page_items)

        if next_url and pages_fetched < effective_max_pages:
            time.sleep(polite_delay)

    summary = summarize_headlines(all_headlines, pages_fetched=pages_fetched)
    return {
        "source": base_url,
        "robots_note": robots_note,
        "delay_seconds": polite_delay,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "items": [asdict(item) for item in all_headlines],
    }


def summarize_quotes(quotes: list[QuoteRecord], pages_fetched: int = 0) -> dict[str, Any]:
    """Compute counts, top authors, and top tags from scraped quotes."""
    author_counts = Counter(q.author for q in quotes)
    tag_counts = Counter(tag for q in quotes for tag in q.tags)

    top_author, top_author_count = author_counts.most_common(1)[0] if author_counts else ("N/A", 0)
    top_tag, top_tag_count = tag_counts.most_common(1)[0] if tag_counts else ("N/A", 0)

    return {
        "total_quotes": len(quotes),
        "pages_fetched": pages_fetched,
        "unique_authors": len(author_counts),
        "unique_tags": len(tag_counts),
        "most_quoted_author": {"name": top_author, "count": top_author_count},
        "most_common_tag": {"name": top_tag, "count": top_tag_count},
        "top_authors": [{"name": name, "count": count} for name, count in author_counts.most_common(5)],
        "top_tags": [{"name": name, "count": count} for name, count in tag_counts.most_common(10)],
    }


def summarize_headlines(headlines: list[HeadlineRecord], pages_fetched: int = 0) -> dict[str, Any]:
    """Compute counts, top domains, and highest-scored headline."""
    domain_counts = Counter(h.domain for h in headlines if h.domain)
    top_domain, top_domain_count = domain_counts.most_common(1)[0] if domain_counts else ("N/A", 0)

    scored = [h for h in headlines if h.points is not None]
    top_story = max(scored, key=lambda h: h.points or 0) if scored else None

    return {
        "total_headlines": len(headlines),
        "pages_fetched": pages_fetched,
        "unique_domains": len(domain_counts),
        "most_common_domain": {"name": top_domain, "count": top_domain_count},
        "top_story": (
            {"title": top_story.title, "points": top_story.points, "url": top_story.url}
            if top_story
            else None
        ),
        "top_domains": [{"name": name, "count": count} for name, count in domain_counts.most_common(5)],
    }


def save_quotes_files(quotes_payload: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    """Save quotes as quotes.json (list of quote records) and readable quotes.txt."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "quotes.json"
    txt_path = output_dir / "quotes.txt"

    items = quotes_payload["items"]
    summary = quotes_payload["summary"]

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)

    lines = [
        "QUOTES SCRAPE REPORT",
        "=" * 60,
        f"Source: {quotes_payload['source']}",
        f"Scraped at (UTC): {quotes_payload['scraped_at']}",
        f"Total quotes: {summary['total_quotes']} across {summary['pages_fetched']} page(s)",
        f"Most quoted author: {summary['most_quoted_author']['name']} ({summary['most_quoted_author']['count']} quotes)",
        f"Most common tag: {summary['most_common_tag']['name']} ({summary['most_common_tag']['count']} uses)",
        "=" * 60,
        "",
    ]

    for idx, q in enumerate(items, start=1):
        tags_str = ", ".join(q["tags"]) if q["tags"] else "none"
        lines.append(f"{idx}. {q['text']}")
        lines.append(f"   — {q['author']} | Tags: [{tags_str}]")
        lines.append("")

    txt_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, txt_path


def save_headlines_files(headlines_payload: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    """Save headlines as headlines.json and readable headlines.txt."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "headlines.json"
    txt_path = output_dir / "headlines.txt"

    items = headlines_payload["items"]
    summary = headlines_payload["summary"]

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)

    lines = [
        "TECH HEADLINES SCRAPE REPORT",
        "=" * 60,
        f"Source: {headlines_payload['source']}",
        f"Scraped at (UTC): {headlines_payload['scraped_at']}",
        f"Total headlines: {summary['total_headlines']} across {summary['pages_fetched']} page(s)",
        f"Top domain: {summary['most_common_domain']['name']} ({summary['most_common_domain']['count']} stories)",
        "=" * 60,
        "",
    ]

    for idx, item in enumerate(items, start=1):
        pts = f"{item['points']} pts" if item["points"] is not None else "n/a"
        comments = f"{item['comments_count']} comments" if item["comments_count"] is not None else "0 comments"
        lines.append(f"{idx}. {item['title']} ({item['domain']})")
        lines.append(f"   {pts} | by {item['author']} | {item['age']} | {comments}")
        lines.append(f"   URL: {item['url']}")
        lines.append("")

    txt_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, txt_path


def print_summary_report(quotes_payload: dict[str, Any] | None, headlines_payload: dict[str, Any] | None) -> None:
    """Print human-readable analytics summary to stdout."""
    if quotes_payload:
        s = quotes_payload["summary"]
        print("\n--- Quotes Summary ---")
        print(f"Source: {quotes_payload['source']}")
        print(f"Total quotes: {s['total_quotes']} (from {s['pages_fetched']} pages)")
        print(f"Most quoted author: {s['most_quoted_author']['name']} ({s['most_quoted_author']['count']})")
        print(f"Most common tag: {s['most_common_tag']['name']} ({s['most_common_tag']['count']})")

    if headlines_payload:
        s = headlines_payload["summary"]
        print("\n--- Tech Headlines Summary ---")
        print(f"Source: {headlines_payload['source']}")
        print(f"Total headlines: {s['total_headlines']} (from {s['pages_fetched']} page)")
        print(f"Most common domain: {s['most_common_domain']['name']} ({s['most_common_domain']['count']})")
        if s["top_story"]:
            print(f"Highest scored story: {s['top_story']['title']} ({s['top_story']['points']} points)")


def parse_args() -> argparse.Namespace:
    """Parse command-line options for the scraper."""
    parser = argparse.ArgumentParser(
        description="Polite BeautifulSoup web scraper for quotes and tech headlines."
    )
    parser.add_argument(
        "--source",
        choices=["quotes", "headlines", "all"],
        default="all",
        help="Which source(s) to scrape (default: all).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Maximum number of paginated pages to fetch for quotes (default: all pages).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=MIN_POLITE_DELAY,
        help="Polite delay in seconds between requests (minimum 1.0s).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("."),
        help="Directory where JSON and TXT outputs will be saved.",
    )
    return parser.parse_args()


def main() -> int:
    """CLI entry point."""
    args = parse_args()
    quotes_payload: dict[str, Any] | None = None
    headlines_payload: dict[str, Any] | None = None

    try:
        if args.source in ("quotes", "all"):
            quotes_payload = scrape_quotes(max_pages=args.max_pages, delay=args.delay)
            q_json, q_txt = save_quotes_files(quotes_payload, args.output_dir)
            print(f"Saved quotes to {q_json} and {q_txt}")

        if args.source in ("headlines", "all"):
            headlines_payload = scrape_headlines(max_pages=1, delay=args.delay)
            h_json, h_txt = save_headlines_files(headlines_payload, args.output_dir)
            print(f"Saved headlines to {h_json} and {h_txt}")

        print_summary_report(quotes_payload, headlines_payload)
        return 0
    except ScraperError as exc:
        print(f"Scraper error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
