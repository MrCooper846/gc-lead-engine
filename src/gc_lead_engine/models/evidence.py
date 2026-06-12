from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gc_lead_engine.models.enums import EvidenceType
from gc_lead_engine.models.time import utc_now


class ContactEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str
    evidence_type: EvidenceType
    snippet: str | None = None
    extraction_method: str
    observed_at: datetime = Field(default_factory=utc_now)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    @field_validator("source_url")
    @classmethod
    def source_url_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("source_url must not be empty")
        return value

    @field_validator("extraction_method")
    @classmethod
    def extraction_method_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("extraction_method must not be empty")
        return value
