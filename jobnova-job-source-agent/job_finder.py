from __future__ import annotations

import json
import math
import re
from difflib import SequenceMatcher
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import requests
import tldextract
from bs4 import BeautifulSoup
from ddgs import DDGS

from career_finder import detect_ats_platform
from utils import (
    DEFAULT_HEADERS,
    extract_links,
    extract_page_title,
    fetch_page,
    normalize_text,
    normalize_url,
)


_TLD = tldextract.TLDExtract(
    suffix_list_urls=None
)


LISTING_TERMS = {
    "open positions",
    "view open positions",
    "search jobs",
    "view jobs",
    "browse jobs",
    "find jobs",
    "job openings",
    "open roles",
    "view roles",
    "available positions",
    "current vacancies",
    "explore opportunities",
    "see all roles",
    "view all jobs",
}


NEGATIVE_TERMS = {
    "privacy",
    "terms",
    "cookie",
    "talent community",
    "job alerts",
    "sign in",
    "login",
    "benefits",
    "culture",
    "locations",
    "departments",
    "teams",
    "learning",
    "trust hub",
}


JOB_SIGNALS = {
    "apply now",
    "apply for this job",
    "submit application",
    "job description",
    "responsibilities",
    "qualifications",
    "requirements",
    "employment type",
    "salary range",
    "compensation",
}


STOP_WORDS = {
    "a",
    "an",
    "and",
    "at",
    "for",
    "in",
    "of",
    "on",
    "the",
    "to",
    "with",
    "remote",
    "hybrid",
    "amer",
    "emea",
    "apac",
    "usa",
    "us",
    "united",
    "states",
    "only",
    "area",
}


ROLE_FAMILIES: dict[str, set[str]] = {
    "engineering": {
        "engineer",
        "engineering",
        "developer",
        "software",
        "backend",
        "frontend",
        "fullstack",
        "platform",
        "infrastructure",
        "devops",
        "sre",
        "mobile",
        "ios",
        "android",
        "machine",
        "learning",
        "ml",
        "ai",
        "data",
        "research",
        "scientist",
        "technical",
        "security",
        "intelligence",
        "threat",
    },
    "sales": {
        "sales",
        "business",
        "development",
        "account",
        "executive",
        "partnerships",
        "representative",
        "revenue",
    },
    "product": {
        "product",
        "program",
        "project",
        "manager",
        "management",
        "owner",
    },
    "design": {
        "design",
        "designer",
        "ux",
        "ui",
        "creative",
    },
    "marketing": {
        "marketing",
        "communications",
        "content",
        "brand",
        "growth",
    },
    "operations": {
        "operations",
        "operational",
        "strategy",
        "analyst",
        "finance",
        "legal",
        "compliance",
        "governance",
        "risk",
        "people",
        "recruiter",
        "talent",
    },
}


ENGINEERING = ROLE_FAMILIES[
    "engineering"
]


API_SOURCES = {
    "ashby_public_api",
    "greenhouse_public_api",
}


def _normalize_title(
    value: str | None,
) -> str:
    value = re.sub(
        r"[^a-z0-9+#]+",
        " ",
        normalize_text(
            value
        ).lower(),
    )

    return re.sub(
        r"\s+",
        " ",
        value,
    ).strip()


def _tokens(
    value: str | None,
) -> set[str]:
    return {
        token
        for token in _normalize_title(
            value
        ).split()
        if (
            len(token) >= 2
            and token not in STOP_WORDS
        )
    }


def _families(
    value: str | None,
) -> set[str]:
    tokens = _tokens(
        value
    )

    return {
        family
        for family, words
        in ROLE_FAMILIES.items()
        if tokens & words
    }


def _compatible(
    target: str | None,
    candidate: str | None,
) -> bool:
    if not normalize_text(
        target
    ):
        return True

    target_tokens = _tokens(
        target
    )

    candidate_tokens = _tokens(
        candidate
    )

    if (
        not target_tokens
        or not candidate_tokens
    ):
        return False

    target_families = _families(
        target
    )

    candidate_families = _families(
        candidate
    )

    target_engineering = (
        "engineering"
        in target_families
        or bool(
            target_tokens
            & ENGINEERING
        )
    )

    candidate_engineering = (
        "engineering"
        in candidate_families
        or bool(
            candidate_tokens
            & ENGINEERING
        )
    )

    if target_engineering:
        return candidate_engineering

    if target_families:
        return bool(
            target_families
            & candidate_families
        )

    return bool(
        target_tokens
        & candidate_tokens
    )


