from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PersonBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str
    raw_text: str
    html_tag: str | None = None
    name: str | None = None
    role: str | None = None
    email: str | None = None
    phone: str | None = None
    department: str | None = None
    profile_url: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    extraction_method: str
    evidence_reason: str

    @field_validator("source_url", "raw_text", "extraction_method", "evidence_reason")
    @classmethod
    def required_strings_must_not_be_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value

    @field_validator(
        "html_tag", "name", "role", "email", "phone", "department", "profile_url", mode="before"
    )
    @classmethod
    def blank_strings_become_none(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value
