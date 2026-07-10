from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from gc_lead_engine.models.contact import Contact
from gc_lead_engine.models.enums import FailureType, RunMode
from gc_lead_engine.models.page import PageVisit
from gc_lead_engine.models.time import utc_now


class TraceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    institution_id: str | None = None
    node_name: str
    message: str
    created_at: datetime = Field(default_factory=utc_now)
    data: dict = Field(default_factory=dict)


class FailureRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    institution_id: str | None = None
    node_name: str
    failure_type: FailureType
    message: str
    url: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    recoverable: bool = True


class LLMExtractionAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_url: str
    provider: str = "openai"
    model: str
    prompt_version: str
    input_sha256: str
    prompt: str
    raw_response: str | None = None
    error: str | None = None
    parsed_contacts: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("source_url", "model", "prompt_version", "input_sha256", "prompt")
    @classmethod
    def required_strings_must_not_be_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value


class AgenticProbeAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_urls: list[str] = Field(default_factory=list)
    provider: str = "openai"
    model: str
    prompt_version: str
    input_sha256: str
    prompt: str
    raw_response: str | None = None
    error: str | None = None
    trigger_reason: str | None = None
    failure_mode: str | None = None
    proposed_pages: int = Field(default=0, ge=0)
    proposed_contacts: int = Field(default=0, ge=0)
    accepted_contacts: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("model", "prompt_version", "input_sha256", "prompt")
    @classmethod
    def required_strings_must_not_be_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value


class RunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    mode: RunMode
    institution_id: str
    institution_name: str

    contacts: list[Contact] = Field(default_factory=list)
    rejected_contacts: list[Contact] = Field(default_factory=list)
    llm_extraction_audits: list[LLMExtractionAudit] = Field(default_factory=list)
    agentic_probe_audits: list[AgenticProbeAudit] = Field(default_factory=list)
    page_visits: list[PageVisit] = Field(default_factory=list)
    failures: list[FailureRecord] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)

    started_at: datetime
    finished_at: datetime
    success: bool
    needs_deep_probe: bool = False

    @field_validator("run_id", "institution_id", "institution_name")
    @classmethod
    def required_strings_must_be_non_empty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value