def score_title_similarity(
    target: str | None,
    candidate: str | None,
) -> int:
    left = _normalize_title(
        target
    )

    right = _normalize_title(
        candidate
    )

    if not left or not right:
        return 0

    if left == right:
        return 100

    left_tokens = _tokens(
        target
    )

    right_tokens = _tokens(
        candidate
    )

    if (
        not left_tokens
        or not right_tokens
    ):
        return round(
            SequenceMatcher(
                None,
                left,
                right,
            ).ratio()
            * 50
        )

    common = (
        left_tokens
        & right_tokens
    )

    union = (
        left_tokens
        | right_tokens
    )

    score = (
        len(common)
        / len(left_tokens)
        * 45
        + len(common)
        / len(right_tokens)
        * 15
        + len(common)
        / len(union)
        * 20
        + SequenceMatcher(
            None,
            left,
            right,
        ).ratio()
        * 20
    )

    left_families = _families(
        target
    )

    right_families = _families(
        candidate
    )

    if (
        left_families
        and right_families
    ):
        score += (
            10
            if (
                left_families
                & right_families
            )
            else -40
        )

    if not _compatible(
        target,
        candidate,
    ):
        score -= 50

    return max(
        0,
        min(
            100,
            round(score),
        ),
    )


def _registered_label(
    url: str,
) -> str:
    host = (
        urlparse(
            normalize_url(url)
        )
        .netloc
        .lower()
        .split(
            ":",
            1,
        )[0]
    )

    return normalize_text(
        _TLD(host).domain
    ).lower()


def _same_host(
    left: str,
    right: str,
) -> bool:
    return (
        urlparse(
            normalize_url(left)
        ).netloc.lower()
        ==
        urlparse(
            normalize_url(right)
        ).netloc.lower()
    )


def _requests_snapshot(
    url: str,
) -> dict:
    final_url, soup = fetch_page(
        url
    )

    return {
        "final_url": final_url,
        "title": extract_page_title(
            soup
        ),
        "text": normalize_text(
            soup.get_text(
                " ",
                strip=True,
            )
        ),
        "links": extract_links(
            soup,
            final_url,
        ),
        "soup": soup,
        "html": str(soup),
        "method": "requests",
    }


def _playwright_snapshot(
    url: str,
) -> dict:
    try:
        from playwright.sync_api import (
            sync_playwright,
        )

    except ImportError as exc:
        raise RuntimeError(
            "Install Playwright with: "
            "python -m pip install playwright && "
            "python -m playwright install chromium"
        ) from exc

    with sync_playwright() as playwright:
        browser = (
            playwright
            .chromium
            .launch(
                headless=True
            )
        )

        page = browser.new_page(
            viewport={
                "width": 1440,
                "height": 1000,
            },
            user_agent=(
                "Mozilla/5.0 "
                "(Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 "
                "(KHTML, like Gecko) "
                "Chrome/124.0 Safari/537.36"
            ),
        )

        try:
            page.goto(
                url,
                wait_until=(
                    "domcontentloaded"
                ),
                timeout=60_000,
            )

            page.wait_for_timeout(
                1_800
            )

            for _ in range(3):
                page.evaluate(
                    "window.scrollTo("
                    "0, document.body.scrollHeight)"
                )

                page.wait_for_timeout(
                    500
                )

            raw_links = (
                page.eval_on_selector_all(
                    "a[href]",
                    """
                    elements => elements.map(
                        element => ({
                            text: (
                                element.innerText ||
                                element.textContent ||
                                ''
                            ).trim(),
                            url: element.href
                        })
                    )
                    """,
                )
            )

            links: list[
                dict[str, str]
            ] = []

            seen: set[str] = set()

            for item in raw_links:
                raw_url = normalize_text(
                    item.get("url")
                )

                if not raw_url.startswith(
                    (
                        "http://",
                        "https://",
                    )
                ):
                    continue

                try:
                    normalized_url = (
                        normalize_url(
                            raw_url
                        )
                    )

                except ValueError:
                    continue

                if normalized_url in seen:
                    continue

                seen.add(
                    normalized_url
                )

                links.append(
                    {
                        "text": normalize_text(
                            item.get("text")
                        ),
                        "url": normalized_url,
                    }
                )

            html = page.content()

            soup = BeautifulSoup(
                html,
                "lxml",
            )

            try:
                body_text = (
                    page.locator(
                        "body"
                    )
                    .inner_text(
                        timeout=5_000
                    )
                )

            except Exception:
                body_text = (
                    soup.get_text(
                        " ",
                        strip=True,
                    )
                )

            return {
                "final_url": page.url,
                "title": normalize_text(
                    page.title()
                ),
                "text": normalize_text(
                    body_text
                ),
                "links": links,
                "soup": soup,
                "html": html,
                "method": "playwright",
            }

        finally:
            browser.close()


