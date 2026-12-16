"""Offline tests for scraper.py — no network needed.

Run with:  python -m pytest
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import scraper  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

HTML = """
<html lang="en">
<head>
  <title>Test Page Title</title>
  <meta name="description" content="A page used for testing.">
  <meta property="og:title" content="OG Title">
  <script type="application/ld+json">
    {"@context": "https://schema.org", "@type": "Article", "headline": "Test"}
  </script>
</head>
<body>
  <nav><a href="/home">Home</a></nav>
  <h1>Main Heading</h1>
  <h2>Section One</h2>
  <article>
    <p>This is the first paragraph of the article and it is long enough to count.</p>
    <p>This is the second paragraph of the article, also long enough to count here.</p>
  </article>
  <a href="/about">About us</a>
  <a href="https://other.example.com/page">External</a>
  <a href="#fragment">Fragment</a>
  <img src="/images/cat.jpg" alt="A cat">
  <table>
    <tr><th>Name</th><th>Score</th></tr>
    <tr><td>Asha</td><td>91</td></tr>
    <tr><td>Rohan</td><td>87</td></tr>
  </table>
  <ul><li>First</li><li>Second</li></ul>
  <form action="/search" method="post">
    <input name="q" type="text" placeholder="Search">
    <input name="go" type="submit">
  </form>
</body>
</html>
"""

BASE = "https://example.com/start"


def soup():
    return BeautifulSoup(HTML, "html.parser")


def test_title_and_headings():
    s = soup()
    assert scraper.extract_title(s) == "Test Page Title"
    headings = scraper.extract_headings(s)
    assert headings["h1"] == ["Main Heading"]
    assert headings["h2"] == ["Section One"]


def test_links_are_absolute_and_filtered():
    links = scraper.extract_links(soup(), BASE)
    hrefs = [link["href"] for link in links]
    assert "https://example.com/home" in hrefs
    assert "https://example.com/about" in hrefs
    assert "https://other.example.com/page" in hrefs
    assert not any("#fragment" in h for h in hrefs)


def test_metadata_images_tables_lists_forms():
    s = soup()
    meta = scraper.extract_metadata(s)
    assert meta["description"] == "A page used for testing."
    assert meta["og:title"] == "OG Title"

    images = scraper.extract_images(s, BASE)
    assert images == [{"src": "https://example.com/images/cat.jpg", "alt": "A cat"}]

    tables = scraper.extract_tables(s)
    assert tables[0][0] == ["Name", "Score"]
    assert tables[0][1] == ["Asha", "91"]

    assert scraper.extract_lists(s) == [["First", "Second"]]

    forms = scraper.extract_forms(s, BASE)
    assert forms[0]["action"] == "https://example.com/search"
    assert forms[0]["method"] == "post"
    assert forms[0]["fields"][0]["name"] == "q"


def test_main_content_and_structured_data():
    s = soup()
    main = scraper.extract_main_content(s)
    assert "first paragraph" in main
    assert "second paragraph" in main

    data = scraper.extract_structured_data(s)
    assert data[0]["@type"] == "Article"


def test_visible_text_excludes_navigation():
    text = scraper.extract_visible_text(soup())
    assert "Main Heading" in text
    assert "Home" not in text  # inside <nav>


def test_invalid_url_returns_error_dict():
    result = scraper.scrape("not-a-url")
    assert "error" in result
    assert "Invalid URL" in result["error"]


def test_csv_output_shape():
    results = [
        {"url": "https://a.example", "final_url": "https://a.example",
         "status_code": 200, "title": "A", "headings": {"h1": ["A"]},
         "links": [{"text": "x", "href": "https://b.example"}]},
        {"url": "bad", "error": "Invalid URL"},
    ]
    rows = scraper.to_csv(results).strip().splitlines()
    assert rows[0].startswith("url,final_url,status_code")
    assert len(rows) == 3
    assert "Invalid URL" in rows[2]
