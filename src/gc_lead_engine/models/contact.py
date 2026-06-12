from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gc_lead_engine.models.enums import ContactStatus, ContactType
from gc_lead_engine.models.evidence import ContactEvidence
from gc_lead_engine.models.time import utc_now

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: str
    name: str | None = None
    role: str | None = None
    email: str | None = None
    phone: str | None = None
    department: str | None = None

    contact_type: ContactType = ContactType.UNKNOWN
    status: ContactStatus = ContactStatus.RAW
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    score: float | None = None
    score_reason: str | None = None

    source_urls: list[str] = Field(default_factory=list)
    evidence: list[ContactEvidence] = Field(default_factory=list)

    email_source: str = "direct"
    candidate_status: str = "direct_contact"
    cleanup_flags: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    observed_at: datetime = Field(default_factory=utc_now)
    last_seen_at: datetime | None = None
    last_verified_at: datetime | None = None

    @field_validator("institution_id")
    @classmethod
    def institution_id_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("institution_id must not be empty")
        return value

    @field_validator("name", "role", "email", "phone", "department", "score_reason", mode="before")
    @classmethod
    def blank_strings_become_none(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        lowered = value.lower()
        if not EMAIL_RE.fullmatch(lowered):
            raise ValueError("email must be a valid email address")
        return lowered

    @field_validator("source_urls", "cleanup_flags", "notes")
    @classmethod
    def normalize_unique_strings(cls, values: list[str]) -> list[str]:
        seen: set[str] = set()
        output: list[str] = []
        for value in values:
            item = str(value or "").strip()
            if item and item not in seen:
                seen.add(item)
                output.append(item)
        return output

    @model_validator(mode="after")
    def ensure_source_urls_include_evidence(self) -> "Contact":
        urls = list(self.source_urls)
        seen = set(urls)
        for item in self.evidence:
            if item.source_url not in seen:
                seen.add(item.source_url)
                urls.append(item.source_url)
        self.source_urls = urls
        return self

    @property
    def best_source_url(self) -> str | None:
        if not self.evidence:
            return self.source_urls[0] if self.source_urls else None
        strongest = max(self.evidence, key=lambda item: item.confidence)
        return strongest.source_url