def _snapshot(
    url: str,
) -> dict:
    try:
        return _requests_snapshot(
            url
        )

    except Exception as request_error:
        try:
            return _playwright_snapshot(
                url
            )

        except Exception as browser_error:
            raise RuntimeError(
                f"Could not load {url}. "
                f"Requests: {request_error}. "
                f"Browser: {browser_error}"
            ) from browser_error


def _merge_links(
    *groups: list[
        dict[str, str]
    ],
) -> list[dict[str, str]]:
    output: list[
        dict[str, str]
    ] = []

    seen: set[str] = set()

    for group in groups:
        for link in group:
            try:
                url = normalize_url(
                    link["url"]
                )

            except (
                KeyError,
                ValueError,
            ):
                continue

            if url in seen:
                continue

            seen.add(url)

            output.append(
                {
                    "text": normalize_text(
                        link.get("text")
                    ),
                    "url": url,
                }
            )

    return output


def _segments(
    url: str,
) -> list[str]:
    return [
        part
        for part in urlparse(
            normalize_url(url)
        ).path.split("/")
        if part
    ]


def _known_ats_job(
    url: str,
) -> bool:
    parsed = urlparse(
        normalize_url(url)
    )

    host = parsed.netloc.lower()

    path = (
        parsed.path
        .lower()
        .rstrip("/")
    )

    segments = _segments(
        url
    )

    query = parse_qs(
        parsed.query
    )

    if "jobs.lever.co" in host:
        return (
            len(segments) >= 2
            and segments[-1]
            not in {
                "jobs",
                "search",
            }
        )

    if "greenhouse.io" in host:
        return (
            bool(
                re.search(
                    r"/jobs/\d+$",
                    path,
                )
            )
            or "gh_jid" in query
        )

    if (
        "jobs.ashbyhq.com"
        in host
        or "jobs.smartrecruiters.com"
        in host
    ):
        return len(segments) >= 2

    if (
        "myworkdayjobs.com"
        in host
        or "workdayjobs.com"
        in host
    ):
        return (
            "/job/" in path
            and len(segments) >= 3
        )

    if "icims.com" in host:
        return bool(
            re.search(
                r"/jobs/\d+",
                path,
            )
        )

    if "jobvite.com" in host:
        return (
            "/job/" in path
            or len(segments) >= 3
        )

    return False


def _direct_job_url(
    url: str,
) -> bool:
    normalized_url = normalize_url(
        url
    )

    if _known_ats_job(
        normalized_url
    ):
        return True

    parsed = urlparse(
        normalized_url
    )

    path = (
        parsed.path
        .lower()
        .rstrip("/")
    )

    query = parse_qs(
        parsed.query
    )

    if any(
        key in query
        for key in (
            "jobid",
            "job_id",
            "requisitionid",
            "reqid",
            "gh_jid",
        )
    ):
        return True

    patterns = (
        r"/(?:jobs?|positions?|openings?|vacancies?)/"
        r"\d{5,}(?:/[^/]+)?$",

        r"/(?:jobs?|positions?|openings?|vacancies?)/"
        r"[^/]+/\d{5,}(?:/[^/]+)?$",

        r"/(?:job|jobs|position|positions|opening|openings)/"
        r"[^/]{8,}$",

        r"/job-details?/[^/]+$",
    )

    return any(
        re.search(
            pattern,
            path,
        )
        for pattern in patterns
    )


def _listing_link(
    text: str,
    url: str,
) -> bool:
    lower_text = normalize_text(
        text
    ).lower()

    path = (
        urlparse(
            normalize_url(url)
        )
        .path
        .lower()
        .rstrip("/")
    )

    return (
        any(
            term in lower_text
            for term in LISTING_TERMS
        )
        or path.endswith(
            (
                "/jobs",
                "/careers/jobs",
                "/open-positions",
                "/positions",
                "/openings",
            )
        )
    )


