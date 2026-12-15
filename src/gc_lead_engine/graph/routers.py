from __future__ import annotations

from gc_lead_engine.models import ContactGraphState
from gc_lead_engine.tools.agentic_probe import should_run_agentic_probe

BLOCKED_DEEP_PROBE_STATUS_CODES = {403, 429}
BLOCKED_DEEP_PROBE_RECENT_VISITS = 15


def route_after_batch(state: ContactGraphState) -> str:
    if state.get("pages_to_extract"):
        return "extract_contacts"
    policy = state.get("policy")
    approved = state.get("approved_contacts", [])
    approved_with_email = [contact for contact in approved if contact.email]
    if policy and len(approved_with_email) >= policy.stop_after_contacts:
        return "finalise_success"
    if policy and _deep_probe_has_enough_strong_email_contacts(policy, approved_with_email):
        return "finalise_success"
    if policy and _deep_probe_llm_budget_satisfied(state, policy, len(approved_with_email)):
        return "finalise_success" if approved_with_email else "finalise_empty_or_deep_probe"
    if deep_probe_recent_fetches_blocked(state):
        return "finalise_empty_or_deep_probe"
    if state.get("page_queue"):
        return "fetch_pages"
    if should_run_agentic_probe(state).should_run:
        return "agentic_probe"
    if approved_with_email:
        return "finalise_success"
    return "finalise_empty_or_deep_probe"


def _deep_probe_llm_budget_satisfied(
    state: ContactGraphState,
    policy,
    approved_email_count: int,
) -> bool:
    if policy.mode.value != "deep_probe":
        return False
    if policy.llm_max_pages_per_run <= 0:
        return False
    return len(state.get("llm_extraction_audits", [])) >= policy.llm_max_pages_per_run


def _deep_probe_has_enough_strong_email_contacts(policy, approved_with_email: list) -> bool:
    if policy.mode.value != "deep_probe":
        return False
    strong_contacts = [
        contact
        for contact in approved_with_email
        if contact.confidence >= 0.9 and "irrelevant" not in (contact.score_reason or "")
    ]
    return len(strong_contacts) >= 3


def deep_probe_recent_fetches_blocked(state: ContactGraphState) -> bool:
    policy = state.get("policy")
    if not policy or policy.mode.value != "deep_probe":
        return False
    if any(contact.email for contact in state.get("approved_contacts", [])):
        return False
    visits = state.get("page_visits", [])
    if len(visits) < BLOCKED_DEEP_PROBE_RECENT_VISITS:
        return False
    recent = visits[-BLOCKED_DEEP_PROBE_RECENT_VISITS:]
    return all(visit.status_code in BLOCKED_DEEP_PROBE_STATUS_CODES for visit in recent)


def route_after_agentic_probe(state: ContactGraphState) -> str:
    if state.get("agentic_probe_contacts_added"):
        return "score_contacts"
    if state.get("page_queue"):
        return "fetch_pages"
    approved_with_email = [
        contact for contact in state.get("approved_contacts", []) if contact.email
    ]
    if approved_with_email:
        return "finalise_success"
    return "finalise_empty_or_deep_probe"
