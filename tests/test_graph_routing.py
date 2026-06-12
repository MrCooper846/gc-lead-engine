from __future__ import annotations

from gc_lead_engine.graph.routers import route_after_batch
from gc_lead_engine.models import AgentPolicy, CandidatePage, Contact, FetchedPage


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
            CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test")
        ],
    }

    assert route_after_batch(state) == "fetch_pages"


def test_route_after_batch_success_when_enough_contacts() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=1),
        "approved_contacts": [Contact(institution_id="inst-1", email="a@example.ac.uk")],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_finalises_success_when_queue_exhausted_with_contacts() -> None:
    state = {
        "policy": AgentPolicy(stop_after_contacts=2),
        "approved_contacts": [Contact(institution_id="inst-1", email="a@example.ac.uk")],
        "page_queue": [],
    }

    assert route_after_batch(state) == "finalise_success"


def test_route_after_batch_finalises_empty_when_no_pages_or_contacts() -> None:
    assert route_after_batch({"page_queue": [], "pages_to_extract": []}) == "finalise_empty_or_deep_probe"