def _title_hint(
    text: str,
    url: str,
) -> str:
    anchor = normalize_text(
        text
    )

    if (
        anchor
        and anchor.lower()
        not in LISTING_TERMS
        and len(anchor) <= 220
    ):
        return anchor

    for segment in reversed(
        _segments(url)
    ):
        if (
            segment.isdigit()
            or re.fullmatch(
                r"[a-f0-9-]{20,}",
                segment.lower(),
            )
        ):
            continue

        cleaned = normalize_text(
            re.sub(
                r"[-_]+",
                " ",
                segment,
            )
        )

        if cleaned.lower() not in {
            "job",
            "jobs",
            "position",
            "positions",
        }:
            return cleaned

    return anchor


def _rank_direct_links(
    links: list[
        dict[str, str]
    ],
    target: str | None,
) -> list[dict]:
    ranked: list[dict] = []

    for link in links:
        text = normalize_text(
            link.get("text")
        )

        try:
            url = normalize_url(
                link["url"]
            )

        except (
            KeyError,
            ValueError,
        ):
            continue

        if any(
            term in text.lower()
            for term in NEGATIVE_TERMS
        ):
            continue

        if not _direct_job_url(
            url
        ):
            continue

        title = _title_hint(
            text,
            url,
        )

        similarity = (
            score_title_similarity(
                target,
                title,
            )
        )

        score = (
            60
            + similarity
            + (
                20
                if _known_ats_job(
                    url
                )
                else 0
            )
        )

        ranked.append(
            {
                "text": (
                    title
                    or "Open Position"
                ),
                "url": url,
                "score": score,
                "title_match_score": (
                    similarity
                ),
                "reason": (
                    "Direct job link discovered "
                    "on careers website"
                ),
                "source": "html_link",
            }
        )

    return sorted(
        ranked,
        key=lambda item: (
            item[
                "title_match_score"
            ],
            item["score"],
        ),
        reverse=True,
    )


def _ashby_token(
    url: str,
) -> str | None:
    parsed = urlparse(
        normalize_url(url)
    )

    if (
        "jobs.ashbyhq.com"
        not in parsed.netloc.lower()
    ):
        return None

    parts = _segments(
        url
    )

    return (
        parts[0]
        if parts
        else None
    )


def _greenhouse_token(
    url: str,
) -> str | None:
    parsed = urlparse(
        normalize_url(url)
    )

    host = parsed.netloc.lower()

    parts = _segments(
        url
    )

    if (
        "job-boards.greenhouse.io"
        in host
        or "boards.greenhouse.io"
        in host
    ):
        return (
            parts[0]
            if parts
            else None
        )

    if (
        "boards-api.greenhouse.io"
        in host
        and "boards" in parts
    ):
        index = parts.index(
            "boards"
        )

        if (
            index + 1
            < len(parts)
        ):
            return parts[
                index + 1
            ]

    return None


def _ats_tokens(
    snapshot: dict,
) -> tuple[
    set[str],
    set[str],
]:
    ashby: set[str] = set()

    greenhouse: set[str] = set()

    urls = [
        snapshot["final_url"]
    ] + [
        link.get(
            "url",
            "",
        )
        for link
        in snapshot.get(
            "links",
            [],
        )
    ]

    for url in urls:
        try:
            ashby_token = _ashby_token(
                url
            )

            greenhouse_token = (
                _greenhouse_token(
                    url
                )
            )

        except ValueError:
            continue

        if ashby_token:
            ashby.add(
                ashby_token
            )

        if greenhouse_token:
            greenhouse.add(
                greenhouse_token
            )

    html = snapshot.get(
        "html",
        "",
    )

    ashby.update(
        re.findall(
            r"jobs\.ashbyhq\.com/"
            r"([A-Za-z0-9_-]+)",
            html,
            re.IGNORECASE,
        )
    )

    greenhouse.update(
        re.findall(
            r"(?:job-boards|boards)"
            r"\.greenhouse\.io/"
            r"([A-Za-z0-9_-]+)",
            html,
            re.IGNORECASE,
        )
    )

    greenhouse.update(
        re.findall(
            r"boards-api\.greenhouse\.io/"
            r"v1/boards/"
            r"([A-Za-z0-9_-]+)",
            html,
            re.IGNORECASE,
        )
    )

    fallback = _registered_label(
        snapshot["final_url"]
    )

    if fallback:
        if not ashby:
            ashby.add(
                fallback
            )

        if not greenhouse:
            greenhouse.add(
                fallback
            )

    return (
        ashby,
        greenhouse,
    )


