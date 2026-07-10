from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gc_lead_engine.models.enums import InstitutionStatus, TargetSource


class Institution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    country_code: str | None = None
    homepage_url: str | None = None
    openalex_id: str | None = None
    source: TargetSource = TargetSource.MANUAL
    status: InstitutionStatus = InstitutionStatus.NEW

    seeded_at: datetime | None = None
    last_refresh_at: datetime | None = None
    next_refresh_due_at: datetime | None = None

    notes: list[str] = Field(default_factory=list)

    @field_validator("id", "name")
    @classmethod
    def required_strings_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value

    @field_validator("country_code")
    @classmethod
    def normalize_country_code(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else None


class HomepageResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: str
    input_url: str | None = None
    resolved_url: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    method: str
    notes: list[str] = Field(default_factory=list)
    recovery_attempts: list[dict] = Field(default_factory=list)

    @field_validator("institution_id", "method")
    @classmethod
    def required_strings_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value
