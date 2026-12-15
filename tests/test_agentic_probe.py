from __future__ import annotations

import json

from gc_lead_engine.graph import nodes
from gc_lead_engine.graph.routers import route_after_agentic_probe, route_after_batch
from gc_lead_engine.models import (
    AgenticProbeAudit,
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactEvidence,
    ContactType,
    EvidenceType,
    FetchedPage,
    Institution,
)
from gc_lead_engine.tools import agentic_probe
from gc_lead_engine.tools.agentic_probe import AgenticProbeResult


def _ignore_repo_dotenv(monkeypatch) -> None:
    monkeypatch.setattr(agentic_probe, "_DOTENV_CACHE", {})


def _institution() -> Institution:
    return Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )


def _fetched_page() -> FetchedPage:
    return FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global",
        final_url="https://example.ac.uk/global",
        title="Global Office",
        success=True,
        text="Dr Jane Smith is Director of Global Partnerships.",
    )


def test_agentic_probe_skips_without_api_key(monkeypatch) -> None:
    _ignore_repo_dotenv(monkeypatch)
    monkeypatch.delenv("GC_LEAD_AGENTIC_API_KEY", raising=False)
    monkeypatch.delenv("GC_LEAD_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    decision = agentic_probe.should_run_agentic_probe(
        {
            "policy": AgentPolicy(allow_llm_planning=True),
            "fetched_pages": [_fetched_page()],
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Dr Jane Smith",
                    role="Director of Global Partnerships",
                )
            ],
        }
    )

    assert decision.should_run is False
    assert decision.reason == "llm_not_configured"


def test_agentic_probe_triggers_for_named_emailless_leads(monkeypatch) -> None:
    _ignore_repo_dotenv(monkeypatch)
    monkeypatch.setenv("GC_LEAD_AGENTIC_API_KEY", "test-key")

    decision = agentic_probe.should_run_agentic_probe(
        {
            "policy": AgentPolicy(allow_llm_planning=True),
            "fetched_pages": [_fetched_page()],
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Dr Jane Smith",
                    role="Director of Global Partnerships",
                )
            ],
        }
    )

    assert decision.should_run is True
    assert decision.reason == "named_emailless_leads"


def test_agentic_probe_parses_pages_contacts_and_audit(monkeypatch) -> None:
    _ignore_repo_dotenv(monkeypatch)
    monkeypatch.setenv("GC_LEAD_AGENTIC_API_KEY", "test-key")
    monkeypatch.setattr(
        agentic_probe,
        "_call_openai_responses",
        lambda prompt, *, model, timeout: json.dumps(
            {
                "should_continue": True,
                "failure_mode": None,
                "candidate_pages": [
                    {
                        "url": "/international/staff",
                        "reason": "Staff page likely contains direct profiles.",
                        "expected_relevance": 0.91,
                    }
                ],
                "contact_proposals": [
                    {
                        "name": "Dr Jane Smith",
                        "role": "Director of Global Partnerships",
                        "email": "Jane.Smith@Example.ac.uk",
                        "phone": None,
                        "department": "Global Office",
                        "contact_type": "partnerships",
                        "confidence": 0.88,
                        "source_url": "https://example.ac.uk/global",
                        "evidence_text": "Dr Jane Smith is Director of Global Partnerships.",
                        "score_reason": "Named global partnerships lead with direct evidence.",
                    }
                ],
                "email_recovery_targets": [],
                "audit_summary": "Found one likely contact and one follow-up page.",
            }
        ),
    )

    result = agentic_probe.run_agentic_probe(
        _institution(),
        {
            "policy": AgentPolicy(allow_llm_planning=True),
            "fetched_pages": [_fetched_page()],
            "raw_contacts": [],
        },
        AgentPolicy(allow_llm_planning=True, llm_model="test-model"),
        trigger_reason="named_emailless_leads",
    )

    assert result.audit is not None
    assert result.audit.model == "test-model"
    assert result.audit.prompt_version == "agentic_contact_probe_v1"
    assert result.audit.proposed_pages == 1
    assert result.audit.proposed_contacts == 1
    assert result.candidate_pages[0].url == "https://example.ac.uk/international/staff"
    assert result.candidate_pages[0].source == "agentic_probe"
    assert result.candidate_pages[0].score == 0.75
    assert result.contacts[0].name == "Dr Jane Smith"
    assert result.contacts[0].email == "jane.smith@example.ac.uk"
    assert result.contacts[0].contact_type == ContactType.PARTNERSHIPS
    assert result.contacts[0].cleanup_flags == ["agentic_proposed"]
    assert result.contacts[0].score_reason == "Named global partnerships lead with direct evidence."
    assert result.contacts[0].evidence[0].extraction_method == "agentic_probe"


def test_route_after_batch_can_escalate_to_agentic_probe(monkeypatch) -> None:
    monkeypatch.setattr(
        "gc_lead_engine.graph.routers.should_run_agentic_probe",
        lambda state: agentic_probe.AgenticProbeDecision(True, "named_emailless_leads"),
    )

    route = route_after_batch(
        {
            "policy": AgentPolicy(allow_llm_planning=True),
            "page_queue": [],
            "fetched_pages": [_fetched_page()],
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Dr Jane Smith",
                    role="Director of Global Partnerships",
                )
            ],
        }
    )

    assert route == "agentic_probe"


def test_agentic_probe_node_adds_raw_contacts_and_pages(monkeypatch) -> None:
    _ignore_repo_dotenv(monkeypatch)
    monkeypatch.setenv("GC_LEAD_AGENTIC_API_KEY", "test-key")
    contact = Contact(
        institution_id="inst-1",
        name="Dr Jane Smith",
        role="Director of Global Partnerships",
        email="jane.smith@example.ac.uk",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/global",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="agentic_probe",
                snippet="Dr Jane Smith is Director of Global Partnerships.",
                confidence=0.72,
            )
        ],
        cleanup_flags=["agentic_proposed"],
    )
    monkeypatch.setattr(
        nodes,
        "run_agentic_probe",
        lambda institution, state, policy, *, trigger_reason: AgenticProbeResult(
            candidate_pages=[
                CandidatePage(
                    institution_id=institution.id,
                    url="https://example.ac.uk/international/staff",
                    source="agentic_probe",
                    score=0.75,
                )
            ],
            contacts=[contact],
            audit=AgenticProbeAudit(
                model="test-model",
                prompt_version="agentic_contact_probe_v1",
                input_sha256="abc",
                prompt="prompt",
                proposed_pages=1,
                proposed_contacts=1,
            ),
        ),
    )

    state = nodes.initialise_run(
        {
            "institution": _institution(),
            "policy": AgentPolicy(allow_llm_planning=True),
            "fetched_pages": [_fetched_page()],
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Dr Jane Smith",
                    role="Director of Global Partnerships",
                )
            ],
        }
    )
    state.update(nodes.agentic_probe_node(state))

    assert state["agentic_probe_attempted"] is True
    assert state["agentic_probe_contacts_added"] is True
    assert state["raw_contacts"][-1].email == "jane.smith@example.ac.uk"
    assert state["page_queue"][0].source == "agentic_probe"
    assert state["agentic_probe_audits"][0].proposed_contacts == 1
    assert route_after_agentic_probe(state) == "score_contacts"
