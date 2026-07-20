# Jobnova AI Job Source Agent


The application accepts a public LinkedIn job-listing URL, identifies the company and job title, discovers the company’s official website and careers page, and returns the exact or closest matching direct job-opening URL from the company’s careers platform.

---

## Project Overview

LinkedIn is commonly used as a hiring signal, but the actual job opening may be hosted on a company website, an Applicant Tracking System, or a custom careers platform.

This project creates a direct path from a LinkedIn job listing to the corresponding official company job opening.

The agent performs the following workflow:

1. Accepts a public LinkedIn job-listing URL.
2. Extracts the job title and company name.
3. Identifies the company’s official website.
4. Validates the website to avoid incorrect or lookalike domains.
5. Discovers the company’s careers page.
6. Detects the careers platform or Applicant Tracking System.
7. Retrieves available job openings.
8. Compares the LinkedIn title with official company openings.
9. Returns the exact or closest matching direct job URL.
10. Displays the result through a Streamlit interface and structured JSON output.

---

## Application Workflow

```text
LinkedIn Job URL
        ↓
Public LinkedIn Metadata Extraction
        ↓
Company Name and Job Title
        ↓
Official Company Website Discovery
        ↓
Domain and Website Identity Validation
        ↓
Careers Page Discovery
        ↓
ATS or Company-Hosted Job Discovery
        ↓
Job Title Matching and Role Compatibility
        ↓
Validated Direct Job Opening
        ↓
Streamlit Interface and JSON Output
```

---

## Key Features

### Public LinkedIn Metadata Extraction

The agent extracts publicly available information from a LinkedIn job-listing page without requiring a LinkedIn login.

The extracted information includes:

- Job title
- Company name
- LinkedIn company URL
- Company website URL when publicly available
- Source LinkedIn job URL

The application does not store LinkedIn credentials or attempt to bypass authentication controls.

### Official Company Website Discovery

LinkedIn does not always expose the company website. When the website is unavailable, the agent searches the public web for possible official company domains.

Website candidates are evaluated using:

- Registered domain matching
- Company-name matching
- Page title
- Open Graph metadata
- Site-name metadata
- Homepage headings
- Careers navigation links
- Search-result relevance
- Preferred corporate domain suffixes

The agent rejects:

- Lookalike or typo domains
- Social media profiles
- Job aggregators
- Company directories
- Applicant Tracking System domains presented as company websites
- User-hosted pages such as `notion.site`
- Unrelated domains with similar names

### Careers Page Discovery

After validating the company website, the agent searches the homepage for careers-related navigation links.

Common careers paths include:

```text
/careers
/jobs
/career
/open-positions
/openings
/join-us
/join-our-team
```

Each careers-page candidate is scored and validated before it is selected.

### ATS Detection

The agent identifies several common Applicant Tracking Systems, including:

- Ashby
- Greenhouse
- Lever
- Workday
- SmartRecruiters
- iCIMS
- Jobvite
- Recruitee
- Teamtailor
- Company-hosted careers websites

### Ashby Integration

For Ashby-hosted job boards, the agent uses the public Ashby job-posting endpoint to retrieve all currently listed positions.

The returned titles and direct job URLs are compared against the LinkedIn source title.

### Greenhouse Integration

For Greenhouse-hosted job boards, the agent uses the Greenhouse Job Board API to retrieve published job openings.

The agent detects the company’s Greenhouse board token and retrieves the available job titles and direct URLs.

### Company-Hosted Careers Support

Some companies host job listings directly on their own careers websites.

For these websites, the agent can:

- Follow job-listing pages
- Crawl multiple pagination pages
- Discover direct job URLs
- Validate individual job pages
- Extract titles from HTML
- Extract titles from structured `JobPosting` data
- Compare job titles with the LinkedIn source role

### Exact and Closest Job Matching

The agent does not simply return the first available opening.

It compares the LinkedIn job title with official company openings using:

- Exact title comparison
- Token overlap
- Sequence similarity
- Job-family compatibility
- Role-specific keyword matching

Supported role families include:

- Engineering
- Sales
- Product
- Design
- Marketing
- Operations

The system intentionally refuses to return an unrelated role.

Example:

