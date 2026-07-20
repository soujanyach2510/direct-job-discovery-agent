from __future__ import annotations

import json
import time

import streamlit as st

from pipeline import run_linkedin_pipeline


st.set_page_config(
    page_title="Jobnova AI Job Source Agent",
    page_icon="🔎",
    layout="wide",
)


def initialize_session_state() -> None:
    """Initialize values that survive Streamlit reruns."""
    if "result" not in st.session_state:
        st.session_state.result = None

    if "live_steps" not in st.session_state:
        st.session_state.live_steps = []

    if "elapsed_seconds" not in st.session_state:
        st.session_state.elapsed_seconds = None


def clean_display_warnings(
    warnings: list[str],
    result,
) -> list[str]:
    """Remove warnings that became irrelevant after later stages succeeded."""
    cleaned: list[str] = []

    for warning in warnings:
        warning_lower = warning.lower()

        obsolete_website_warning = (
            "official company website was not available" in warning_lower
            and result.company_website_url
        )

        if obsolete_website_warning:
            continue

        if warning not in cleaned:
            cleaned.append(warning)

    return cleaned


def render_header() -> None:
    """Render the application heading and explanation."""
    st.title("🔎 Jobnova AI Job Source Agent")

    st.markdown(
        """
        Start with a public LinkedIn job posting and discover a direct hiring
        path through the company's official careers website.

        **Workflow**

        `LinkedIn Job → Company → Official Website → Careers Page → Direct Job`

        No LinkedIn login, credentials, paid API key, or stored browser session
        is required.
        """
    )


def render_metrics(result) -> None:
    """Display summary metrics."""
    status_column, confidence_column, ats_column = st.columns(3)

    with status_column:
        st.metric(
            "Status",
            result.status.title(),
        )

    with confidence_column:
        st.metric(
            "Confidence",
            f"{result.confidence_score:.0%}",
        )

    with ats_column:
        st.metric(
            "ATS Platform",
            result.ats_platform or "Unknown",
        )


def render_source_information(result) -> None:
    """Display the LinkedIn hiring signal and identified company."""
    st.subheader("LinkedIn Hiring Signal")

    source_column, company_column = st.columns(2)

    with source_column:
        st.markdown("**Source job URL**")

        st.code(
            result.source_job_url or "Not available",
            language=None,
        )

        if result.source_job_url:
            st.link_button(
                "Open LinkedIn Job",
                result.source_job_url,
                use_container_width=True,
            )

    with company_column:
        st.markdown("**Company identified**")
        st.info(result.company_name)


def render_discovery_result(result) -> None:
    """Display the official website, careers page, and selected opening."""
    st.subheader("Direct Job Discovery")

    website_column, career_column = st.columns(2)

    with website_column:
        st.markdown("### Official Company Website")

        st.code(
            result.company_website_url or "Not found",
            language=None,
        )

        if result.company_website_url:
            st.link_button(
                "Open Company Website",
                result.company_website_url,
                use_container_width=True,
            )

    with career_column:
        st.markdown("### Careers Page")

        st.code(
            result.career_page_url or "Not found",
            language=None,
        )

        if result.career_page_url:
            st.link_button(
                "Open Careers Page",
                result.career_page_url,
                use_container_width=True,
            )

    st.markdown("### Selected Direct Opening")

    st.info(
        result.open_position_title
        or "Position title was not identified."
    )

    st.code(
        result.open_position_url or "Not found",
        language=None,
    )

    if result.open_position_url:
        st.link_button(
            "Open Direct Job Posting",
            result.open_position_url,
            type="primary",
            use_container_width=True,
        )


def render_execution_trace(result) -> None:
    """Display the agent navigation and validation steps."""
    with st.expander(
        "Agent Execution Trace",
        expanded=True,
    ):
        previous_step = None
        display_number = 1

        for step in result.steps:
            if step == previous_step:
                continue

            st.markdown(
                f"**{display_number}.** {step}"
            )

            previous_step = step
            display_number += 1


