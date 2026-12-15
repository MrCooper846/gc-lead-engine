from __future__ import annotations

from gc_lead_engine.graph.nodes import dedupe_contacts_node
from gc_lead_engine.graph.routers import route_after_batch
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactType,
    FetchedPage,
    Institution,
    LLMExtractionAudit,
    PageVisit,
)


def test_route_after_batch_extracts_fresh_pages() -> None:
    assert (
        route_after_batch(
            {
                "pages_to_extract": [
                    FetchedPage(
                        institution_id="inst-1",
                        url="https://example.ac.uk",
                        success=True,
                        text="hello",
                    )
                ]
            }
        )
        == "extract_contacts"
    )


def test_route_after_batch_fetches_more_pages_when_contacts_insufficient() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=2),
        "approved_contacts": [Contact(institution_id="inst-1", email="a@example.ac.uk")],
        "page_queue": [
            CandidatePage(
                institution_id="inst-1", url="https://example.ac.uk/contact", source="test"
            )
        ],
    }

    assert route_after_batch(state) == "fetch_pages"


def test_route_after_batch_success_when_enough_contacts() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=1),
        "approved_contacts": [Contact(institution_id="inst-1", email="a@example.ac.uk")],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_deep_probe_stops_at_five_email_contacts_even_with_queue() -> None:
    state = {
        "policy": AgentPolicy.deep_probe(),
        "approved_contacts": [
            Contact(institution_id="inst-1", email=f"contact{index}@example.ac.uk")
            for index in range(5)
        ],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_deep_probe_stops_when_llm_budget_spent_with_three_email_contacts() -> (
    None
):
    policy = AgentPolicy.deep_probe()
    state = {
        "policy": policy,
        "approved_contacts": [
            Contact(institution_id="inst-1", email=f"contact{index}@example.ac.uk")
            for index in range(3)
        ],
        "llm_extraction_audits": [
            _llm_audit(index) for index in range(policy.llm_max_pages_per_run)
        ],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_deep_probe_stops_when_llm_budget_spent_with_few_email_contacts() -> None:
    policy = AgentPolicy.deep_probe()
    state = {
        "policy": policy,
        "approved_contacts": [
            Contact(
                institution_id="inst-1",
                email="contact@example.ac.uk",
                confidence=0.7,
                score_reason="has_email, generic_international",
            )
        ],
        "llm_extraction_audits": [
            _llm_audit(index) for index in range(policy.llm_max_pages_per_run)
        ],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_deep_probe_finalises_empty_when_llm_budget_spent_without_contacts() -> (
    None
):
    policy = AgentPolicy.deep_probe()
    state = {
        "policy": policy,
        "approved_contacts": [],
        "llm_extraction_audits": [
            _llm_audit(index) for index in range(policy.llm_max_pages_per_run)
        ],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
    }

    assert route_after_batch(state) == "finalise_empty_or_deep_probe"


def test_route_after_batch_deep_probe_stops_after_recent_blocked_fetches() -> None:
    state = {
        "policy": AgentPolicy.deep_probe(),
        "approved_contacts": [],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
        "page_visits": [
            PageVisit(
                institution_id="inst-1",
                run_id="run-1",
                url=f"https://example.ac.uk/page-{index}",
                status_code=429,
            )
            for index in range(15)
        ],
    }

    assert route_after_batch(state) == "finalise_empty_or_deep_probe"


def test_route_after_batch_deep_probe_does_not_stop_blocked_fetches_with_email_contact() -> None:
    state = {
        "policy": AgentPolicy.deep_probe(),
        "approved_contacts": [Contact(institution_id="inst-1", email="global@example.ac.uk")],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
        "page_visits": [
            PageVisit(
                institution_id="inst-1",
                run_id="run-1",
                url=f"https://example.ac.uk/page-{index}",
                status_code=429,
            )
            for index in range(15)
        ],
    }

    assert route_after_batch(state) == "fetch_pages"


def test_route_after_batch_deep_probe_stops_at_three_strong_email_contacts() -> None:
    policy = AgentPolicy.deep_probe()
    state = {
        "policy": policy,
        "approved_contacts": [
            Contact(
                institution_id="inst-1",
                email=f"contact{index}@example.ac.uk",
                confidence=0.95,
                score_reason="has_email, global_engagement, domain_match",
            )
            for index in range(3)
        ],
        "llm_extraction_audits": [
            _llm_audit(index) for index in range(policy.llm_max_pages_per_run - 1)
        ],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_deep_probe_keeps_fetching_before_llm_budget_is_spent_for_weaker_contacts() -> (
    None
):
    policy = AgentPolicy.deep_probe()
    state = {
        "policy": policy,
        "approved_contacts": [
            Contact(
                institution_id="inst-1",
                email=f"contact{index}@example.ac.uk",
                confidence=0.7,
                score_reason="has_email, generic_international",
            )
            for index in range(3)
        ],
        "llm_extraction_audits": [
            _llm_audit(index) for index in range(policy.llm_max_pages_per_run - 1)
        ],
        "page_queue": [
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/more", source="test")
        ],
    }

    assert route_after_batch(state) == "fetch_pages"


def test_route_after_batch_ignores_emailless_contacts_for_stop_limit() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=1),
        "approved_contacts": [
            Contact(
                institution_id="inst-1",
                name="Alex Example",
                role="International Partnerships Director",
            )
        ],
        "page_queue": [
            CandidatePage(
                institution_id="inst-1", url="https://example.ac.uk/contact", source="test"
            )
        ],
    }

    assert route_after_batch(state) == "fetch_pages"


def test_route_after_batch_finalises_success_when_queue_exhausted_with_contacts() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=2),
        "approved_contacts": [Contact(institution_id="inst-1", email="a@example.ac.uk")],
        "page_queue": [],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_does_not_finalise_success_with_only_emailless_contacts() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=2),
        "approved_contacts": [
            Contact(
                institution_id="inst-1",
                name="Alex Example",
                role="International Partnerships Director",
            )
        ],
        "page_queue": [],
    }

    assert route_after_batch(state) == "finalise_empty_or_deep_probe"


