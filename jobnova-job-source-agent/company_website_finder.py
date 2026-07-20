from __future__ import annotations

import re
from difflib import SequenceMatcher
from urllib.parse import urlparse

import tldextract
from bs4 import BeautifulSoup
from ddgs import DDGS

from utils import (
    extract_links,
    extract_page_title,
    fetch_page,
    normalize_text,
    normalize_url,
)


# Use the bundled public-suffix snapshot.
# This prevents tldextract from making an extra network request.
_TLD_EXTRACTOR = tldextract.TLDExtract(
    suffix_list_urls=None
)


BLOCKED_REGISTERED_DOMAINS = {
    # Social networks
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "youtube.com",
    "tiktok.com",

    # Reference and company-directory websites
    "wikipedia.org",
    "crunchbase.com",
    "bloomberg.com",
    "pitchbook.com",
    "zoominfo.com",
    "apollo.io",
    "theorg.com",
    "levels.fyi",

    # Job aggregators
    "indeed.com",
    "glassdoor.com",
    "ziprecruiter.com",
    "jobright.ai",
    "builtin.com",
    "monster.com",
    "careerbuilder.com",

    # ATS platforms
    "ashbyhq.com",
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "workdayjobs.com",
    "smartrecruiters.com",
    "icims.com",
    "jobvite.com",
    "bamboohr.com",
    "recruitee.com",
    "teamtailor.com",
    "applytojob.com",
}


# These domains provide user-created websites.
# A page hosted on one of these is not treated as the company's
# official corporate homepage.
HOSTED_WEBSITE_DOMAINS = {
    "notion.site",
    "wordpress.com",
    "blogspot.com",
    "wixsite.com",
    "weebly.com",
    "webflow.io",
    "github.io",
    "gitbook.io",
    "carrd.co",
    "sites.google.com",
    "substack.com",
    "medium.com",
    "tumblr.com",
    "strikingly.com",
    "mystrikingly.com",
}


LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "limited",
    "corp",
    "corporation",
    "company",
    "co",
    "plc",
    "group",
}


APPROVED_DOMAIN_PREFIXES = (
    "get",
    "use",
    "try",
    "join",
    "go",
    "my",
)


APPROVED_DOMAIN_SUFFIXES = (
    "hq",
    "app",
    "apps",
    "ai",
    "labs",
    "lab",
    "tech",
)


PREFERRED_TLDS = {
    "com": 50,
    "io": 20,
    "ai": 20,
    "co": 12,
    "org": 8,
    "net": 5,
}


GENERATED_TLDS = (
    "com",
    "io",
    "ai",
    "co",
)


CAREER_TERMS = (
    "career",
    "careers",
    "jobs",
    "job openings",
    "open positions",
    "open roles",
    "join our team",
    "work with us",
)


class WebsiteValidationError(RuntimeError):
    """Raised when a URL is not the official company website."""


def _compact(value: str | None) -> str:
    """
    Convert text to lowercase alphanumeric characters.

    Example:
        "Notion, Inc." -> "notioninc"
    """
    return re.sub(
        r"[^a-z0-9]+",
        "",
        normalize_text(value).lower(),
    )


def _words(value: str | None) -> list[str]:
    """Return lowercase alphanumeric words."""
    return re.findall(
        r"[a-z0-9]+",
        normalize_text(value).lower(),
    )


def _hostname(url: str) -> str:
    """Return a normalized hostname without www or a port."""
    normalized_url = normalize_url(url)
    parsed = urlparse(normalized_url)

    hostname = (
        parsed.netloc
        .lower()
        .rsplit("@", 1)[-1]
        .split(":", 1)[0]
        .strip(".")
    )

    if hostname.startswith("www."):
        hostname = hostname[4:]

    if not hostname:
        raise ValueError(
            f"URL does not contain a hostname: {url}"
        )

    return hostname


