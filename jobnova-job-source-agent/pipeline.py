from __future__ import annotations

from typing import Callable, Optional

from career_finder import find_career_page
from company_website_finder import find_company_website
from job_finder import find_open_position
from linkedin_source import extract_linkedin_source
from models import JobSourceResult
from utils import get_domain, normalize_text, normalize_url


ProgressCallback = Optional[Callable[[str], None]]


def _report_step(
    message: str,
    steps: list[str],
    callback: ProgressCallback = None,
) -> None:
    """
    Add a workflow step and optionally send it to the UI.
    Duplicate consecutive steps are ignored.
    """
    cleaned_message = normalize_text(message)

    if not cleaned_message:
        return

    if steps and steps[-1] == cleaned_message:
        return

    steps.append(cleaned_message)

    if callback:
        callback(cleaned_message)


def _append_stage_steps(
    stage_result: dict,
    steps: list[str],
    warnings: list[str],
    callback: ProgressCallback = None,
) -> None:
    """
    Merge steps and warnings returned by one pipeline stage.
    """
    for step in stage_result.get("steps", []):
        _report_step(
            message=str(step),
            steps=steps,
            callback=callback,
        )

    for warning in stage_result.get("warnings", []):
        cleaned_warning = normalize_text(
            str(warning)
        )

        if (
            cleaned_warning
            and cleaned_warning not in warnings
        ):
            warnings.append(cleaned_warning)


def _remove_resolved_website_warning(
    warnings: list[str],
    company_website_url: str | None,
) -> list[str]:
    """
    Remove the LinkedIn website warning after the website
    is successfully discovered through the search fallback.
    """
    if not company_website_url:
        return warnings

    cleaned: list[str] = []

    for warning in warnings:
        warning_lower = warning.lower()

        if (
            "official company website was not available"
            in warning_lower
        ):
            continue

        if warning not in cleaned:
            cleaned.append(warning)

    return cleaned


def _average_confidence(
    values: list[float | None],
) -> float:
    """
    Calculate an average confidence score between 0 and 1.
    """
    valid_values: list[float] = []

    for value in values:
        if value is None:
            continue

        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            continue

        valid_values.append(
            max(
                0.0,
                min(
                    1.0,
                    numeric_value,
                ),
            )
        )

    if not valid_values:
        return 0.0

    return round(
        sum(valid_values)
        / len(valid_values),
        2,
    )


def infer_company_name(
    company_website_url: str,
) -> str:
    """
    Infer a basic company name from the website domain.

    Example:
        https://www.cloudflare.com
        -> Cloudflare
    """
    domain = get_domain(
        company_website_url
    )

    company_part = domain.split(".")[0]

    cleaned = (
        company_part
        .replace("-", " ")
        .replace("_", " ")
        .strip()
    )

    return (
        cleaned.title()
        or "Not identified"
    )