def _ashby_jobs(
    token: str,
    target: str | None,
) -> list[dict]:
    response = requests.get(
        (
            "https://api.ashbyhq.com/"
            "posting-api/job-board/"
            f"{token}"
        ),
        headers=DEFAULT_HEADERS,
        timeout=30,
    )

    response.raise_for_status()

    output: list[dict] = []

    for job in response.json().get(
        "jobs",
        [],
    ):
        if (
            job.get("isListed")
            is False
        ):
            continue

        title = normalize_text(
            job.get("title")
        )

        url = normalize_text(
            job.get("jobUrl")
        )

        if not title or not url:
            continue

        similarity = (
            score_title_similarity(
                target,
                title,
            )
        )

        output.append(
            {
                "text": title,
                "url": normalize_url(
                    url
                ),
                "score": (
                    200
                    + similarity
                ),
                "title_match_score": (
                    similarity
                ),
                "reason": (
                    "Ashby public API returned "
                    "a currently listed job"
                ),
                "source": (
                    "ashby_public_api"
                ),
            }
        )

    return output


def _greenhouse_jobs(
    token: str,
    target: str | None,
) -> list[dict]:
    response = requests.get(
        (
            "https://boards-api.greenhouse.io/"
            "v1/boards/"
            f"{token}/jobs"
        ),
        headers=DEFAULT_HEADERS,
        params={
            "content": "true",
        },
        timeout=30,
    )

    response.raise_for_status()

    output: list[dict] = []

    for job in response.json().get(
        "jobs",
        [],
    ):
        title = normalize_text(
            job.get("title")
        )

        url = normalize_text(
            job.get(
                "absolute_url"
            )
        )

        if not title or not url:
            continue

        similarity = (
            score_title_similarity(
                target,
                title,
            )
        )

        output.append(
            {
                "text": title,
                "url": normalize_url(
                    url
                ),
                "score": (
                    200
                    + similarity
                ),
                "title_match_score": (
                    similarity
                ),
                "reason": (
                    "Greenhouse Job Board API "
                    "returned a published job"
                ),
                "source": (
                    "greenhouse_public_api"
                ),
            }
        )

    return output


def _load_ats(
    snapshot: dict,
    target: str | None,
    tried_ashby: set[str],
    tried_greenhouse: set[str],
    steps: list[str],
) -> list[dict]:
    candidates: list[dict] = []

    (
        ashby_tokens,
        greenhouse_tokens,
    ) = _ats_tokens(
        snapshot
    )

    for token in sorted(
        ashby_tokens
    ):
        if token in tried_ashby:
            continue

        tried_ashby.add(
            token
        )

        try:
            found = _ashby_jobs(
                token,
                target,
            )

        except Exception:
            continue

        if found:
            candidates.extend(
                found
            )

            steps.append(
                f"Loaded {len(found)} "
                "listed jobs from "
                f"Ashby board '{token}'"
            )

    for token in sorted(
        greenhouse_tokens
    ):
        if token in tried_greenhouse:
            continue

        tried_greenhouse.add(
            token
        )

        try:
            found = _greenhouse_jobs(
                token,
                target,
            )

        except Exception:
            continue

        if found:
            candidates.extend(
                found
            )

            steps.append(
                f"Loaded {len(found)} "
                "published jobs from "
                f"Greenhouse board '{token}'"
            )

    return candidates


def _page_url(
    url: str,
    number: int,
) -> str:
    parsed = urlparse(
        normalize_url(url)
    )

    query = parse_qs(
        parsed.query,
        keep_blank_values=True,
    )

    query["page"] = [
        str(number)
    ]

    return urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(
                query,
                doseq=True,
            ),
            "",
        )
    )


def _pagination_urls(
    snapshot: dict,
    max_pages: int = 15,
) -> list[str]:
    current = urlparse(
        normalize_url(
            snapshot["final_url"]
        )
    )

    current_path = (
        current.path
        .rstrip("/")
    )

    numbers: set[int] = set()

    for link in snapshot.get(
        "links",
        [],
    ):
        try:
            parsed = urlparse(
                normalize_url(
                    link["url"]
                )
            )

        except (
            KeyError,
            ValueError,
        ):
            continue

        if (
            parsed.netloc.lower()
            != current.netloc.lower()
        ):
            continue

        if (
            parsed.path.rstrip("/")
            != current_path
        ):
            continue

        for value in parse_qs(
            parsed.query
        ).get(
            "page",
            [],
        ):
            if value.isdigit():
                numbers.add(
                    int(value)
                )

    match = re.search(
        r"\b(\d+)\s+to\s+"
        r"(\d+)\s+of\s+"
        r"(\d+)\b",
        snapshot.get(
            "text",
            "",
        ),
        re.IGNORECASE,
    )

    if match:
        start, end, total = map(
            int,
            match.groups(),
        )

        page_size = max(
            1,
            end - start + 1,
        )

        total_pages = math.ceil(
            total / page_size
        )

        numbers.update(
            range(
                1,
                min(
                    total_pages,
                    max_pages,
                )
                + 1,
            )
        )

    current_value = parse_qs(
        current.query
    ).get(
        "page",
        ["1"],
    )[0]

    current_page = (
        int(current_value)
        if current_value.isdigit()
        else 1
    )

    return [
        _page_url(
            snapshot["final_url"],
            number,
        )
        for number in sorted(
            numbers
        )
        if (
            1 <= number <= max_pages
            and number != current_page
        )
    ]