def _domain_parts(
    url: str,
) -> dict[str, str]:
    """
    Return registered-domain information.

    Examples:

        https://www.notion.com/careers
        registered_domain = notion.com
        domain = notion
        suffix = com

        https://notion.notion.site/
        registered_domain = notion.site
        domain = notion
        suffix = site
        subdomain = notion
    """
    hostname = _hostname(url)
    extracted = _TLD_EXTRACTOR(hostname)

    domain = normalize_text(
        extracted.domain
    ).lower()

    suffix = normalize_text(
        extracted.suffix
    ).lower()

    subdomain = normalize_text(
        extracted.subdomain
    ).lower()

    if domain and suffix:
        registered_domain = (
            f"{domain}.{suffix}"
        )
    else:
        registered_domain = hostname

    return {
        "hostname": hostname,
        "subdomain": subdomain,
        "domain": domain or hostname,
        "suffix": suffix,
        "registered_domain": registered_domain,
    }


def _registered_root_url(
    url: str,
) -> str:
    """
    Convert any URL to its registered-domain homepage.

    Examples:
        https://www.notion.com/product
        -> https://notion.com/

        https://notion.notion.site/page
        -> https://notion.site/
    """
    parts = _domain_parts(url)

    return (
        f"https://"
        f"{parts['registered_domain']}/"
    )


def _is_blocked_url(
    url: str,
) -> bool:
    """Reject job boards, directories, social sites and hosted pages."""
    try:
        parts = _domain_parts(url)
    except ValueError:
        return True

    hostname = parts["hostname"]
    registered_domain = parts[
        "registered_domain"
    ]

    if registered_domain in BLOCKED_REGISTERED_DOMAINS:
        return True

    if registered_domain in HOSTED_WEBSITE_DOMAINS:
        return True

    # Support exact hosted hosts such as sites.google.com.
    if hostname in HOSTED_WEBSITE_DOMAINS:
        return True

    return False


def _linkedin_company_slug(
    linkedin_company_url: str | None,
) -> str:
    """
    Extract the LinkedIn company slug.

    Example:
        https://linkedin.com/company/notionhq
        -> notionhq
    """
    if not linkedin_company_url:
        return ""

    try:
        normalized_url = normalize_url(
            linkedin_company_url
        )
    except ValueError:
        return ""

    path_parts = [
        part
        for part in urlparse(
            normalized_url
        ).path.split("/")
        if part
    ]

    if "company" in path_parts:
        company_index = path_parts.index(
            "company"
        )

        if (
            company_index + 1
            < len(path_parts)
        ):
            return _compact(
                path_parts[
                    company_index + 1
                ]
            )

    if path_parts:
        return _compact(
            path_parts[-1]
        )

    return ""


def _strip_legal_words(
    company_name: str,
) -> list[str]:
    """Remove legal company-name suffixes."""
    company_words = [
        word
        for word in _words(company_name)
        if word not in LEGAL_SUFFIXES
    ]

    if (
        company_words
        and company_words[0] == "the"
    ):
        company_words = company_words[1:]

    return company_words


def _strip_approved_affix(
    value: str,
) -> str:
    """
    Remove only approved domain prefixes and suffixes.

    Examples:
        getnotion -> notion
        notionhq -> notion

    The value "notioni" remains "notioni".
    """
    result = value

    for prefix in APPROVED_DOMAIN_PREFIXES:
        if (
            result.startswith(prefix)
            and len(result)
            > len(prefix) + 2
        ):
            result = result[
                len(prefix):
            ]
            break

    for suffix in APPROVED_DOMAIN_SUFFIXES:
        if (
            result.endswith(suffix)
            and len(result)
            > len(suffix) + 2
        ):
            result = result[
                :-len(suffix)
            ]
            break

    return result


