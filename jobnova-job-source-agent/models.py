from typing import Optional

from pydantic import BaseModel, Field


class JobSourceRequest(BaseModel):
    linkedin_job_url: Optional[str] = None
    company_name: Optional[str] = None
    company_website_url: Optional[str] = None


class LinkCandidate(BaseModel):
    text: str
    url: str
    score: int = 0
    reason: Optional[str] = None


class JobSourceResult(BaseModel):
    company_name: str = "Not identified"
    company_website_url: Optional[str] = None
    career_page_url: Optional[str] = None
    open_position_title: Optional[str] = None
    open_position_url: Optional[str] = None

    source_job_url: Optional[str] = None
    ats_platform: Optional[str] = None

    status: str = "pending"
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    steps: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)