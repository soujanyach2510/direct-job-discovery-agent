from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from models import LinkCandidate
from utils import (
    extract_links,
    extract_page_title,
    fetch_page,
    get_domain,
    normalize_text,
    normalize_url,
)


CAREER_TERMS: dict[str, int] = {
    "careers": 15,
    "career": 12,
    "jobs": 12,
    "job openings": 14,
    "open positions": 14,
    "open roles": 14,
    "join us": 13,
    "join our team": 13,
    "work with us": 12,
    "opportunities": 8,
    "vacancies": 10,
    "employment": 8,
}


COMMON_CAREER_PATHS = [
    "/careers",
    "/jobs",
    "/career",
    "/join-us",
    "/join-our-team",
    "/work-with-us",
    "/open-positions",
    "/job-openings",
    "/company/careers",
    "/about/careers",
]


ATS_DOMAINS: dict[str, str] = {
    "jobs.lever.co": "Lever",
    "lever.co": "Lever",
    "boards.greenhouse.io": "Greenhouse",
    "job-boards.greenhouse.io": "Greenhouse",
    "greenhouse.io": "Greenhouse",
    "jobs.ashbyhq.com": "Ashby",
    "ashbyhq.com": "Ashby",
    "myworkdayjobs.com": "Workday",
    "workdayjobs.com": "Workday",
    "smartrecruiters.com": "SmartRecruiters",
    "jobs.smartrecruiters.com": "SmartRecruiters",
    "icims.com": "iCIMS",
    "jobs.jobvite.com": "Jobvite",
    "jobvite.com": "Jobvite",
    "applytojob.com": "JazzHR",
    "bamboohr.com": "BambooHR",
    "recruitee.com": "Recruitee",
    "teamtailor.com": "Teamtailor",
}


NEGATIVE_TERMS = {
    "privacy",
    "terms",
    "contact",
    "support",
    "help center",
    "investors",
    "press",
    "news",
    "blog",
    "login",
    "sign in",
    "customer",
}


def detect_ats_platform(url: str) -> str | None:
    """Identify a common ATS platform from a URL."""
    domain = get_domain(url)

    for ats_domain, platform in ATS_DOMAINS.items():
        if ats_domain in domain:
            return platform

    return None


def _looks_like_individual_job_url(url: str) -> bool:
    """
    Return True when a URL appears to represent one specific job rather than
    a general careers page.
    """
    path = urlparse(url).path.lower().rstrip("/")

    individual_patterns = [
        r"/jobs?/\d+$",
        r"/positions?/\d+$",
        r"/openings?/\d+$",
        r"/jobs?/[a-f0-9-]{20,}$",
        r"/positions?/[a-f0-9-]{20,}$",
    ]

    return any(re.search(pattern, path) for pattern in individual_patterns)


def score_career_link(text: str, url: str) -> tuple[int, list[str]]:
    """Score a link based on whether it appears to lead to a careers page."""
    normalized_text = normalize_text(text).lower()
    normalized_url = normalize_url(url)
    url_lower = normalized_url.lower()

    score = 0
    reasons: list[str] = []

    combined = f"{normalized_text} {url_lower}"

    for term, weight in CAREER_TERMS.items():
        if term in combined:
            score += weight
            reasons.append(f"Contains career signal '{term}'")

    ats_platform = detect_ats_platform(normalized_url)

    if ats_platform:
        score += 12
        reasons.append(f"Recognized ATS platform: {ats_platform}")

    parsed_path = urlparse(normalized_url).path.lower()

    if parsed_path.rstrip("/") in {
        "/careers",
        "/jobs",
        "/career",
        "/join-us",
        "/join-our-team",
        "/work-with-us",
    }:
        score += 10
        reasons.append("Uses a standard careers URL path")

    if normalized_text in {"careers", "jobs", "join us", "work with us"}:
        score += 10
        reasons.append("Anchor text is an exact careers phrase")

    for negative_term in NEGATIVE_TERMS:
        if negative_term in normalized_text:
            score -= 10
            reasons.append(f"Contains unrelated signal '{negative_term}'")

    if _looks_like_individual_job_url(normalized_url):
        score -= 8
        reasons.append("Appears to be an individual job rather than a careers page")

    return score, reasons