def _build_identity_aliases(
    company_name: str,
    linkedin_company_url: str | None,
) -> tuple[set[str], set[str]]:
    """
    Build domain aliases and text aliases.

    For Notion:
        domain aliases = {"notion"}
        text aliases = {"notion"}
    """
    company_words = _strip_legal_words(
        company_name
    )

    company_phrase = " ".join(
        company_words
    )

    compact_company_name = _compact(
        company_phrase
    )

    domain_aliases: set[str] = set()
    text_aliases: set[str] = set()

    if len(compact_company_name) >= 3:
        domain_aliases.add(
            compact_company_name
        )

    if company_phrase:
        text_aliases.add(
            company_phrase.lower()
        )

    normalized_full_name = normalize_text(
        company_name
    ).lower()

    if normalized_full_name:
        text_aliases.add(
            normalized_full_name
        )

    linkedin_slug = _linkedin_company_slug(
        linkedin_company_url
    )

    if linkedin_slug:
        stripped_slug = _strip_approved_affix(
            linkedin_slug
        )

        if (
            stripped_slug
            == compact_company_name
        ):
            domain_aliases.add(
                stripped_slug
            )

    return (
        domain_aliases,
        text_aliases,
    )


def _contains_exact_phrase(
    text: str | None,
    phrase: str,
) -> bool:
    """
    Check for a complete company-name phrase.

    This prevents:
        Notion -> Notioni
    from being treated as an exact name match.
    """
    normalized_text = " ".join(
        _words(text)
    )

    normalized_phrase = " ".join(
        _words(phrase)
    )

    if (
        not normalized_text
        or not normalized_phrase
    ):
        return False

    pattern = (
        rf"(?:^|\s)"
        rf"{re.escape(normalized_phrase)}"
        rf"(?:$|\s)"
    )

    return (
        re.search(
            pattern,
            normalized_text,
        )
        is not None
    )


def _contains_brand(
    text: str | None,
    aliases: set[str],
) -> bool:
    """Check whether text contains an exact company alias."""
    return any(
        _contains_exact_phrase(
            text,
            alias,
        )
        for alias in aliases
    )


def _classify_domain_match(
    domain_label: str,
    domain_aliases: set[str],
) -> str:
    """
    Classify a registered-domain label.

    Values:
        exact
        approved_affix
        lookalike
        unrelated
    """
    if domain_label in domain_aliases:
        return "exact"

    stripped_label = _strip_approved_affix(
        domain_label
    )

    if stripped_label in domain_aliases:
        return "approved_affix"

    similarity = max(
        (
            SequenceMatcher(
                None,
                domain_label,
                alias,
            ).ratio()
            for alias in domain_aliases
        ),
        default=0.0,
    )

    if similarity >= 0.84:
        return "lookalike"

    return "unrelated"


def _build_search_queries(
    company_name: str,
    linkedin_company_url: str | None,
) -> list[str]:
    """Create focused public-search queries."""
    queries = [
        f'"{company_name}" official website',
        f'"{company_name}" company homepage',
        f'"{company_name}" careers',
    ]

    linkedin_slug = _linkedin_company_slug(
        linkedin_company_url
    )

    if linkedin_slug:
        queries.append(
            f'"{company_name}" '
            f'"{linkedin_slug}"'
        )

    return queries


def _collect_candidates(
    company_name: str,
    linkedin_company_url: str | None,
    domain_aliases: set[str],
    steps: list[str],
    warnings: list[str],
) -> list[dict]:
    """
    Generate likely domains and collect DDGS search results.
    """
    candidates: list[dict] = []

    # Deterministic guesses are important because public search
    # results may be inconsistent.
    for alias in sorted(domain_aliases):
        for rank, tld in enumerate(
            GENERATED_TLDS
        ):
            candidates.append(
                {
                    "url": (
                        f"https://"
                        f"{alias}.{tld}/"
                    ),
                    "original_url": (
                        f"https://"
                        f"{alias}.{tld}/"
                    ),
                    "title": "",
                    "body": "",
                    "rank": rank,
                    "source": "generated",
                }
            )

    try:
        search_client = DDGS()
    except Exception as exc:
        warnings.append(
            "Could not initialize DDGS: "
            f"{exc}"
        )

        return candidates

    for query in _build_search_queries(
        company_name,
        linkedin_company_url,
    ):
        try:
            search_results = list(
                search_client.text(
                    query,
                    max_results=10,
                )
            )

            steps.append(
                f"Search completed: {query}"
            )

        except Exception as exc:
            warnings.append(
                f"Search failed for "
                f"{query}: {exc}"
            )
            continue

        for rank, result in enumerate(
            search_results
        ):
            raw_url = normalize_text(
                result.get("href")
                or result.get("url")
            )

            if not raw_url:
                continue

            try:
                root_url = (
                    _registered_root_url(
                        raw_url
                    )
                )
            except ValueError:
                continue

            if _is_blocked_url(
                root_url
            ):
                continue

            candidates.append(
                {
                    "url": root_url,
                    "original_url": raw_url,
                    "title": normalize_text(
                        result.get("title")
                    ),
                    "body": normalize_text(
                        result.get("body")
                        or result.get(
                            "snippet"
                        )
                    ),
                    "rank": rank,
                    "source": "ddgs",
                }
            )

    return candidates


