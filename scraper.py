#!/usr/bin/env python3
"""
Web Scraping Tool
=================

Fetches one or more web pages and extracts structured information from them.

Extraction levels
-----------------
basic     Title, headings, links and the visible text of the page.
medium    Everything in basic, plus metadata, images, tables, lists, forms.
advanced  Everything in medium, plus the main article content (readability
          style), JSON-LD structured data, word count and reading time.

Examples
--------
    python scraper.py https://example.com
    python scraper.py https://example.com https://www.wikipedia.org --level medium
    python scraper.py --file urls.txt --format csv --output results.csv
    python scraper.py https://en.wikipedia.org/wiki/Web_scraping --level advanced --output out.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 WebScraperTool/1.0"
)
DEFAULT_TIMEOUT = 15  # seconds
LEVELS = ("basic", "medium", "advanced")


class ScrapeError(Exception):
    """Raised when a page cannot be fetched or is not usable HTML."""


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def fetch(url: str, timeout: int = DEFAULT_TIMEOUT) -> tuple[str, str, int]:
    """Fetch *url* and return ``(html, final_url, status_code)``.

    Raises ScrapeError with a human-readable message for an invalid URL,
    a network failure, a timeout, an HTTP error status, or a response
    that is not HTML.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ScrapeError(f"Invalid URL: {url!r} (must start with http:// or https://)")

    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            allow_redirects=True,
        )
    except requests.exceptions.Timeout:
        raise ScrapeError(f"Timed out after {timeout}s while fetching {url}")
    except requests.exceptions.ConnectionError:
        raise ScrapeError(f"Could not connect to {url} (DNS or network problem)")
    except requests.exceptions.RequestException as exc:
        raise ScrapeError(f"Failed to fetch {url}: {exc}")

    if response.status_code >= 400:
        raise ScrapeError(f"{url} returned HTTP {response.status_code} {response.reason}")

    content_type = response.headers.get("Content-Type", "")
    if "html" not in content_type.lower():
        raise ScrapeError(
            f"{url} is not an HTML page (Content-Type: {content_type or 'unknown'})"
        )

    if not response.encoding:
        response.encoding = response.apparent_encoding or "utf-8"
    return response.text, response.url, response.status_code


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

def clean_text(text: str) -> str:
    """Collapse runs of whitespace and trim."""
    return re.sub(r"\s+", " ", text).strip()


def extract_title(soup: BeautifulSoup) -> str:
    if soup.title and soup.title.string:
        return clean_text(soup.title.string)
    h1 = soup.find("h1")
    return clean_text(h1.get_text()) if h1 else ""


def extract_headings(soup: BeautifulSoup) -> dict[str, list[str]]:
    headings: dict[str, list[str]] = {}
    for level in range(1, 7):
        texts = [clean_text(h.get_text()) for h in soup.find_all(f"h{level}")]
        texts = [t for t in texts if t]
        if texts:
            headings[f"h{level}"] = texts
    return headings


def extract_links(soup: BeautifulSoup, base_url: str) -> list[dict[str, str]]:
    links, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urljoin(base_url, href)
        if absolute in seen:
            continue
        seen.add(absolute)
        links.append({"text": clean_text(a.get_text()), "href": absolute})
    return links


def extract_visible_text(soup: BeautifulSoup) -> str:
    """Visible text with scripts, styles and navigation chrome removed."""
    body = BeautifulSoup(str(soup), "html.parser")  # work on a copy
    for tag in body(["script", "style", "noscript", "svg", "header", "footer", "nav"]):
        tag.decompose()
    lines = [clean_text(line) for line in body.get_text(separator="\n").splitlines()]
    return "\n".join(line for line in lines if line)


def extract_metadata(soup: BeautifulSoup) -> dict[str, str]:
    meta: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        key = tag.get("name") or tag.get("property")
        content = tag.get("content")
        if key and content:
            meta[key.lower()] = clean_text(content)
    # Keep the useful keys; drop the long tail of site-specific noise.
    keep_prefixes = ("description", "keywords", "author", "og:", "twitter:", "robots")
    return {k: v for k, v in meta.items() if k.startswith(keep_prefixes)}


def extract_images(soup: BeautifulSoup, base_url: str) -> list[dict[str, str]]:
    images = []
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src")
        if not src:
            continue
        images.append(
            {"src": urljoin(base_url, src), "alt": clean_text(img.get("alt", ""))}
        )
    return images


def extract_tables(soup: BeautifulSoup) -> list[list[list[str]]]:
    tables = []
    for table in soup.find_all("table"):
        rows = []
        for tr in table.find_all("tr"):
            cells = [clean_text(c.get_text()) for c in tr.find_all(["th", "td"])]
            if any(cells):
                rows.append(cells)
        if rows:
            tables.append(rows)
    return tables


def extract_lists(soup: BeautifulSoup) -> list[list[str]]:
    lists = []
    for lst in soup.find_all(["ul", "ol"]):
        items = [clean_text(li.get_text()) for li in lst.find_all("li", recursive=False)]
        items = [i for i in items if i]
        if items:
            lists.append(items)
    return lists


