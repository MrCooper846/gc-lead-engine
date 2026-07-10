from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from gc_lead_engine.models.enums import RunMode


class AgentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: RunMode = RunMode.SINGLE

    max_pages: int = Field(default=20, ge=1)
    max_depth: int = Field(default=2, ge=0)
    stop_after_contacts: int = Field(default=5, ge=1)
    min_contact_confidence: float = Field(default=0.65, ge=0.0, le=1.0)

    max_concurrent_institutions: int = Field(default=1, ge=1)
    max_concurrent_fetches: int = Field(default=5, ge=1)
    max_concurrent_fetches_per_domain: int = Field(default=2, ge=1)
    max_concurrent_playwright_pages: int = Field(default=2, ge=1)
    max_concurrent_llm_calls: int = Field(default=2, ge=1)
    http_timeout_seconds: float = Field(default=20.0, gt=0.0)
    homepage_timeout_seconds: float = Field(default=10.0, gt=0.0)
    llm_timeout_seconds: float = Field(default=60.0, gt=0.0)
    playwright_timeout_seconds: float = Field(default=30.0, gt=0.0)
    per_domain_delay_seconds: float = Field(default=0.0, ge=0.0)

    allow_http: bool = True
    allow_playwright: bool = True
    allow_pdf_parsing: bool = True
    allow_llm_extraction: bool = True
    allow_llm_planning: bool = False
    allow_search_engine: bool = False
    allow_email_inference: bool = False
    llm_model: str = "gpt-4o-mini"
    llm_max_pages_per_run: int = Field(default=8, ge=0)
    llm_max_input_chars: int = Field(default=12000, ge=1000)
    agentic_max_calls_per_run: int = Field(default=1, ge=0)
    agentic_max_candidate_pages: int = Field(default=8, ge=0)
    agentic_max_contact_proposals: int = Field(default=12, ge=0)
    agentic_max_input_chars: int = Field(default=16000, ge=1000)

    require_review_for_inferred_emails: bool = True
    use_previous_traces: bool = False
    retry_dead_pages: bool = False

    @classmethod
    def seed(cls) -> "AgentPolicy":
        return cls(
            mode=RunMode.SEED,
            max_pages=70,
            max_depth=3,
            stop_after_contacts=150,
            min_contact_confidence=0.65,
            llm_max_pages_per_run=18,
            allow_llm_planning=False,
            allow_search_engine=False,
            allow_email_inference=False,
            use_previous_traces=False,
        )

    @classmethod
    def refresh(cls) -> "AgentPolicy":
        return cls(
            mode=RunMode.REFRESH,
            max_pages=10,
            max_depth=1,
            stop_after_contacts=5,
            min_contact_confidence=0.70,
            allow_llm_planning=False,
            allow_search_engine=False,
            allow_email_inference=False,
            use_previous_traces=True,
        )

    @classmethod
    def deep_probe(cls) -> "AgentPolicy":
        return cls(
            mode=RunMode.DEEP_PROBE,
            max_pages=60,
            max_depth=3,
            stop_after_contacts=5,
            min_contact_confidence=0.65,
            llm_max_pages_per_run=24,
            allow_llm_planning=True,
            allow_search_engine=True,
            allow_email_inference=True,
            use_previous_traces=True,
            require_review_for_inferred_emails=True,
        )