def test_route_after_batch_finalises_empty_when_no_pages_or_contacts() -> None:
    assert (
        route_after_batch({"page_queue": [], "pages_to_extract": []})
        == "finalise_empty_or_deep_probe"
    )


def test_dedupe_contacts_node_preserves_email_contacts_before_emailless_leads() -> None:
    state = {
        "run_id": "run-1",
        "institution": Institution(
            id="inst-1",
            name="Example University",
            homepage_url="https://example.ac.uk",
        ),
        "policy": AgentPolicy(stop_after_contacts=2),
        "approved_contacts": [
            Contact(
                institution_id="inst-1",
                name="No Email One",
                role="Director of International Partnerships",
                confidence=1.0,
                contact_type=ContactType.PARTNERSHIPS,
            ),
            Contact(
                institution_id="inst-1",
                name="No Email Two",
                role="Head of Global Engagement",
                confidence=0.99,
                contact_type=ContactType.GLOBAL_ENGAGEMENT,
            ),
            Contact(
                institution_id="inst-1",
                email="global@example.ac.uk",
                role="Global office",
                confidence=0.70,
                contact_type=ContactType.GENERIC_INTERNATIONAL,
            ),
            Contact(
                institution_id="inst-1",
                email="partnerships@example.ac.uk",
                role="Partnerships office",
                confidence=0.69,
                contact_type=ContactType.PARTNERSHIPS,
            ),
        ],
    }

    output = dedupe_contacts_node(state)

    assert {contact.email for contact in output["approved_contacts"]} == {
        "partnerships@example.ac.uk",
        "global@example.ac.uk",
    }


def _llm_audit(index: int) -> LLMExtractionAudit:
    return LLMExtractionAudit(
        source_url=f"https://example.ac.uk/page-{index}",
        model="test-model",
        prompt_version="test",
        input_sha256=f"sha-{index}",
        prompt="extract contacts",
    )
