from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gc_lead_engine.models.enums import FailureType, FetchMethod
from gc_lead_engine.models.time import utc_now


class CandidatePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: str
    url: str
    source: str
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str | None = None
    depth: int = Field(default=0, ge=0)
    already_seen: bool = False

    @field_validator("institution_id", "url", "source")
    @classmethod
    def required_strings_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value


class FetchedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: str
    url: str
    final_url: str | None = None
    status_code: int | None = None
    method: FetchMethod = FetchMethod.HTTP
    title: str | None = None
    text: str = ""
    html: str | None = None
    content_hash: str | None = None
    fetched_at: datetime = Field(default_factory=utc_now)
    success: bool = False
    failure_type: FailureType = FailureType.NONE
    failure_reason: str | None = None


class PageVisit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: str
    run_id: str
    url: str
    status_code: int | None = None
    method: FetchMethod = FetchMethod.HTTP
    useful_score: float = Field(default=0.0, ge=0.0, le=1.0)
    contacts_found_count: int = Field(default=0, ge=0)
    visited_at: datetime = Field(default_factory=utc_now)
    failure_type: FailureType = FailureType.NONE
    failure_reason: str | None = None
