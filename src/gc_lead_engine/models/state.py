from __future__ import annotations

from typing_extensions import TypedDict

from gc_lead_engine.models.contact import Contact
from gc_lead_engine.models.institution import HomepageResolution, Institution
from gc_lead_engine.models.page import CandidatePage, FetchedPage, PageVisit
from gc_lead_engine.models.policy import AgentPolicy
from gc_lead_engine.models.run import (
    AgenticProbeAudit,
    FailureRecord,
    LLMExtractionAudit,
    RunResult,
    TraceEvent,
)


def merge_candidate_pages(
    left: list[CandidatePage], right: list[CandidatePage]
) -> list[CandidatePage]:
    by_url = {item.url: item for item in left}
    for item in right:
        existing = by_url.get(item.url)
        if existing is None or item.score > existing.score:
            by_url[item.url] = item
    return sorted(by_url.values(), key=lambda item: item.score, reverse=True)


def merge_contacts(left: list[Contact], right: list[Contact]) -> list[Contact]:
    by_key: dict[str, Contact] = {}
    for item in [*left, *right]:
        key = (
            item.email.lower() if item.email else f"{item.name}|{item.role}|{item.source_urls[:1]}"
        )
        existing = by_key.get(key)
        if existing is None or item.confidence > existing.confidence:
            by_key[key] = item
    return list(by_key.values())


class ContactGraphState(TypedDict, total=False):
    run_id: str
    started_at: str

    institution: Institution
    policy: AgentPolicy

    homepage: HomepageResolution | None

    candidate_pages: list[CandidatePage]
    page_queue: list[CandidatePage]
    pending_page_candidates: list[CandidatePage]

    fetched_pages: list[FetchedPage]
    pages_to_extract: list[FetchedPage]

    raw_contacts: list[Contact]
    scored_contacts: list[Contact]
    approved_contacts: list[Contact]
    rejected_contacts: list[Contact]
    llm_extraction_audits: list[LLMExtractionAudit]
    agentic_probe_audits: list[AgenticProbeAudit]
    agentic_probe_attempted: bool
    agentic_probe_contacts_added: bool

    page_visits: list[PageVisit]
    failures: list[FailureRecord]
    trace: list[TraceEvent]
    previous_trace: dict

    result: RunResult | None
    needs_deep_probe: bool