def _page_looks_like_careers(final_url: str, page_title: str, page_text: str) -> bool:
    """Validate that a fetched candidate page actually appears job-related."""
    ats_platform = detect_ats_platform(final_url)

    if ats_platform:
        return True

    title_lower = page_title.lower()
    text_lower = page_text.lower()[:12_000]
    path_lower = urlparse(final_url).path.lower()

    strong_title_signals = [
        "careers",
        "jobs",
        "join our team",
        "job opportunities",
        "open positions",
        "vacancies",
    ]

    if any(signal in title_lower for signal in strong_title_signals):
        return True

    if any(
        path in path_lower
        for path in [
            "/careers",
            "/jobs",
            "/join-us",
            "/work-with-us",
            "/open-positions",
        ]
    ):
        return True

    page_signals = [
        "search jobs",
        "view open positions",
        "open roles",
        "job openings",
        "join our team",
        "explore careers",
        "current vacancies",
        "available positions",
    ]

    return any(signal in text_lower for signal in page_signals)


def _add_candidate(
    candidates: dict[str, LinkCandidate],
    text: str,
    url: str,
    score: int,
    reason: str,
) -> None:
    """Add a candidate while keeping only its highest-scoring version."""
    try:
        normalized_url = normalize_url(url)
    except ValueError:
        return

    candidate = LinkCandidate(
        text=normalize_text(text),
        url=normalized_url,
        score=score,
        reason=reason,
    )

    existing = candidates.get(normalized_url)

    if existing is None or candidate.score > existing.score:
        candidates[normalized_url] = candidate


def find_career_page(company_website_url: str) -> dict:
    """
    Discover and validate the most likely careers page for a company.

    Returns:
        {
            "company_website_url": "...",
            "career_page_url": "...",
            "ats_platform": "...",
            "score": 30,
            "reason": "...",
            "links_inspected": 50,
            "steps": [...]
        }
    """
    company_website_url = normalize_url(company_website_url)

    steps: list[str] = []
    candidates: dict[str, LinkCandidate] = {}

    steps.append(f"Opening company website: {company_website_url}")

    homepage_final_url, homepage_soup = fetch_page(company_website_url)
    homepage_title = extract_page_title(homepage_soup)

    steps.append(
        f"Company homepage loaded: {homepage_title or homepage_final_url}"
    )

    homepage_links = extract_links(homepage_soup, homepage_final_url)

    steps.append(f"Inspected {len(homepage_links)} homepage links")

    # Strategy 1: Score links found directly on the homepage.
    for link in homepage_links:
        score, reasons = score_career_link(
            text=link["text"],
            url=link["url"],
        )

        if score < 8:
            continue

        _add_candidate(
            candidates=candidates,
            text=link["text"],
            url=link["url"],
            score=score,
            reason="; ".join(reasons),
        )

    # Strategy 2: Try standard careers URL paths.
    for path in COMMON_CAREER_PATHS:
        candidate_url = urljoin(homepage_final_url, path)

        _add_candidate(
            candidates=candidates,
            text=path.strip("/").replace("-", " ").title(),
            url=candidate_url,
            score=10,
            reason=f"Common careers path tested: {path}",
        )

    if not candidates:
        raise RuntimeError(
            "No careers-page candidates were discovered from the company website."
        )

    ranked_candidates = sorted(
        candidates.values(),
        key=lambda candidate: candidate.score,
        reverse=True,
    )

    steps.append(
        f"Generated {len(ranked_candidates)} possible careers-page candidates"
    )

    validation_errors: list[str] = []

    # Validate the strongest candidates first.
    for candidate in ranked_candidates[:20]:
        try:
            final_url, candidate_soup = fetch_page(candidate.url)

            page_title = extract_page_title(candidate_soup)
            page_text = normalize_text(
                candidate_soup.get_text(" ", strip=True)
            )

            if not _page_looks_like_careers(
                final_url=final_url,
                page_title=page_title,
                page_text=page_text,
            ):
                validation_errors.append(
                    f"Rejected {candidate.url}: page did not look like a careers page"
                )
                continue

            ats_platform = detect_ats_platform(final_url)

            steps.append(f"Validated careers page: {final_url}")

            if ats_platform:
                steps.append(f"Detected ATS platform: {ats_platform}")
            else:
                steps.append("Careers page appears to be company-hosted")

            confidence_score = min(
                0.99,
                0.55 + (candidate.score / 100),
            )

            return {
                "company_website_url": homepage_final_url,
                "career_page_url": final_url,
                "ats_platform": ats_platform or "Company-hosted or unknown",
                "score": candidate.score,
                "confidence_score": round(confidence_score, 2),
                "reason": candidate.reason,
                "links_inspected": len(homepage_links),
                "steps": steps,
            }

        except Exception as exc:
            validation_errors.append(
                f"Could not validate {candidate.url}: {exc}"
            )

    error_summary = "\n".join(validation_errors[:5])

    raise RuntimeError(
        "Candidates were discovered, but none could be validated as a careers page."
        + (f"\nExamples:\n{error_summary}" if error_summary else "")
    )