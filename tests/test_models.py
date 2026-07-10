from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    Contact,
    ContactEvidence,
    ContactStatus,
    ContactType,
    EvidenceType,
    Institution,
    RunMode,
    RunResult,
    TargetSource,
)


def test_institution_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Institution(id="inst-1", name="Example University", unexpected=True)


def test_institution_normalizes_country_code() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        country_code="gb",
        source=TargetSource.OPENALEX,
    )

    assert institution.country_code == "GB"


def test_confidence_bounds_are_enforced() -> None:
    with pytest.raises(ValidationError):
        ContactEvidence(
            source_url="https://example.ac.uk/contact",
            evidence_type=EvidenceType.MAILTO,
            extraction_method="mailto",
            confidence=1.2,
        )

    with pytest.raises(ValidationError):
        Contact(institution_id="inst-1", email="person@example.ac.uk", confidence=-0.1)


def test_contact_validates_and_normalizes_email() -> None:
    contact = Contact(institution_id="inst-1", email="Person@Example.ac.uk")

    assert contact.email == "person@example.ac.uk"

    with pytest.raises(ValidationError):
        Contact(institution_id="inst-1", email="not-an-email")


def test_contact_preserves_evidence_and_adds_source_urls() -> None:
    evidence = ContactEvidence(
        source_url="https://example.ac.uk/international",
        evidence_type=EvidenceType.DIRECT_EMAIL,
        extraction_method="visible_regex",
        confidence=0.9,
    )

    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="Director of Global Engagement",
        email="alex.example@example.ac.uk",
        contact_type=ContactType.GLOBAL_ENGAGEMENT,
        status=ContactStatus.QUALIFIED,
        confidence=0.86,
        evidence=[evidence],
    )

    assert contact.evidence == [evidence]
    assert contact.source_urls == ["https://example.ac.uk/international"]
    assert contact.best_source_url == "https://example.ac.uk/international"


def test_policy_factories_encode_operating_modes() -> None:
    seed = AgentPolicy.seed()
    refresh = AgentPolicy.refresh()
    deep_probe = AgentPolicy.deep_probe()

    assert seed.mode == RunMode.SEED
    assert not seed.use_previous_traces
    assert seed.max_pages == 70
    assert seed.max_depth == 3
    assert seed.stop_after_contacts == 150
    assert seed.llm_max_pages_per_run == 18
    assert seed.agentic_max_calls_per_run == 1
    assert seed.agentic_max_candidate_pages == 8
    assert refresh.mode == RunMode.REFRESH
    assert refresh.use_previous_traces
    assert deep_probe.mode == RunMode.DEEP_PROBE
    assert deep_probe.max_pages == 60
    assert deep_probe.max_depth == 3
    assert deep_probe.stop_after_contacts == 5
    assert deep_probe.min_contact_confidence == 0.65
    assert deep_probe.llm_max_pages_per_run == 24
    assert deep_probe.agentic_max_contact_proposals == 12
    assert deep_probe.allow_email_inference
    assert deep_probe.require_review_for_inferred_emails


def test_candidate_page_rejects_negative_depth() -> None:
    with pytest.raises(ValidationError):
        CandidatePage(
            institution_id="inst-1",
            url="https://example.ac.uk/contact",
            source="heuristic",
            depth=-1,
        )


def test_run_result_serialization_round_trip() -> None:
    started_at = datetime.now(UTC)
    result = RunResult(
        run_id="run-1",
        mode=RunMode.SINGLE,
        institution_id="inst-1",
        institution_name="Example University",
        started_at=started_at,
        finished_at=started_at,
        success=True,
        contacts=[Contact(institution_id="inst-1", email="hello@example.ac.uk", confidence=0.7)],
    )

    payload = result.model_dump_json()
    loaded = RunResult.model_validate_json(payload)

    assert loaded == result
    assert loaded.contacts[0].email == "hello@example.ac.uk"
