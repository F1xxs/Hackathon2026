from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Severity = Literal["insignificant", "minor", "moderate", "serious", "critical"]
SEVERITIES = ["critical", "serious", "moderate", "minor", "insignificant"]


class MaterialIssue(BaseModel):
    severity: Severity
    quote: str = Field(min_length=1, max_length=2000)
    explanation: str = Field(min_length=1, max_length=3000)
    replacement: str = Field(min_length=1, max_length=2000)
    correction: str = Field(min_length=1, max_length=3000)
    certainty: Literal["likely_error", "needs_verification"]


class MaterialReviewReply(BaseModel):
    analysis: str = Field(min_length=1, max_length=4000)
    issues: list[MaterialIssue] = Field(max_length=30)


class ReviewSection(MaterialReviewReply):
    verification_warning: str | None = None
    ordinal: int
    page: int | None


class AppliedCorrection(BaseModel):
    quote: str
    replacement: str


class MaterialReview(BaseModel):
    document_id: UUID
    total_passages: int = 0
    applied_corrections: int = 0
    applied_changes: list[AppliedCorrection] = Field(default_factory=list)
    status: Literal[
        "waiting", "queued", "processing", "completed", "failed", "unavailable"
    ]
    sections: list[ReviewSection] = Field(default_factory=list)
    error: str | None = None
    updated_at: datetime | None = None
