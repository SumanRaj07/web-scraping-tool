# Web Scraping Tool

A command-line web scraping tool written in Python. Give it one or more URLs
and it fetches each page and extracts structured information — title,
headings, links, text, and (at higher levels) metadata, images, tables,
forms, the main article content, and embedded structured data.

**Extraction level demonstrated: Advanced** (all three levels are implemented;
choose with `--level`).

## Features

| Level | What is extracted |
|-------|-------------------|
| `basic` | Title, headings (h1–h6), links (absolute URLs), visible text |
| `medium` | Basic + metadata (description, Open Graph, …), images, tables, lists, forms |
| `advanced` | Medium + main article content, JSON-LD structured data, word count, reading time, page language |

Other features:

- **Multiple URLs** at once, as arguments or from a file (`--file urls.txt`)
- **JSON or CSV output**, to the terminal or a file (`--output`)
- **Robust error handling** — invalid URLs, timeouts, connection failures,
  HTTP error statuses and non-HTML responses are reported per URL, and one
  bad URL never stops the rest of a batch
- Redirects are followed; the final URL is reported
- Relative links and image sources are converted to absolute URLs
- Duplicate links are removed
- Exit code `0` if at least one page succeeded, `1` if all failed
- Automated tests (offline, no network needed)

## Setup

Requires Python 3.10 or newer.

```bash
python -m pip install -r requirements.txt
```

## Usage

```bash
# Basic extraction, JSON printed to the terminal
python scraper.py https://example.com

# Medium level, several URLs
python scraper.py https://example.com https://www.wikipedia.org --level medium

# Advanced level, saved to a file
python scraper.py https://en.wikipedia.org/wiki/Web_scraping --level advanced --output out.json

# URLs from a file (one per line), CSV summary for a spreadsheet
python scraper.py --file urls.txt --format csv --output results.csv
```

Options: `--level basic|medium|advanced`, `--format json|csv`,
`--output FILE`, `--file FILE`, `--timeout SECONDS` (default 15).

## Output

JSON output is a list with one object per URL:

```json
[
  {
    "url": "https://example.com",
    "final_url": "https://example.com/",
    "status_code": 200,
    "title": "Example Domain",
    "headings": {"h1": ["Example Domain"]},
    "links": [{"text": "More information...", "href": "https://www.iana.org/domains/example"}],
    "text": "Example Domain\nThis domain is for use in illustrative examples..."
  }
]
```

A failed URL produces `{"url": "...", "error": "..."}` instead, so the
output always has one entry per input URL.

CSV output has one summary row per URL: url, final URL, status code, title,
and counts of headings, links, images and tables.

See `sample_output.json` and `sample_output.csv` for real output generated
by this tool.

## How it works / design decisions

- **requests + BeautifulSoup** — the standard, readable Python scraping stack.
  No headless browser: the tool targets normal server-rendered pages, which
  keeps it fast, simple and dependable.
- **One file, layered functions** — fetching, each extractor, output
  formatting and the CLI are separate small functions, so every part can be
  read and tested on its own.
- **Main-content extraction** (advanced) uses a readability-style heuristic:
  candidate containers (`article`, `main`, `section`, `div`) are scored by
  their paragraph text length minus their link text length, which reliably
  separates the article from menus and sidebars without site-specific rules.
- **Errors are data, not crashes** — `scrape()` always returns a dict, so
  batch runs and the CSV summary stay complete even when some URLs fail.
- **Polite defaults** — a descriptive User-Agent, a 15-second timeout, and
  no aggressive crawling; the tool fetches exactly the URLs it is given.

## Tests

```bash
python -m pip install pytest
python -m pytest
```

The tests run fully offline against fixture HTML and cover the extractors,
error handling and CSV output.

## Limitations

- Pages that need JavaScript to render their content will return only the
  server-sent HTML (a headless browser would be the next step).
- Sites behind a login are not supported.
- Always check a site's terms of use and `robots.txt` before scraping it.
