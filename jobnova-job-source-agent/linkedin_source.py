from __future__ import annotations

import json
from urllib.parse import urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from utils import DEFAULT_HEADERS, normalize_text, normalize_url


BLOCKED_WEBSITE_DOMAINS = {
    "linkedin.com",
    "indeed.com",
    "glassdoor.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
}


def _walk_json(value):
    """Recursively walk through dictionaries and lists."""
    if isinstance(value, dict):
        yield value

        for child in value.values():
            yield from _walk_json(child)

    elif isinstance(value, list):
        for child in value:
            yield from _walk_json(child)


def _is_linkedin_job_url(url: str) -> bool:
    """Validate that the input resembles a LinkedIn job URL."""
    try:
        normalized_url = normalize_url(url)
    except ValueError:
        return False

    parsed = urlparse(normalized_url)

    domain = parsed.netloc.lower()
    path = parsed.path.lower()

    is_linkedin = (
        domain == "linkedin.com"
        or domain == "www.linkedin.com"
        or domain.endswith(".linkedin.com")
    )

    is_job_page = (
        "/jobs/view/" in path
        or "/jobs/collections/" in path
    )

    return is_linkedin and is_job_page


def _clean_linkedin_url(url: str) -> str:
    """Remove tracking query parameters and URL fragments."""
    normalized_url = normalize_url(url)
    parsed = urlparse(normalized_url)

    return urlunparse(
        parsed._replace(
            query="",
            fragment="",
        )
    )


def _domain(url: str) -> str:
    """Return a normalized domain without www."""
    try:
        return (
            urlparse(normalize_url(url))
            .netloc.lower()
            .removeprefix("www.")
        )
    except ValueError:
        return ""


def _looks_like_official_website(url: str) -> bool:
    """
    Check whether a URL may represent an official company website.
    """
    try:
        normalized_url = normalize_url(url)
    except ValueError:
        return False

    domain = _domain(normalized_url)

    if not domain:
        return False

    if any(
        domain == blocked
        or domain.endswith(f".{blocked}")
        for blocked in BLOCKED_WEBSITE_DOMAINS
    ):
        return False

    path = urlparse(normalized_url).path.lower()

    blocked_extensions = (
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".svg",
        ".pdf",
        ".zip",
    )

    return not path.endswith(blocked_extensions)


def _extract_jobposting_jsonld(
    soup: BeautifulSoup,
) -> dict | None:
    """Find the first schema.org JobPosting object."""
    scripts = soup.find_all(
        "script",
        type="application/ld+json",
    )

    for script in scripts:
        raw = (
            script.string
            or script.get_text(strip=True)
        )

        if not raw:
            continue

        try:
            payload = json.loads(raw)
        except (
            json.JSONDecodeError,
            TypeError,
        ):
            continue

        for item in _walk_json(payload):
            item_type = item.get("@type")

            if item_type == "JobPosting":
                return item

            if (
                isinstance(item_type, list)
                and "JobPosting" in item_type
            ):
                return item

    return None


def _extract_from_jsonld(
    soup: BeautifulSoup,
) -> dict:
    """Extract job and company information from JSON-LD."""
    result = {
        "job_title": None,
        "company_name": None,
        "linkedin_company_url": None,
        "company_website_url": None,
    }

    jobposting = _extract_jobposting_jsonld(soup)

    if not jobposting:
        return result

    job_title = normalize_text(
        str(jobposting.get("title", ""))
    )

    if job_title:
        result["job_title"] = job_title

    hiring_organization = jobposting.get(
        "hiringOrganization"
    )

    if not isinstance(
        hiring_organization,
        dict,
    ):
        return result

    company_name = normalize_text(
        str(
            hiring_organization.get(
                "name",
                "",
            )
        )
    )

    if company_name:
        result["company_name"] = company_name

    possible_urls: list[str] = []

    organization_url = hiring_organization.get(
        "url"
    )

    if isinstance(organization_url, str):
        possible_urls.append(organization_url)

    same_as = hiring_organization.get(
        "sameAs"
    )

    if isinstance(same_as, str):
        possible_urls.append(same_as)

    elif isinstance(same_as, list):
        possible_urls.extend(
            str(item)
            for item in same_as
            if item
        )

    for possible_url in possible_urls:
        possible_url = normalize_text(
            possible_url
        )

        if not possible_url:
            continue

        try:
            normalized_url = normalize_url(
                possible_url
            )
        except ValueError:
            continue

        if "linkedin.com/company/" in normalized_url.lower():
            result["linkedin_company_url"] = (
                _clean_linkedin_url(
                    normalized_url
                )
            )

        elif _looks_like_official_website(
            normalized_url
        ):
            result["company_website_url"] = (
                normalized_url
            )

    return result


def _extract_meta_content(
    soup: BeautifulSoup,
    property_name: str,
) -> str | None:
    """Extract content from an Open Graph meta tag."""
    tag = soup.find(
        "meta",
        property=property_name,
    )

    if not tag:
        return None

    value = normalize_text(
        tag.get("content")
    )

    return value or None