def _crawl_listing(
    first: dict,
    target: str | None,
    tried_ashby: set[str],
    tried_greenhouse: set[str],
    steps: list[str],
    warnings: list[str],
    max_pages: int = 15,
) -> tuple[
    list[dict],
    list[str],
]:
    candidates: list[dict] = []

    visited: list[str] = []

    queue: list[dict] = [
        first
    ]

    queued: set[str] = {
        normalize_url(
            first["final_url"]
        )
    }

    while (
        queue
        and len(visited) < max_pages
    ):
        page = queue.pop(0)

        page_url = normalize_url(
            page["final_url"]
        )

        if page_url in visited:
            continue

        visited.append(
            page_url
        )

        candidates.extend(
            _rank_direct_links(
                page.get(
                    "links",
                    [],
                ),
                target,
            )
        )

        candidates.extend(
            _load_ats(
                page,
                target,
                tried_ashby,
                tried_greenhouse,
                steps,
            )
        )

        for url in _pagination_urls(
            page,
            max_pages,
        ):
            if (
                url in queued
                or url in visited
            ):
                continue

            queued.add(
                url
            )

            try:
                queue.append(
                    _snapshot(url)
                )

            except Exception as exc:
                warnings.append(
                    "Could not load "
                    f"pagination page "
                    f"{url}: {exc}"
                )

    if len(visited) > 1:
        steps.append(
            f"Crawled {len(visited)} "
            "paginated company-hosted "
            "job-listing pages"
        )

    return (
        candidates,
        visited,
    )


def _site_search(
    career_url: str,
    target: str | None,
    warnings: list[str],
) -> list[dict]:
    if not target:
        return []

    host = urlparse(
        normalize_url(
            career_url
        )
    ).netloc.lower()

    query = (
        f'site:{host} '
        f'"{target}"'
    )

    try:
        results = list(
            DDGS().text(
                query,
                max_results=10,
            )
        )

    except Exception as exc:
        warnings.append(
            "Company-careers site "
            f"search failed: {exc}"
        )

        return []

    output: list[dict] = []

    for result in results:
        raw_url = normalize_text(
            result.get("href")
            or result.get("url")
        )

        title = normalize_text(
            result.get("title")
        )

        if not raw_url:
            continue

        try:
            url = normalize_url(
                raw_url
            )

        except ValueError:
            continue

        if not _same_host(
            url,
            career_url,
        ):
            continue

        if not _direct_job_url(
            url
        ):
            continue

        similarity = (
            score_title_similarity(
                target,
                title,
            )
        )

        output.append(
            {
                "text": (
                    title
                    or _title_hint(
                        "",
                        url,
                    )
                ),
                "url": url,
                "score": (
                    150
                    + similarity
                ),
                "title_match_score": (
                    similarity
                ),
                "reason": (
                    "Public site search "
                    "discovered a direct "
                    "company careers URL"
                ),
                "source": "site_search",
            }
        )

    return output


def _walk_json(
    value,
):
    if isinstance(
        value,
        dict,
    ):
        yield value

        for child in value.values():
            yield from _walk_json(
                child
            )

    elif isinstance(
        value,
        list,
    ):
        for child in value:
            yield from _walk_json(
                child
            )


def _jobposting(
    soup: BeautifulSoup,
) -> dict | None:
    for script in soup.find_all(
        "script",
        type="application/ld+json",
    ):
        raw = (
            script.string
            or script.get_text(
                strip=True
            )
        )

        if not raw:
            continue

        try:
            payload = json.loads(
                raw
            )

        except (
            json.JSONDecodeError,
            TypeError,
        ):
            continue

        for item in _walk_json(
            payload
        ):
            item_type = item.get(
                "@type"
            )

            if (
                item_type
                == "JobPosting"
                or (
                    isinstance(
                        item_type,
                        list,
                    )
                    and "JobPosting"
                    in item_type
                )
            ):
                return item

    return None


