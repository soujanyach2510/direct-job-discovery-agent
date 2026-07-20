from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def normalize_text(value: str | None) -> str:
    """Collapse repeated whitespace and safely handle missing values."""
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_url(url: str) -> str:
    """Normalize a URL and remove fragments."""
    url = normalize_text(url)

    if not url:
        raise ValueError("URL cannot be empty.")

    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    parsed = urlparse(url)

    if not parsed.netloc:
        raise ValueError(f"Invalid URL: {url}")

    normalized = parsed._replace(fragment="")
    return urlunparse(normalized)


def get_domain(url: str) -> str:
    """Return a normalized domain without www."""
    parsed = urlparse(normalize_url(url))
    return parsed.netloc.lower().removeprefix("www.")


def is_same_domain(first_url: str, second_url: str) -> bool:
    """Check whether two URLs belong to the same root domain."""
    first_domain = get_domain(first_url)
    second_domain = get_domain(second_url)

    return (
        first_domain == second_domain
        or first_domain.endswith(f".{second_domain}")
        or second_domain.endswith(f".{first_domain}")
    )


def fetch_page(
    url: str,
    timeout: int = 20,
) -> tuple[str, BeautifulSoup]:
    """
    Download a page and return its final URL and parsed HTML.

    Raises requests exceptions for inaccessible pages.
    """
    normalized_url = normalize_url(url)

    response = requests.get(
        normalized_url,
        headers=DEFAULT_HEADERS,
        timeout=timeout,
        allow_redirects=True,
    )
    response.raise_for_status()

    content_type = response.headers.get("content-type", "").lower()

    if "html" not in content_type:
        raise ValueError(
            f"Expected an HTML page but received: {content_type or 'unknown'}"
        )

    soup = BeautifulSoup(response.text, "lxml")
    return response.url, soup


def extract_page_title(soup: BeautifulSoup) -> str:
    """Extract the HTML page title."""
    if not soup.title:
        return ""

    return normalize_text(soup.title.get_text(" ", strip=True))


def extract_links(
    soup: BeautifulSoup,
    base_url: str,
) -> list[dict[str, str]]:
    """Extract unique HTTP links from a parsed page."""
    links: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = normalize_text(anchor.get("href"))
        text = normalize_text(anchor.get_text(" ", strip=True))

        if not href:
            continue

        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue

        absolute_url = urljoin(base_url, href)

        if not absolute_url.startswith(("http://", "https://")):
            continue

        absolute_url = normalize_url(absolute_url)

        if absolute_url in seen_urls:
            continue

        seen_urls.add(absolute_url)

        links.append(
            {
                "text": text,
                "url": absolute_url,
            }
        )

    return links