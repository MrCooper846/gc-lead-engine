from __future__ import annotations

from gc_lead_engine.models import Contact, ContactEvidence, EvidenceType
from gc_lead_engine.tools.dedupe import dedupe_contacts


def test_dedupe_contacts_merges_by_email_and_preserves_evidence() -> None:
    left = Contact(
        institution_id="inst-1",
        email="alex@example.ac.uk",
        role="International Office",
        confidence=0.7,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/contact",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                confidence=0.68,
            )
        ],
    )
    right = Contact(
        institution_id="inst-1",
        email="alex@example.ac.uk",
        role="Director of International Partnerships",
        confidence=0.9,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/people/alex",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="profile_page",
                confidence=0.9,
            )
        ],
    )

    [merged] = dedupe_contacts([left, right])

    assert merged.confidence == 0.9
    assert merged.role == "Director of International Partnerships"
    assert {item.source_url for item in merged.evidence} == {
        "https://example.ac.uk/contact",
        "https://example.ac.uk/people/alex",
    }
    assert set(merged.source_urls) == {
        "https://example.ac.uk/contact",
        "https://example.ac.uk/people/alex",
    }


def test_dedupe_contacts_removes_duplicate_source_urls_and_evidence() -> None:
    evidence = ContactEvidence(
        source_url="https://example.ac.uk/contact",
        evidence_type=EvidenceType.MAILTO,
        extraction_method="mailto",
        snippet="hello@example.ac.uk",
        confidence=0.72,
    )
    contacts = [
        Contact(
            institution_id="inst-1",
            email="hello@example.ac.uk",
            confidence=0.7,
            source_urls=["https://example.ac.uk/contact"],
            evidence=[evidence],
        ),
        Contact(
            institution_id="inst-1",
            email="hello@example.ac.uk",
            confidence=0.8,
            source_urls=["https://example.ac.uk/contact"],
            evidence=[evidence],
        ),
    ]

    [merged] = dedupe_contacts(contacts)

    assert merged.source_urls == ["https://example.ac.uk/contact"]
    assert merged.evidence == [evidence]


def test_dedupe_contacts_merges_by_name_role_without_email() -> None:
    contacts = [
        Contact(institution_id="inst-1", name="Alex Example", role="Director", confidence=0.4),
        Contact(institution_id="inst-1", name="Alex Example", role="Director", confidence=0.6),
    ]

    [merged] = dedupe_contacts(contacts)

    assert merged.confidence == 0.6
