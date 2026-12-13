# Web Scraper for Headlines & Quotes

A polite, production-ready Python web scraper built with `requests` and `beautifulsoup4` that extracts quotes and tech headlines into clean JSON and readable text files, paired with a Vercel-ready web dashboard and Python serverless API.

---

## Sources Chosen & Why Scraping Is Allowed

| Source | Purpose | Permission & `robots.txt` Verification |
|---|---|---|
| [`https://quotes.toscrape.com`](https://quotes.toscrape.com) | Main quotes dataset (100 quotes across 10 pages) | Purpose-built public scraping sandbox designed for learning HTML extraction. `/robots.txt` returns HTTP 404 (no crawl restrictions), requires no authentication, and contains no personal user data. |
| [`https://news.ycombinator.com`](https://news.ycombinator.com) | Latest tech headlines (30 front-page stories) | Public tech aggregator. Checked `/robots.txt` (`User-Agent: *`, `Crawl-delay: 30`, disallows `/vote?`, `/login`, `/reply?`, etc.). We only fetch the public front page (`/`) once per run and avoid all disallowed/authenticated endpoints. |

---

## Politeness & Safety Rules

1. **Automated `robots.txt` check:** `check_robots_policy()` reads `/robots.txt` via `urllib.robotparser.RobotFileParser` before fetching content and honors `Crawl-delay` directives.
2. **Descriptive `User-Agent`:** Every HTTP request sends `HeadlinesQuotesScraper/1.0 (+educational-project; polite-bot)`.
3. **Rate limiting:** Enforces at least `1.0s` delay (`time.sleep`) between paginated requests on `quotes.toscrape.com`, and limits `news.ycombinator.com` to a single front-page request to honor its `Crawl-delay: 30`.
4. **Timeouts & error handling:** Uses `requests.Session` with `timeout=10`, checks `response.status_code`, calls `response.raise_for_status()`, and catches `requests.RequestException` cleanly.
5. **Centralized selectors & `None` guards:** All CSS selectors are stored in `SELECTORS` at the top of `scraper.py`, and `safe_text()` verifies elements exist before calling `.get_text()`.
6. **No login or personal data:** Only public pages are accessed.

---

## HTML Structure Inspected (Browser DevTools)

### `quotes.toscrape.com`
- Quote container: `div.quote`
- Quote text: `span.text`
- Author name: `small.author`
- Author profile link: `a[href*='/author/']`
- Tags: `div.tags a.tag`
- Pagination next button: `li.next a`

### `news.ycombinator.com`
- Story row: `tr.athing` (attribute `id` holds story ID)
- Rank: `span.rank`
- Headline title & link: `span.titleline > a`
- Domain: `span.sitebit span.sitestr`
- Metadata sibling row (`tr` -> `td.subtext`): `span.score`, `a.hnuser, a[href^='user?id=']`, `span.age`, and comments link

---

## Project Structure

```text
.
├── scraper.py            # Main CLI scraper + reusable parsing/analytics module
├── api/
│   └── scrape.py         # Vercel Python serverless endpoint (/api/scrape)
├── public/
│   ├── index.html        # Interactive web dashboard
│   ├── styles.css        # Responsive UI styling
│   └── app.js            # Filtering, live scrape trigger, JSON/TXT export
├── tests/
│   └── test_scraper.py   # Unit tests for parsing, exports, and API validation
├── dev_server.py         # Local preview server matching Vercel routes
├── vercel.json           # Vercel serverless function configuration
├── requirements.txt      # requests, beautifulsoup4
├── quotes.json           # Scraped quotes output (100 records)
├── quotes.txt            # Human-readable quotes report
├── headlines.json        # Scraped tech headlines output (30 records)
├── headlines.txt         # Human-readable tech headlines report
└── README.md
```

---

## Local Setup & CLI Usage

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the scraper (quotes + headlines)
python scraper.py

# Optional CLI flags:
python scraper.py --source quotes --max-pages 5 --delay 1.5
python scraper.py --source headlines
```

### Sample Summary Output

```text
Saved quotes to quotes.json and quotes.txt
Saved headlines to headlines.json and headlines.txt

--- Quotes Summary ---
Source: https://quotes.toscrape.com
Total quotes: 100 (from 10 pages)
Most quoted author: Albert Einstein (10)
Most common tag: love (14)

--- Tech Headlines Summary ---
Source: https://news.ycombinator.com
Total headlines: 30 (from 1 page)
Most common domain: github.com/openai (2)
Highest scored story: Stop the STOP CSAM Act (951 points)
```

### Run Local Web Preview & Tests

```bash
# Run unit tests
python -m unittest discover -s tests -v

# Start local Vercel-compatible preview server at http://127.0.0.1:8000
python dev_server.py
```

---

## Deploy to Vercel

This project is pre-configured for Vercel (`vercel.json` + `public/` static UI + `api/scrape.py` Python serverless function):

### Option A: Using Vercel CLI
```bash
vercel login
vercel --prod
```

### Option B: Using GitHub + Vercel Dashboard
1. Push this repository to GitHub (make sure `quotes.json`, `quotes.txt`, `headlines.json`, `headlines.txt`, `scraper.py`, `api/`, `public/`, `requirements.txt`, and `vercel.json` are included).
2. Import the repository at [vercel.com/new](https://vercel.com/new).
3. Leave the Framework Preset as **Other** (zero build step required) and click **Deploy**.
4. Visit your live URL to browse snapshots, trigger live scrapes via `/api/scrape`, filter by tag/domain, and download JSON or clean text files.