```text
LinkedIn source role:
Software Engineer, Early Career (AI)

Accepted:
Software Engineer, Early Career (AI)

Rejected:
Governance, Risk, and Compliance Intern
```

### Requests and Playwright Fallback

The application uses a layered web-navigation approach.

- `requests` and BeautifulSoup are used first for fast static-page retrieval.
- Playwright is used when a website requires JavaScript rendering.
- Public ATS endpoints are used when structured job data is available.
- Public web search is used as a discovery fallback.

### Streamlit Interface

The Streamlit interface displays:

- Discovery status
- Confidence score
- ATS platform
- LinkedIn source information
- Company name
- Official company website
- Careers page
- Matching job title
- Direct job URL
- Agent execution trace
- Warnings
- Downloadable JSON output

---

## Technology Stack

- Python
- Streamlit
- Requests
- BeautifulSoup
- Playwright
- Pydantic
- DDGS
- tldextract
- lxml

The project uses a deterministic web-agent pipeline rather than an LLM orchestration framework.

LangChain, LangGraph, and CrewAI were not required because the workflow depends primarily on reliable web navigation, URL validation, ATS detection, structured job retrieval, and deterministic ranking.

---

## Project Structure

```text
jobnova-job-source-agent/
├── app.py
├── pipeline.py
├── linkedin_source.py
├── company_website_finder.py
├── career_finder.py
├── job_finder.py
├── models.py
├── utils.py
├── requirements.txt
├── README.md
└── .gitignore
```

### File Responsibilities

| File | Responsibility |
|---|---|
| `app.py` | Streamlit user interface and result presentation |
| `pipeline.py` | End-to-end workflow orchestration |
| `linkedin_source.py` | Public LinkedIn metadata extraction |
| `company_website_finder.py` | Official company website discovery and validation |
| `career_finder.py` | Careers-page discovery and ATS detection |
| `job_finder.py` | Job retrieval, pagination, title matching, and direct-job validation |
| `models.py` | Pydantic request and response models |
| `utils.py` | Shared URL, HTML, domain, and text utilities |

---

## Installation

### 1. Clone the Repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd jobnova-job-source-agent
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

Activate the environment on macOS or Linux:

```bash
source .venv/bin/activate
```

Activate the environment on Windows:

```bash
.venv\Scripts\activate
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Install Playwright Chromium

```bash
python -m playwright install chromium
```

---

## Requirements

The project uses the following Python packages:

```text
streamlit
requests
beautifulsoup4
lxml
pydantic
playwright
ddgs
tenacity
tldextract
```

---

## Running the Application

Start the Streamlit application:

```bash
python -m streamlit run app.py
```

The application normally opens at:

```text
http://localhost:8501
```

Paste a public LinkedIn job URL into the input field and select:

```text
Find Direct Company Job
```

---

## Example Input

```text
https://www.linkedin.com/jobs/view/software-engineer-early-career-ai-at-notion-4437472369/
```

---

## Example Output

```json
{
  "company_name": "Notion",
  "company_website_url": "https://www.notion.com/",
  "career_page_url": "https://www.notion.com/careers",
  "open_position_title": "Software Engineer, Early Career (AI)",
  "open_position_url": "https://jobs.ashbyhq.com/notion/85947779-6b87-466a-98bc-30a640448c28",
  "source_job_url": "https://www.linkedin.com/jobs/view/software-engineer-early-career-ai-at-notion-4437472369/",
  "ats_platform": "Ashby",
  "status": "success",
  "confidence_score": 0.97
}
```

---

## Tested Scenarios

The application was tested across multiple careers-platform formats.

| Company | Careers Format | Platform | Result |
|---|---|---|---|
| Notion | Company careers page connected to ATS | Ashby | Passed with exact title match |
| Cloudflare | Company careers page connected to ATS | Greenhouse | Passed with exact title match |
| Canva | Company-hosted careers site with pagination | Company-hosted | Passed with exact title match |

### Notion Test

```text
LinkedIn job title:
Software Engineer, Early Career (AI)

Official website:
https://www.notion.com/

Careers page:
https://www.notion.com/careers

Direct job:
https://jobs.ashbyhq.com/notion/85947779-6b87-466a-98bc-30a640448c28

ATS:
Ashby

Title match:
100%
```

### Cloudflare Test

```text
LinkedIn job title:
Threat Intelligence Software Engineer, Cloudforce One