def extract_forms(soup: BeautifulSoup, base_url: str) -> list[dict[str, Any]]:
    forms = []
    for form in soup.find_all("form"):
        fields = []
        for field in form.find_all(["input", "select", "textarea"]):
            fields.append(
                {
                    "name": field.get("name", ""),
                    "type": field.get("type", field.name),
                    "placeholder": field.get("placeholder", ""),
                }
            )
        forms.append(
            {
                "action": urljoin(base_url, form.get("action", "")),
                "method": (form.get("method") or "get").lower(),
                "fields": fields,
            }
        )
    return forms


def extract_main_content(soup: BeautifulSoup) -> str:
    """Readability-style main content: the block with the most paragraph text.

    Scores every candidate container by the total length of its <p> text,
    penalising link-heavy blocks (menus, sidebars), and returns the text of
    the best one. Falls back to the visible text when no candidate stands out.
    """
    best, best_score = None, 0
    for candidate in soup.find_all(["article", "main", "section", "div"]):
        paragraphs = candidate.find_all("p")
        if len(paragraphs) < 2:
            continue
        text_len = sum(len(clean_text(p.get_text())) for p in paragraphs)
        link_len = sum(len(clean_text(a.get_text())) for a in candidate.find_all("a"))
        score = text_len - link_len  # penalise navigation-like blocks
        if score > best_score:
            best, best_score = candidate, score
    if best is None:
        return extract_visible_text(soup)
    paragraphs = [clean_text(p.get_text()) for p in best.find_all("p")]
    return "\n\n".join(p for p in paragraphs if len(p) > 40)


def extract_structured_data(soup: BeautifulSoup) -> list[Any]:
    """Parse JSON-LD blocks embedded in the page (schema.org data)."""
    data = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data.append(json.loads(script.string or ""))
        except (json.JSONDecodeError, TypeError):
            continue  # broken JSON-LD on the page is not our failure
    return data


# ---------------------------------------------------------------------------
# Main scrape entry point
# ---------------------------------------------------------------------------

def scrape(url: str, level: str = "basic", timeout: int = DEFAULT_TIMEOUT) -> dict[str, Any]:
    """Scrape one URL at the given level. Always returns a dict.

    On failure the dict is ``{"url": ..., "error": "..."}`` so one bad URL
    never stops the rest of a batch.
    """
    try:
        html, final_url, status = fetch(url, timeout=timeout)
    except ScrapeError as exc:
        return {"url": url, "error": str(exc)}

    soup = BeautifulSoup(html, "html.parser")
    result: dict[str, Any] = {
        "url": url,
        "final_url": final_url,
        "status_code": status,
        "title": extract_title(soup),
        "headings": extract_headings(soup),
        "links": extract_links(soup, final_url),
        "text": extract_visible_text(soup),
    }

    if level in ("medium", "advanced"):
        result["metadata"] = extract_metadata(soup)
        result["images"] = extract_images(soup, final_url)
        result["tables"] = extract_tables(soup)
        result["lists"] = extract_lists(soup)
        result["forms"] = extract_forms(soup, final_url)

    if level == "advanced":
        main = extract_main_content(soup)
        words = len(main.split())
        result["main_content"] = main
        result["structured_data"] = extract_structured_data(soup)
        result["word_count"] = words
        result["reading_time_minutes"] = round(words / 200, 1) if words else 0
        html_tag = soup.find("html")
        result["language"] = html_tag.get("lang", "") if html_tag else ""

    return result


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def to_csv(results: list[dict[str, Any]]) -> str:
    """One summary row per URL — handy for opening in a spreadsheet."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["url", "final_url", "status_code", "title", "headings", "links",
         "images", "tables", "word_count", "error"]
    )
    for r in results:
        writer.writerow(
            [
                r.get("url", ""),
                r.get("final_url", ""),
                r.get("status_code", ""),
                r.get("title", ""),
                sum(len(v) for v in r.get("headings", {}).values()),
                len(r.get("links", [])),
                len(r.get("images", [])),
                len(r.get("tables", [])),
                r.get("word_count", ""),
                r.get("error", ""),
            ]
        )
    return buffer.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch web pages and extract structured information from them."
    )
    parser.add_argument("urls", nargs="*", help="One or more URLs to scrape")
    parser.add_argument("--file", help="Text file with one URL per line")
    parser.add_argument(
        "--level", choices=LEVELS, default="basic",
        help="Extraction level (default: basic)",
    )
    parser.add_argument(
        "--format", choices=("json", "csv"), default="json",
        help="Output format (default: json)",
    )
    parser.add_argument("--output", help="Write output to this file instead of stdout")
    parser.add_argument(
        "--timeout", type=int, default=DEFAULT_TIMEOUT,
        help=f"Per-request timeout in seconds (default: {DEFAULT_TIMEOUT})",
    )
    args = parser.parse_args(argv)

    urls = list(args.urls)
    if args.file:
        with open(args.file, encoding="utf-8") as fh:
            urls += [line.strip() for line in fh if line.strip() and not line.startswith("#")]
    if not urls:
        parser.error("give at least one URL, or --file with URLs")

    results = []
    for url in urls:
        print(f"Scraping {url} ...", file=sys.stderr)
        results.append(scrape(url, level=args.level, timeout=args.timeout))

    output = (
        json.dumps(results, indent=2, ensure_ascii=False)
        if args.format == "json"
        else to_csv(results)
    )
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(output)
        print(f"Wrote {len(results)} result(s) to {args.output}", file=sys.stderr)
    else:
        print(output)

    # Exit 0 if at least one page scraped successfully, 1 if all failed.
    return 0 if any("error" not in r for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