def _candidate_search_score(
    candidate: dict,
    domain_aliases: set[str],
    text_aliases: set[str],
) -> int:
    """
    Score a candidate before opening the homepage.
    """
    parts = _domain_parts(
        candidate["url"]
    )

    domain_match = _classify_domain_match(
        parts["domain"],
        domain_aliases,
    )

    score = {
        "exact": 120,
        "approved_affix": 70,
        "lookalike": -100,
        "unrelated": -30,
    }[domain_match]

    score += PREFERRED_TLDS.get(
        parts["suffix"],
        0,
    )

    if (
        candidate.get("source")
        == "generated"
    ):
        score += 15

    if _contains_brand(
        candidate.get("title"),
        text_aliases,
    ):
        score += 35

    if _contains_brand(
        candidate.get("body"),
        text_aliases,
    ):
        score += 15

    combined_search_text = (
        f"{candidate.get('title', '')} "
        f"{candidate.get('body', '')}"
    ).lower()

    if "official" in combined_search_text:
        score += 5

    search_rank = int(
        candidate.get(
            "rank",
            0,
        )
    )

    score += max(
        0,
        10 - search_rank,
    )

    return score


def _requests_snapshot(
    url: str,
) -> dict:
    """Load a homepage with Requests."""
    final_url, soup = fetch_page(url)

    return {
        "final_url": final_url,
        "soup": soup,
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
        "method": "requests",
    }


def _playwright_snapshot(
    url: str,
) -> dict:
    """Render JavaScript-heavy homepages with Playwright."""
    try:
        from playwright.sync_api import (
            sync_playwright,
        )
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: "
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
                wait_until="domcontentloaded",
                timeout=45_000,
            )

            page.wait_for_timeout(
                1_500
            )

            soup = BeautifulSoup(
                page.content(),
                "lxml",
            )

            try:
                body_text = (
                    page.locator("body")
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
                "soup": soup,
                "title": normalize_text(
                    page.title()
                ),
                "text": normalize_text(
                    body_text
                ),
                "links": extract_links(
                    soup,
                    page.url,
                ),
                "method": "playwright",
            }

        finally:
            browser.close()


def _get_snapshot(
    url: str,
) -> dict:
    """Use Requests first and Playwright as a fallback."""
    try:
        return _requests_snapshot(url)

    except Exception as requests_error:
        try:
            return _playwright_snapshot(
                url
            )

        except Exception as browser_error:
            raise RuntimeError(
                f"Requests failed: "
                f"{requests_error}; "
                f"Playwright failed: "
                f"{browser_error}"
            ) from browser_error


def _extract_meta(
    soup: BeautifulSoup,
    *names: str,
) -> str:
    """Extract metadata by property or name."""
    for name in names:
        for attribute in (
            "property",
            "name",
        ):
            tag = soup.find(
                "meta",
                attrs={
                    attribute: name,
                },
            )

            if (
                tag
                and tag.get("content")
            ):
                return normalize_text(
                    tag.get("content")
                )

    return ""