def _extract_title_and_company_from_meta(
    soup: BeautifulSoup,
) -> tuple[str | None, str | None]:
    """
    Attempt to infer job title and company from the page title.

    Common LinkedIn patterns include:
        Job Title | Company | LinkedIn
        Company hiring Job Title in Location | LinkedIn
    """
    page_title = _extract_meta_content(
        soup,
        "og:title",
    )

    if not page_title and soup.title:
        page_title = normalize_text(
            soup.title.get_text(
                " ",
                strip=True,
            )
        )

    if not page_title:
        return None, None

    cleaned_title = page_title.replace(
        " | LinkedIn",
        "",
    ).strip()

    if " hiring " in cleaned_title.lower():
        lower_title = cleaned_title.lower()
        hiring_index = lower_title.find(
            " hiring "
        )

        company_name = cleaned_title[
            :hiring_index
        ].strip()

        remaining = cleaned_title[
            hiring_index
            + len(" hiring "):
        ].strip()

        if " in " in remaining:
            job_title = remaining.split(
                " in ",
                1,
            )[0].strip()
        else:
            job_title = remaining

        return (
            job_title or None,
            company_name or None,
        )

    parts = [
        part.strip()
        for part in cleaned_title.split("|")
        if part.strip()
    ]

    if len(parts) >= 2:
        return parts[0], parts[1]

    return cleaned_title or None, None


def _extract_company_link(
    soup: BeautifulSoup,
) -> tuple[str | None, str | None]:
    """Find a LinkedIn company-page link and its visible name."""
    for anchor in soup.find_all(
        "a",
        href=True,
    ):
        href = normalize_text(
            anchor.get("href")
        )

        if (
            "linkedin.com/company/"
            not in href.lower()
        ):
            continue

        try:
            company_url = _clean_linkedin_url(
                href
            )
        except ValueError:
            continue

        company_name = normalize_text(
            anchor.get_text(
                " ",
                strip=True,
            )
        )

        return (
            company_url,
            company_name or None,
        )

    return None, None


def extract_linkedin_source(
    linkedin_job_url: str,
) -> dict:
    """
    Read publicly available metadata from a LinkedIn job page.

    This function:
    - Does not open a browser.
    - Does not request login.
    - Does not store cookies.
    - Does not collect credentials.
    - Does not bypass LinkedIn access controls.
    """
    if not _is_linkedin_job_url(
        linkedin_job_url
    ):
        raise ValueError(
            "Enter a valid LinkedIn job URL containing "
            "'linkedin.com/jobs/view/'."
        )

    linkedin_job_url = normalize_url(
        linkedin_job_url
    )

    steps: list[str] = [
        f"Received LinkedIn job URL: {linkedin_job_url}",
        "Attempting public metadata extraction without login",
    ]

    warnings: list[str] = []

    result = {
        "source_job_url": linkedin_job_url,
        "job_title": None,
        "company_name": None,
        "linkedin_company_url": None,
        "company_website_url": None,
        "status": "partial",
        "steps": steps,
        "warnings": warnings,
    }

    try:
        response = requests.get(
            linkedin_job_url,
            headers=DEFAULT_HEADERS,
            timeout=20,
            allow_redirects=True,
        )

        response.raise_for_status()

    except requests.RequestException as exc:
        warnings.append(
            "LinkedIn public page could not be downloaded. "
            "Use the company name and official website fallback."
        )

        steps.append(
            f"Public LinkedIn request was unavailable: {exc}"
        )

        return result

    final_url = response.url.lower()

    if any(
        signal in final_url
        for signal in [
            "/login",
            "/checkpoint",
            "/authwall",
        ]
    ):
        warnings.append(
            "LinkedIn required authentication. "
            "No login was attempted."
        )

        steps.append(
            "LinkedIn authentication wall detected"
        )

        return result

    soup = BeautifulSoup(
        response.text,
        "lxml",
    )

    steps.append(
        "Public LinkedIn HTML downloaded successfully"
    )

    jsonld_data = _extract_from_jsonld(
        soup
    )

    result.update(
        {
            key: value
            for key, value in jsonld_data.items()
            if value
        }
    )

    meta_job_title, meta_company_name = (
        _extract_title_and_company_from_meta(
            soup
        )
    )

    if not result["job_title"]:
        result["job_title"] = meta_job_title

    if not result["company_name"]:
        result["company_name"] = (
            meta_company_name
        )

    company_page_url, company_link_name = (
        _extract_company_link(
            soup
        )
    )

    if (
        not result["linkedin_company_url"]
        and company_page_url
    ):
        result["linkedin_company_url"] = (
            company_page_url
        )

    if (
        not result["company_name"]
        and company_link_name
    ):
        result["company_name"] = (
            company_link_name
        )

    if result["job_title"]:
        steps.append(
            f"Identified LinkedIn job title: "
            f"{result['job_title']}"
        )

    if result["company_name"]:
        steps.append(
            f"Identified company name: "
            f"{result['company_name']}"
        )
    else:
        warnings.append(
            "Company name was not available publicly."
        )

    if result["company_website_url"]:
        steps.append(
            "Identified official company website: "
            f"{result['company_website_url']}"
        )
    else:
        warnings.append(
            "Official company website was not available "
            "in the public LinkedIn metadata. "
            "Use the manual company website fallback."
        )

    if (
        result["company_name"]
        and result["company_website_url"]
    ):
        result["status"] = "success"

    elif (
        result["company_name"]
        or result["job_title"]
    ):
        result["status"] = "partial"

    else:
        result["status"] = "unavailable"

    return result