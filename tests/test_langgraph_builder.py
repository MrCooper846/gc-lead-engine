from __future__ import annotations

from gc_lead_engine.graph import nodes
from gc_lead_engine.graph.builder import build_contact_graph
from gc_lead_engine.graph.runner import run_single_institution_langgraph
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactEvidence,
    EvidenceType,
    FetchedPage,
    HomepageResolution,
    Institution,
)


def test_build_contact_graph_compiles() -> None:
    graph = build_contact_graph()

    assert hasattr(graph, "invoke")


def test_langgraph_runner_success_path_with_mocked_tools(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )

    _patch_successful_graph_tools(monkeypatch)

    result = run_single_institution_langgraph(institution, AgentPolicy(stop_after_contacts=1))

    assert result.success is True
    assert len(result.contacts) == 1
    assert result.contacts[0].email == "alex@example.ac.uk"
    assert [event.node_name for event in result.trace][-1] == "finalise_success"


def test_compiled_graph_exhausts_empty_queue() -> None:
    graph = build_contact_graph()
    result_state = graph.invoke(
        {
            "institution": Institution(id="inst-1", name="Example University"),
            "policy": AgentPolicy.seed(),
        }
    )

    assert result_state["result"].success is False
    assert result_state["result"].needs_deep_probe is True


def _patch_successful_graph_tools(monkeypatch) -> None:
    monkeypatch.setattr(
        nodes,
        "resolve_homepage",
        lambda institution: HomepageResolution(
            institution_id=institution.id,
            input_url=institution.homepage_url,
            resolved_url=institution.homepage_url,
            confidence=0.9,
            method="test",
        ),
    )
    monkeypatch.setattr(
        nodes,
        "discover_candidate_pages",
        lambda institution, homepage, policy: [
            CandidatePage(
                institution_id=institution.id,
                url="https://example.ac.uk/international",
                source="test",
                score=0.9,
            )
        ],
    )
    monkeypatch.setattr(nodes, "rank_candidate_pages", lambda pages, policy: pages)
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda candidate, policy: FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=candidate.url,
            success=True,
            text="Director of International Partnerships alex@example.ac.uk",
        ),
    )
    monkeypatch.setattr(
        nodes,
        "extract_contacts_from_page",
        lambda institution, page, policy: [
            Contact(
                institution_id=institution.id,
                role="Director of International Partnerships",
                email="alex@example.ac.uk",
                confidence=0.8,
                evidence=[
                    ContactEvidence(
                        source_url=page.url,
                        evidence_type=EvidenceType.DIRECT_EMAIL,
                        extraction_method="test",
                        confidence=0.8,
                    )
                ],
            )
        ],
    )