def _validate_candidate(
    candidate: dict,
    domain_aliases: set[str],
    text_aliases: set[str],
) -> dict:
    """
    Validate a candidate as the official company homepage.
    """
    candidate_url = candidate["url"]

    if _is_blocked_url(
        candidate_url
    ):
        raise WebsiteValidationError(
            "blocked, hosted, directory or ATS domain"
        )

    page = _get_snapshot(
        candidate_url
    )

    final_root_url = (
        _registered_root_url(
            page["final_url"]
        )
    )

    if _is_blocked_url(
        final_root_url
    ):
        raise WebsiteValidationError(
            "redirected to a blocked or hosted domain"
        )

    parts = _domain_parts(
        final_root_url
    )

    domain_match = _classify_domain_match(
        parts["domain"],
        domain_aliases,
    )

    if domain_match == "lookalike":
        raise WebsiteValidationError(
            "rejected as a typo-like or "
            "lookalike domain"
        )

    if domain_match == "unrelated":
        raise WebsiteValidationError(
            "registered domain does not "
            "match the company identity"
        )

    soup = page["soup"]

    site_name = _extract_meta(
        soup,
        "og:site_name",
        "application-name",
    )

    og_title = _extract_meta(
        soup,
        "og:title",
    )

    h1_tag = soup.find("h1")

    h1_text = (
        normalize_text(
            h1_tag.get_text(
                " ",
                strip=True,
            )
        )
        if h1_tag
        else ""
    )

    title_brand = (
        _contains_brand(
            page["title"],
            text_aliases,
        )
        or _contains_brand(
            og_title,
            text_aliases,
        )
    )

    site_name_brand = _contains_brand(
        site_name,
        text_aliases,
    )

    h1_brand = _contains_brand(
        h1_text,
        text_aliases,
    )

    body_brand = _contains_brand(
        page["text"][:30_000],
        text_aliases,
    )

    strong_brand_signal = (
        title_brand
        or site_name_brand
        or h1_brand
    )

    if (
        not strong_brand_signal
        and not body_brand
    ):
        raise WebsiteValidationError(
            "homepage content does not "
            "confirm the company identity"
        )

    career_links = [
        link
        for link in page["links"]
        if any(
            term in (
                f"{link.get('text', '')} "
                f"{link.get('url', '')}"
            ).lower()
            for term in CAREER_TERMS
        )
    ]

    validation_score = 0
    reasons: list[str] = []

    if domain_match == "exact":
        validation_score += 60

        reasons.append(
            "registered domain exactly "
            "matches company identity"
        )

    elif domain_match == "approved_affix":
        validation_score += 42

        reasons.append(
            "registered domain uses an "
            "approved company-name variation"
        )

    tld_bonus = PREFERRED_TLDS.get(
        parts["suffix"],
        0,
    )

    validation_score += min(
        20,
        tld_bonus,
    )

    if parts["suffix"] == "com":
        reasons.append(
            "preferred .com corporate domain"
        )

    if site_name_brand:
        validation_score += 25

        reasons.append(
            "site-name metadata confirms company"
        )

    if title_brand:
        validation_score += 25

        reasons.append(
            "page title confirms company"
        )

    if h1_brand:
        validation_score += 15

        reasons.append(
            "homepage heading confirms company"
        )

    if body_brand:
        validation_score += 8

    if career_links:
        validation_score += 7

        reasons.append(
            "homepage includes careers navigation"
        )

    validation_score = max(
        0,
        min(
            100,
            validation_score,
        ),
    )

    if validation_score < 65:
        raise WebsiteValidationError(
            "identity validation score was "
            f"only {validation_score}/100"
        )

    return {
        "company_website_url": (
            final_root_url
        ),
        "validation_score": (
            validation_score
        ),
        "confidence_score": round(
            min(
                0.99,
                validation_score / 100,
            ),
            2,
        ),
        "reason": "; ".join(
            reasons
        ),
        "validation_method": (
            page["method"]
        ),
    }