def run_company_pipeline(
    company_website_url: str,
    company_name: str | None = None,
    source_job_url: str | None = None,
    progress_callback: ProgressCallback = None,
) -> JobSourceResult:
    """
    Run the company website workflow.

    Company website
    -> Careers page
    -> One validated direct opening
    """
    steps: list[str] = []
    warnings: list[str] = []

    resolved_company_name = (
        normalize_text(company_name)
        or "Not identified"
    )

    normalized_company_url: str | None = None

    try:
        normalized_company_url = normalize_url(
            company_website_url
        )

        if resolved_company_name == "Not identified":
            resolved_company_name = infer_company_name(
                normalized_company_url
            )

            warnings.append(
                "Company name was inferred from the website domain."
            )

        _report_step(
            message=(
                f"Starting company discovery for "
                f"{resolved_company_name}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        _report_step(
            message=(
                f"Company website: "
                f"{normalized_company_url}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        career_result = find_career_page(
            normalized_company_url
        )

        _append_stage_steps(
            stage_result=career_result,
            steps=steps,
            warnings=warnings,
            callback=progress_callback,
        )

        career_page_url = career_result[
            "career_page_url"
        ]

        _report_step(
            message=(
                f"Careers page selected: "
                f"{career_page_url}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        job_result = find_open_position(
            career_page_url=career_page_url,
            target_job_title=None,
        )

        _append_stage_steps(
            stage_result=job_result,
            steps=steps,
            warnings=warnings,
            callback=progress_callback,
        )

        ats_platform = (
            job_result.get("ats_platform")
            or career_result.get("ats_platform")
            or "Company-hosted or unknown"
        )

        combined_confidence = _average_confidence(
            [
                career_result.get(
                    "confidence_score"
                ),
                job_result.get(
                    "confidence_score"
                ),
            ]
        )

        _report_step(
            message=(
                "Company pipeline completed successfully"
            ),
            steps=steps,
            callback=progress_callback,
        )

        return JobSourceResult(
            company_name=resolved_company_name,
            company_website_url=(
                career_result.get(
                    "company_website_url"
                )
                or normalized_company_url
            ),
            career_page_url=career_page_url,
            open_position_title=job_result.get(
                "open_position_title"
            ),
            open_position_url=job_result.get(
                "open_position_url"
            ),
            source_job_url=source_job_url,
            ats_platform=ats_platform,
            status="success",
            confidence_score=combined_confidence,
            steps=steps,
            warnings=warnings,
        )

    except Exception as exc:
        error_message = (
            f"Company pipeline failed: "
            f"{type(exc).__name__}: {exc}"
        )

        _report_step(
            message=error_message,
            steps=steps,
            callback=progress_callback,
        )

        error_text = normalize_text(
            str(exc)
        )

        if (
            error_text
            and error_text not in warnings
        ):
            warnings.append(error_text)

        return JobSourceResult(
            company_name=resolved_company_name,
            company_website_url=(
                normalized_company_url
                or company_website_url
                or None
            ),
            source_job_url=source_job_url,
            status="failed",
            confidence_score=0.0,
            steps=steps,
            warnings=warnings,
        )


def run_linkedin_pipeline(
    linkedin_job_url: str,
    progress_callback: ProgressCallback = None,
) -> JobSourceResult:
    """
    Run the complete LinkedIn-to-direct-job workflow.

    LinkedIn job URL
    -> Public LinkedIn metadata
    -> Company name
    -> Official company website
    -> Careers page
    -> Closest matching direct opening
    """
    steps: list[str] = []
    warnings: list[str] = []

    company_name: str | None = None
    company_website_url: str | None = None
    source_job_title: str | None = None
    normalized_linkedin_url: str | None = None

    try:
        normalized_linkedin_url = normalize_url(
            linkedin_job_url
        )

        _report_step(
            message=(
                "Starting LinkedIn job-source discovery"
            ),
            steps=steps,
            callback=progress_callback,
        )

        _report_step(
            message=(
                f"Source job URL: "
                f"{normalized_linkedin_url}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        # Stage 1:
        # Read publicly available LinkedIn metadata.
        linkedin_result = extract_linkedin_source(
            normalized_linkedin_url
        )

        _append_stage_steps(
            stage_result=linkedin_result,
            steps=steps,
            warnings=warnings,
            callback=progress_callback,
        )

        company_name = (
            normalize_text(
                linkedin_result.get(
                    "company_name"
                )
            )
            or None
        )

        source_job_title = (
            normalize_text(
                linkedin_result.get(
                    "job_title"
                )
            )
            or None
        )

        linkedin_company_url = (
            linkedin_result.get(
                "linkedin_company_url"
            )
        )

        company_website_url = (
            linkedin_result.get(
                "company_website_url"
            )
        )

        if not company_name:
            raise RuntimeError(
                "The company name could not be extracted "
                "from the public LinkedIn job page."
            )

        if not source_job_title:
            raise RuntimeError(
                "The LinkedIn job title could not be extracted "
                "from the public LinkedIn job page."
            )

        _report_step(
            message=(
                f"LinkedIn hiring signal identified: "
                f"{source_job_title} at {company_name}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        # Stage 2:
        # Find the official company website.
        website_confidence = 0.0

        if company_website_url:
            company_website_url = normalize_url(
                company_website_url
            )

            website_confidence = 0.90

            _report_step(
                message=(
                    "Official company website was available "
                    f"in LinkedIn metadata: "
                    f"{company_website_url}"
                ),
                steps=steps,
                callback=progress_callback,
            )

        else:
            website_result = find_company_website(
                company_name=company_name,
                linkedin_company_url=(
                    linkedin_company_url
                ),
            )

            _append_stage_steps(
                stage_result=website_result,
                steps=steps,
                warnings=warnings,
                callback=progress_callback,
            )

            company_website_url = (
                website_result[
                    "company_website_url"
                ]
            )

            website_confidence = float(
                website_result.get(
                    "confidence_score",
                    0.0,
                )
            )

        company_website_url = normalize_url(
            company_website_url
        )

        warnings = (
            _remove_resolved_website_warning(
                warnings=warnings,
                company_website_url=(
                    company_website_url
                ),
            )
        )

        _report_step(
            message=(
                "Official company website selected: "
                f"{company_website_url}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        # Stage 3:
        # Discover the careers page.
        career_result = find_career_page(
            company_website_url
        )

        _append_stage_steps(
            stage_result=career_result,
            steps=steps,
            warnings=warnings,
            callback=progress_callback,
        )

        career_page_url = career_result[
            "career_page_url"
        ]

        _report_step(
            message=(
                f"Careers page selected: "
                f"{career_page_url}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        # Stage 4:
        # Pass the LinkedIn source title into the job matcher.
        _report_step(
            message=(
                "Matching company openings against "
                f"LinkedIn title: {source_job_title}"
            ),
            steps=steps,
            callback=progress_callback,
        )

        job_result = find_open_position(
            career_page_url=career_page_url,
            target_job_title=source_job_title,
        )

        _append_stage_steps(
            stage_result=job_result,
            steps=steps,
            warnings=warnings,
            callback=progress_callback,
        )

        ats_platform = (
            job_result.get("ats_platform")
            or career_result.get("ats_platform")
            or "Company-hosted or unknown"
        )

        linkedin_confidence = 0.90

        combined_confidence = _average_confidence(
            [
                linkedin_confidence,
                website_confidence,
                career_result.get(
                    "confidence_score"
                ),
                job_result.get(
                    "confidence_score"
                ),
            ]
        )

        _report_step(
            message=(
                "LinkedIn-to-direct-job pipeline "
                "completed successfully"
            ),
            steps=steps,
            callback=progress_callback,
        )

        return JobSourceResult(
            company_name=company_name,
            company_website_url=(
                career_result.get(
                    "company_website_url"
                )
                or company_website_url
            ),
            career_page_url=career_page_url,
            open_position_title=job_result.get(
                "open_position_title"
            ),
            open_position_url=job_result.get(
                "open_position_url"
            ),
            source_job_url=normalized_linkedin_url,
            ats_platform=ats_platform,
            status="success",
            confidence_score=combined_confidence,
            steps=steps,
            warnings=warnings,
        )

    except Exception as exc:
        error_message = (
            f"LinkedIn pipeline failed: "
            f"{type(exc).__name__}: {exc}"
        )

        _report_step(
            message=error_message,
            steps=steps,
            callback=progress_callback,
        )

        error_text = normalize_text(
            str(exc)
        )

        if (
            error_text
            and error_text not in warnings
        ):
            warnings.append(error_text)

        return JobSourceResult(
            company_name=(
                company_name
                or "Not identified"
            ),
            company_website_url=(
                company_website_url
            ),
            source_job_url=(
                normalized_linkedin_url
                or linkedin_job_url
                or None
            ),
            status="failed",
            confidence_score=0.0,
            steps=steps,
            warnings=warnings,
        )