def _extract_title(
    snapshot: dict,
) -> str:
    generic = {
        "careers",
        "jobs",
        "job search",
        "open positions",
        "open roles",
    }

    for h1 in snapshot[
        "soup"
    ].find_all(
        "h1"
    ):
        title = normalize_text(
            h1.get_text(
                " ",
                strip=True,
            )
        )

        if (
            title
            and 3 <= len(title) <= 220
            and title.lower()
            not in generic
        ):
            return title

    posting = _jobposting(
        snapshot["soup"]
    )

    if posting:
        title = normalize_text(
            str(
                posting.get(
                    "title",
                    "",
                )
            )
        )

        if title:
            return title

    meta = snapshot[
        "soup"
    ].find(
        "meta",
        property="og:title",
    )

    if meta:
        title = normalize_text(
            meta.get("content")
        )

        if (
            title
            and title.lower()
            not in generic
        ):
            return title

    title = normalize_text(
        snapshot.get("title")
    )

    for separator in (
        " | ",
        " - ",
        " — ",
        " · ",
    ):
        if separator in title:
            title = (
                title.split(
                    separator
                )[0]
                .strip()
            )

            break

    return (
        title
        or "Open Position"
    )


def _job_page(
    snapshot: dict,
) -> bool:
    if _jobposting(
        snapshot["soup"]
    ):
        return True

    text = snapshot.get(
        "text",
        "",
    ).lower()[:25_000]

    signals = sum(
        signal in text
        for signal in JOB_SIGNALS
    )

    return (
        (
            _known_ats_job(
                snapshot[
                    "final_url"
                ]
            )
            and signals >= 1
        )
        or (
            _direct_job_url(
                snapshot[
                    "final_url"
                ]
            )
            and signals >= 2
        )
    )


def _dedupe(
    candidates: list[dict],
) -> list[dict]:
    unique: dict[
        str,
        dict,
    ] = {}

    for candidate in candidates:
        current = unique.get(
            candidate["url"]
        )

        if (
            current is None
            or (
                candidate[
                    "title_match_score"
                ],
                candidate["score"],
            )
            > (
                current[
                    "title_match_score"
                ],
                current["score"],
            )
        ):
            unique[
                candidate["url"]
            ] = candidate

    return sorted(
        unique.values(),
        key=lambda item: (
            item[
                "title_match_score"
            ],
            item["score"],
        ),
        reverse=True,
    )


def _result(
    career_url: str,
    target: str | None,
    title: str,
    url: str,
    candidate: dict,
    similarity: int,
    links_inspected: int,
    pages_visited: list[str],
    steps: list[str],
    warnings: list[str],
) -> dict:
    confidence = (
        0.99
        if similarity >= 90
        else round(
            min(
                0.99,
                (
                    0.65
                    + similarity / 300
                    + candidate[
                        "score"
                    ]
                    / 1000
                ),
            ),
            2,
        )
    )

    return {
        "career_page_url": (
            career_url
        ),
        "target_job_title": (
            target
        ),
        "open_position_title": (
            title
        ),
        "open_position_url": url,
        "ats_platform": (
            detect_ats_platform(
                url
            )
            or "Company-hosted or unknown"
        ),
        "score": candidate[
            "score"
        ],
        "title_match_score": (
            similarity
        ),
        "selection_strategy": (
            "closest compatible title match"
            if target
            else (
                "highest-confidence "
                "validated opening"
            )
        ),
        "confidence_score": (
            confidence
        ),
        "reason": candidate[
            "reason"
        ],
        "links_inspected": (
            links_inspected
        ),
        "pages_visited": (
            pages_visited
        ),
        "steps": steps,
        "warnings": warnings,
    }