def find_company_website(
    company_name: str,
    linkedin_company_url: str | None = None,
) -> dict:
    """
    Find and validate the official company website.

    Workflow:
        1. Generate probable official domains.
        2. Search the public web through DDGS.
        3. Convert results to registered domains.
        4. Reject hosted pages, directories and ATS websites.
        5. Validate company identity on each homepage.
        6. Return the highest-scoring validated website.
    """
    company_name = normalize_text(
        company_name
    )

    if not company_name:
        raise ValueError(
            "company_name is required"
        )

    steps: list[str] = [
        "Searching for the official "
        f"website of {company_name}"
    ]

    warnings: list[str] = []

    (
        domain_aliases,
        text_aliases,
    ) = _build_identity_aliases(
        company_name,
        linkedin_company_url,
    )

    if not domain_aliases:
        raise RuntimeError(
            "Could not create a domain identity "
            f"for {company_name}"
        )

    raw_candidates = _collect_candidates(
        company_name=company_name,
        linkedin_company_url=(
            linkedin_company_url
        ),
        domain_aliases=domain_aliases,
        steps=steps,
        warnings=warnings,
    )

    unique_candidates: dict[str, dict] = {}

    for candidate in raw_candidates:
        try:
            root_url = (
                _registered_root_url(
                    candidate["url"]
                )
            )
        except ValueError:
            continue

        if _is_blocked_url(
            root_url
        ):
            continue

        normalized_candidate = {
            **candidate,
            "url": root_url,
        }

        existing = unique_candidates.get(
            root_url
        )

        if existing is None:
            unique_candidates[
                root_url
            ] = normalized_candidate
            continue

        # Prefer DDGS metadata over a generated guess.
        if (
            existing.get("source")
            == "generated"
            and normalized_candidate.get(
                "source"
            )
            == "ddgs"
        ):
            unique_candidates[
                root_url
            ] = normalized_candidate

    ranked_candidates: list[dict] = []

    for candidate in unique_candidates.values():
        candidate_score = (
            _candidate_search_score(
                candidate,
                domain_aliases,
                text_aliases,
            )
        )

        ranked_candidates.append(
            {
                **candidate,
                "search_score": (
                    candidate_score
                ),
            }
        )

    ranked_candidates.sort(
        key=lambda item: (
            item["search_score"],
            PREFERRED_TLDS.get(
                _domain_parts(
                    item["url"]
                )["suffix"],
                0,
            ),
        ),
        reverse=True,
    )

    steps.append(
        f"Generated "
        f"{len(ranked_candidates)} "
        "website candidates"
    )

    validated_candidates: list[dict] = []
    validation_errors: list[str] = []

    for candidate in ranked_candidates[:20]:
        try:
            validated = _validate_candidate(
                candidate=candidate,
                domain_aliases=(
                    domain_aliases
                ),
                text_aliases=(
                    text_aliases
                ),
            )

            validated_candidates.append(
                {
                    **validated,
                    "search_score": (
                        candidate[
                            "search_score"
                        ]
                    ),
                    "source": candidate.get(
                        "source"
                    ),
                }
            )

        except Exception as exc:
            validation_errors.append(
                f"Rejected "
                f"{candidate['url']}: "
                f"{exc}"
            )

    if not validated_candidates:
        error_message = (
            "The official company website "
            "could not be validated."
        )

        if validation_errors:
            error_message += (
                " Examples: "
                + " ".join(
                    validation_errors[:8]
                )
            )

        raise RuntimeError(
            error_message
        )

    # Do not return the first acceptable candidate.
    # Compare all validated candidates and return the strongest one.
    best_candidate = max(
        validated_candidates,
        key=lambda item: (
            item["validation_score"],
            item["search_score"],
            PREFERRED_TLDS.get(
                _domain_parts(
                    item[
                        "company_website_url"
                    ]
                )["suffix"],
                0,
            ),
        ),
    )

    steps.append(
        "Validated official company website: "
        f"{best_candidate['company_website_url']}"
    )

    return {
        "company_name": company_name,
        "company_website_url": (
            best_candidate[
                "company_website_url"
            ]
        ),
        "confidence_score": (
            best_candidate[
                "confidence_score"
            ]
        ),
        "search_score": (
            best_candidate[
                "search_score"
            ]
        ),
        "validation_score": (
            best_candidate[
                "validation_score"
            ]
        ),
        "reason": (
            best_candidate[
                "reason"
            ]
        ),
        "validation_method": (
            best_candidate[
                "validation_method"
            ]
        ),
        "candidates_checked": (
            len(validated_candidates)
            + len(validation_errors)
        ),
        "steps": steps,
        "warnings": warnings,
    }