Official website:
https://www.cloudflare.com/

Careers page:
https://www.cloudflare.com/careers/

Direct job:
https://boards.greenhouse.io/cloudflare/jobs/7309174?gh_jid=7309174

ATS:
Greenhouse

Title match:
100%
```

### Canva Test

```text
LinkedIn job title:
Staff Software Engineer - Video Templates - (Bay area only)

Official website:
https://www.canva.com/

Careers page:
https://www.lifeatcanva.com/en

Direct job:
https://www.lifeatcanva.com/en/jobs/6000000000935055/staff-software-engineer-video-templates-bay-area-only/

Platform:
Company-hosted careers website

Title match:
100%
```

---

## Design Decisions

### Deterministic Web-Agent Architecture

The application uses a deterministic web-agent workflow rather than an LLM framework.

This approach was selected because:

- URL validation should be predictable.
- ATS systems provide structured public data.
- Deterministic matching is easier to test.
- The system does not require paid API credentials.
- The execution trace is transparent.
- Browser automation is only used when necessary.
- Incorrect results can be rejected using explicit rules.

An LLM could be added later as a fallback for unusual website structures or ambiguous page interpretation.

### Requests-First Strategy

Requests is used before Playwright because it is faster and uses fewer resources.

Playwright is used when:

- JavaScript is required
- Static HTML does not expose job links
- Content appears only after browser rendering
- Additional scrolling is necessary

### Strict Domain Validation

The website finder validates registered domains and company identity.

For example, when searching for Notion, the agent correctly selects:

```text
https://notion.com/
```

and rejects incorrect or hosted alternatives such as:

```text
https://notioni.com/
https://notion.notion.site/
```

### Strict Job Matching

The agent checks job-family compatibility and title similarity before returning a direct opening.

When no sufficiently related role is available, the system returns a failed status rather than presenting an unrelated position.

### Public Access Only

The application does not:

- Log in to LinkedIn
- Store LinkedIn credentials
- Store browser profiles
- Bypass authentication
- Bypass CAPTCHAs
- Circumvent access controls

Only publicly accessible metadata and webpages are used.

---

## Error Handling

The application handles situations such as:

- Invalid LinkedIn URL
- Expired LinkedIn listing
- LinkedIn authentication wall
- Missing job title
- Missing company name
- Company website not found
- Lookalike company domain
- Careers page not found
- No related job opening found
- Request timeout
- HTTP error
- Playwright failure
- ATS endpoint failure
- Pagination failure
- JavaScript-only webpage

When the agent cannot find a sufficiently related opening, it returns a failed result with an explanation in the execution trace.

---

## Known Limitations

- LinkedIn may change its public HTML structure.
- Some LinkedIn listings may require authentication.
- LinkedIn job postings may expire.
- Direct company openings may expire or be removed.
- Public search results may vary by time or region.
- Some ATS systems may require additional platform-specific integrations.
- Highly customized infinite-scroll pages may require additional Playwright logic.
- Workday and similar JavaScript-heavy ATS platforms may require dedicated adapters.
- Common company names may require stronger identity validation.
- The current title matcher uses deterministic similarity rather than semantic embeddings.
- Job location is not currently included in the matching score.
- Employment type is not currently included in the matching score.
- The system returns one best matching opening rather than multiple results.
- The application does not submit job applications.

---

## Future Improvements

Possible future enhancements include:

- Workday-specific job discovery
- Lever job-posting integration
- SmartRecruiters integration
- Location-aware job matching
- Employment-type matching
- Semantic title matching with embeddings
- LLM fallback for ambiguous websites
- Parallel website validation
- Response caching
- Automated regression tests
- Docker packaging
- Cloud deployment
- Structured application logging
- Performance monitoring
- Configurable matching thresholds
- Multiple matching-job results
- Scheduled hiring-signal monitoring

---

## Security and Responsible Use

This project is designed only for public job discovery.

The application does not collect or store:

- LinkedIn usernames
- LinkedIn passwords
- Applicant personal information
- Browser session data
- Company credentials
- Payment information
- Resume information

The system respects authentication boundaries and does not attempt to bypass human verification or access restrictions.

---


## Author

**Soujanya Pasumarthi**