def find_open_position(
    career_page_url: str,
    target_job_title: str | None = None,
) -> dict:
    """
    Find one validated direct opening across:
    - Ashby
    - Greenhouse
    - Company-hosted listings
    - Paginated listings
    - Public careers-site search fallback
    """
    career_page_url = normalize_url(
        career_page_url
    )

    target = (
        normalize_text(
            target_job_title
        )
        or None
    )

    steps = [
        f"Opening careers page: "
        f"{career_page_url}"
    ]

    warnings: list[str] = []

    pages_visited: list[str] = []

    if target:
        steps.append(
            f"Target source role: "
            f"{target}"
        )

    career = _snapshot(
        career_page_url
    )

    pages_visited.append(
        career["final_url"]
    )

    steps.append(
        "Careers page loaded with "
        f"{career['method']}: "
        f"{career['title'] or career['final_url']}"
    )

    links = list(
        career.get(
            "links",
            [],
        )
    )

    steps.append(
        f"Inspected {len(links)} "
        "links on the careers page"
    )

    tried_ashby: set[str] = set()

    tried_greenhouse: set[str] = set()

    candidates = _load_ats(
        career,
        target,
        tried_ashby,
        tried_greenhouse,
        steps,
    )

    candidates.extend(
        _rank_direct_links(
            links,
            target,
        )
    )

    listing_links = _merge_links(
        [
            link
            for link in links
            if _listing_link(
                link.get(
                    "text",
                    "",
                ),
                link.get(
                    "url",
                    "",
                ),
            )
        ]
    )[:10]

    for listing in listing_links:
        if (
            listing["url"]
            in pages_visited
        ):
            continue

        try:
            listing_page = _snapshot(
                listing["url"]
            )

        except Exception as exc:
            warnings.append(
                "Could not inspect "
                f"listing page "
                f"{listing['url']}: "
                f"{exc}"
            )

            continue

        pages_visited.append(
            listing_page[
                "final_url"
            ]
        )

        steps.append(
            "Followed listing page: "
            f"{listing_page['final_url']}"
        )

        found, visited = (
            _crawl_listing(
                listing_page,
                target,
                tried_ashby,
                tried_greenhouse,
                steps,
                warnings,
            )
        )

        candidates.extend(
            found
        )

        for page_url in visited:
            if (
                page_url
                not in pages_visited
            ):
                pages_visited.append(
                    page_url
                )

    ranked = _dedupe(
        candidates
    )

    if (
        target
        and (
            not ranked
            or ranked[0][
                "title_match_score"
            ] < 90
        )
    ):
        searched = _site_search(
            career_page_url,
            target,
            warnings,
        )

        if searched:
            candidates.extend(
                searched
            )

            steps.append(
                "Public careers-site "
                f"search added "
                f"{len(searched)} "
                "direct job candidates"
            )

            ranked = _dedupe(
                candidates
            )

    steps.append(
        f"Generated {len(ranked)} "
        "direct job candidates"
    )

    rejected: list[str] = []

    for candidate in ranked[:150]:
        if (
            candidate.get("source")
            in API_SOURCES
        ):
            title = candidate[
                "text"
            ]

            final_url = candidate[
                "url"
            ]

        else:
            try:
                page = _snapshot(
                    candidate["url"]
                )

            except Exception as exc:
                rejected.append(
                    "Could not validate "
                    f"{candidate['url']}: "
                    f"{exc}"
                )

                continue

            if not _job_page(
                page
            ):
                rejected.append(
                    f"Rejected "
                    f"{candidate['url']}: "
                    "not a job page"
                )

                continue

            title = _extract_title(
                page
            )

            final_url = page[
                "final_url"
            ]

        if (
            target
            and not _compatible(
                target,
                title,
            )
        ):
            rejected.append(
                f"Rejected '{title}': "
                "incompatible role family"
            )

            continue

        similarity = (
            score_title_similarity(
                target,
                title,
            )
        )

        if (
            target
            and similarity < 35
        ):
            rejected.append(
                f"Rejected '{title}': "
                f"only {similarity}% "
                "title similarity"
            )

            continue

        steps.append(
            "Validated direct job page: "
            f"{final_url}"
        )

        if target:
            steps.append(
                "Selected closest opening: "
                f"{title} "
                f"({similarity}% "
                "title match)"
            )

        else:
            steps.append(
                f"Selected opening: "
                f"{title}"
            )

        return _result(
            career_page_url,
            target,
            title,
            final_url,
            candidate,
            similarity,
            len(links),
            pages_visited,
            steps,
            warnings,
        )

    if target:
        message = (
            "No sufficiently related "
            "open position could be "
            "validated for "
            f"'{target}'. "
            "The agent refused to "
            "return an unrelated role."
        )

    else:
        message = (
            "No direct open-position "
            "page could be validated."
        )

    if rejected:
        message += (
            " Examples: "
            + " ".join(
                rejected[:8]
            )
        )

    if warnings:
        message += (
            " Warnings: "
            + " ".join(
                warnings[:5]
            )
        )

    raise RuntimeError(
        message
    )