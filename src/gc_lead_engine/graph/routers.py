from __future__ import annotations

from gc_lead_engine.models import ContactGraphState


def route_after_batch(state: ContactGraphState) -> str:
    if state.get("pages_to_extract"):
        return "extract_contacts"
    policy = state.get("policy")
    approved = state.get("approved_contacts", [])
    if policy and len(approved) >= policy.stop_after_contacts:
        return "finalise_success"
    if state.get("page_queue"):
        return "fetch_pages"
    if approved:
        return "finalise_success"
    return "finalise_empty_or_deep_probe"