def render_warnings(result) -> None:
    """Display only warnings that are still relevant."""
    warnings = clean_display_warnings(
        result.warnings,
        result,
    )

    if not warnings:
        return

    with st.expander(
        "Warnings",
        expanded=False,
    ):
        for warning in warnings:
            st.warning(warning)


def render_json_output(result) -> None:
    """Display and allow downloading the structured output."""
    payload = result.model_dump()

    payload["warnings"] = clean_display_warnings(
        payload.get("warnings", []),
        result,
    )

    with st.expander(
        "Structured JSON Output",
        expanded=False,
    ):
        st.json(payload)

    st.download_button(
        "Download Result as JSON",
        data=json.dumps(
            payload,
            indent=2,
        ),
        file_name="jobnova_job_source_result.json",
        mime="application/json",
        use_container_width=True,
    )


initialize_session_state()
render_header()

st.divider()

with st.form("linkedin_job_form"):
    st.subheader("LinkedIn Job Input")

    linkedin_job_url = st.text_input(
        "LinkedIn Job URL",
        placeholder=(
            "https://www.linkedin.com/jobs/view/"
            "software-engineer-early-career-ai-at-notion-4437472369/"
        ),
        help=(
            "Paste a public LinkedIn job-posting URL containing "
            "'linkedin.com/jobs/view/'."
        ),
    )

    submitted = st.form_submit_button(
        "Find Direct Company Job",
        type="primary",
        use_container_width=True,
    )


if submitted:
    cleaned_linkedin_url = linkedin_job_url.strip()

    if not cleaned_linkedin_url:
        st.error(
            "Enter a LinkedIn job URL."
        )

    elif (
        "linkedin.com/jobs/view/"
        not in cleaned_linkedin_url.lower()
    ):
        st.error(
            "Enter a valid LinkedIn job-posting URL containing "
            "'linkedin.com/jobs/view/'."
        )

    else:
        st.session_state.live_steps = []
        st.session_state.result = None
        st.session_state.elapsed_seconds = None

        progress_placeholder = st.empty()
        status_placeholder = st.empty()

        def progress_callback(message: str) -> None:
            """Show the latest pipeline actions."""
            if (
                st.session_state.live_steps
                and st.session_state.live_steps[-1] == message
            ):
                return

            st.session_state.live_steps.append(
                message
            )

            recent_steps = (
                st.session_state.live_steps[-6:]
            )

            progress_placeholder.markdown(
                "\n".join(
                    f"- {step}"
                    for step in recent_steps
                )
            )

        status_placeholder.info(
            "Starting LinkedIn job-source discovery..."
        )

        start_time = time.time()

        with st.spinner(
            "The agent is discovering the official hiring path..."
        ):
            result = run_linkedin_pipeline(
                linkedin_job_url=cleaned_linkedin_url,
                progress_callback=progress_callback,
            )

        elapsed_seconds = (
            time.time() - start_time
        )

        st.session_state.result = result
        st.session_state.elapsed_seconds = (
            elapsed_seconds
        )

        progress_placeholder.empty()

        if result.status == "success":
            status_placeholder.success(
                f"Discovery completed in "
                f"{elapsed_seconds:.1f} seconds."
            )
        else:
            status_placeholder.error(
                f"Discovery failed after "
                f"{elapsed_seconds:.1f} seconds."
            )


if st.session_state.result is not None:
    st.divider()

    current_result = (
        st.session_state.result
    )

    if current_result.status == "success":
        st.success(
            "A direct company job source was "
            "discovered successfully."
        )

        render_metrics(
            current_result
        )

        render_source_information(
            current_result
        )

        render_discovery_result(
            current_result
        )

        render_execution_trace(
            current_result
        )

        render_warnings(
            current_result
        )

        render_json_output(
            current_result
        )

    else:
        st.error(
            "The agent could not complete "
            "the full discovery."
        )

        render_execution_trace(
            current_result
        )

        render_warnings(
            current_result
        )

        render_json_output(
            current_result
        )


st.divider()

st.caption(
    "Built with Python, Requests, BeautifulSoup, DDGS, "
    "Playwright, Pydantic, and deterministic web-agent logic."
)