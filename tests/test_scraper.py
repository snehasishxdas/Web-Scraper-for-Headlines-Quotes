"""Unit tests for scraper parsing, safety guards, file exports, and API payloads."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from api.scrape import build_response_payload
import scraper


SAMPLE_QUOTES_HTML = """
<html>
  <body>
    <div class="quote">
      <span class="text">“Be yourself; everyone else is already taken.”</span>
      <span>by <small class="author">Oscar Wilde</small>
      <a href="/author/Oscar-Wilde">(about)</a></span>
      <div class="tags">
        <a class="tag" href="/tag/be-yourself/page/1/">be-yourself</a>
        <a class="tag" href="/tag/honesty/page/1/">honesty</a>
      </div>
    </div>
    <div class="quote">
      <span class="text">“Stay curious.”</span>
      <span></span>
    </div>
    <li class="next"><a href="/page/2/">Next &rarr;</a></li>
  </body>
</html>
"""

SAMPLE_HN_HTML = """
<html>
  <body>
    <table>
      <tr class="athing submission" id="999">
        <td class="title"><span class="rank">1.</span></td>
        <td class="title">
          <span class="titleline">
            <a href="https://example.org/post">Example Tech Headline</a>
            <span class="sitebit comhead">(<a href="from?site=example.org"><span class="sitestr">example.org</span></a>)</span>
          </span>
        </td>
      </tr>
      <tr>
        <td colspan="2"></td>
        <td class="subtext">
          <span class="subline">
            <span class="score">142 points</span>
            by <a href="user?id=alice">alice</a>
            <span class="age"><a href="item?id=999">2 hours ago</a></span>
            | <a href="item?id=999">28 comments</a>
          </span>
        </td>
      </tr>
    </table>
  </body>
</html>
"""


class ScraperTests(unittest.TestCase):
    def test_parse_quotes_handles_missing_elements_safely(self) -> None:
        records, next_url = scraper.parse_quotes_page(
            SAMPLE_QUOTES_HTML, "https://quotes.toscrape.com", page=1
        )
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].author, "Oscar Wilde")
        self.assertEqual(records[0].tags, ["be-yourself", "honesty"])
        self.assertEqual(records[0].author_url, "https://quotes.toscrape.com/author/Oscar-Wilde")
        self.assertEqual(records[1].author, "Unknown")
        self.assertEqual(records[1].tags, [])
        self.assertEqual(next_url, "https://quotes.toscrape.com/page/2/")

    def test_parse_headlines_extracts_fields(self) -> None:
        records, next_url = scraper.parse_headlines_page(
            SAMPLE_HN_HTML, "https://news.ycombinator.com"
        )
        self.assertEqual(len(records), 1)
        item = records[0]
        self.assertEqual(item.rank, 1)
        self.assertEqual(item.title, "Example Tech Headline")
        self.assertEqual(item.domain, "example.org")
        self.assertEqual(item.points, 142)
        self.assertEqual(item.author, "alice")
        self.assertEqual(item.comments_count, 28)
        self.assertIsNone(next_url)

    def test_save_quotes_writes_utf8_json_and_text(self) -> None:
        records, _ = scraper.parse_quotes_page(
            SAMPLE_QUOTES_HTML, "https://quotes.toscrape.com", page=1
        )
        payload = {
            "source": "https://quotes.toscrape.com",
            "scraped_at": "2026-12-13T00:00:00+00:00",
            "summary": scraper.summarize_quotes(records, pages_fetched=1),
            "items": [vars(r) for r in records],
        }
        with tempfile.TemporaryDirectory() as tmp:
            json_path, txt_path = scraper.save_quotes_files(payload, Path(tmp))
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(len(loaded), 2)
            self.assertIn("“Be yourself", loaded[0]["text"])
            txt_content = txt_path.read_text(encoding="utf-8")
            self.assertIn("Oscar Wilde", txt_content)

    def test_api_cached_and_validation(self) -> None:
        status, data = build_response_payload("source=quotes&mode=cached")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(data["items"]), 20)

        bad_status, bad_data = build_response_payload("source=invalid&mode=cached")
        self.assertEqual(bad_status, 400)
        self.assertIn("error", bad_data)


if __name__ == "__main__":
    unittest.main()
