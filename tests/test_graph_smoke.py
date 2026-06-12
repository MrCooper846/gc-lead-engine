from __future__ import annotations

from gc_lead_engine.graph import nodes
from gc_lead_engine.graph.runner import run_single_institution, run_single_institution_deterministic
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactEvidence,
    EvidenceType,
    FailureType,
    FetchedPage,
    HomepageResolution,
    Institution,
)


def test_finalise_empty_marks_deep_probe_for_seed_like_run() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.seed(),
        }
    )

    state.update(nodes.finalise_empty_or_deep_probe_node(state))

    assert state["result"].success is False
    assert state["result"].needs_deep_probe is True


def test_runner_success_path_with_mocked_tools(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )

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

    result = run_single_institution(institution, AgentPolicy(stop_after_contacts=1))

    assert result.success is True
    assert result.needs_deep_probe is False
    assert len(result.contacts) == 1
    assert result.contacts[0].email == "alex@example.ac.uk"
    assert [event.node_name for event in result.trace][-1] == "finalise_success"


def test_runner_persists_rejected_contacts_in_result(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )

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
                url="https://example.ac.uk/contact",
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
            text="Conference Sales Office conference@example.ac.uk",
        ),
    )
    monkeypatch.setattr(
        nodes,
        "extract_contacts_from_page",
        lambda institution, page, policy: [
            Contact(
                institution_id=institution.id,
                role="Conference Sales Office",
                email="conference@example.ac.uk",
                confidence=0.8,
            )
        ],
    )

    result = run_single_institution(institution, AgentPolicy())

    assert result.contacts == []
    assert len(result.rejected_contacts) == 1
    assert result.rejected_contacts[0].email == "conference@example.ac.uk"
    assert result.rejected_contacts[0].score_reason == "irrelevant_mailbox"


def test_runner_dedupes_rejected_contacts_in_result(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )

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
                url="https://example.ac.uk/contact",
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
            text="Conference Sales Office conference@example.ac.uk",
        ),
    )
    monkeypatch.setattr(
        nodes,
        "extract_contacts_from_page",
        lambda institution, page, policy: [
            Contact(
                institution_id=institution.id,
                role="Conference Sales Office",
                email="conference@example.ac.uk",
                confidence=0.8,
            ),
            Contact(
                institution_id=institution.id,
                role="Conference Sales Office",
                email="conference@example.ac.uk",
                confidence=0.7,
            ),
        ],
    )

    result = run_single_institution(institution, AgentPolicy())

    assert len(result.rejected_contacts) == 1


def test_runner_exhausts_failed_fetches(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )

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
                url="https://example.ac.uk/contact",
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
            success=False,
            failure_type=FailureType.EMPTY_CONTENT,
            failure_reason="empty",
        ),
    )

    result = run_single_institution(institution, AgentPolicy.seed())

    assert result.success is False
    assert result.needs_deep_probe is True
    assert result.failures
    assert result.page_visits


def test_deterministic_runner_remains_available(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )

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
    monkeypatch.setattr(nodes, "discover_candidate_pages", lambda institution, homepage, policy: [])

    result = run_single_institution_deterministic(institution, AgentPolicy.seed())

    assert result.success is False
    assert result.needs_deep_probe is True
