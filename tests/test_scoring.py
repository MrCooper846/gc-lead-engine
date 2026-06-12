from __future__ import annotations

from gc_lead_engine.models import (
    AgentPolicy,
    Contact,
    ContactEvidence,
    ContactStatus,
    ContactType,
    EvidenceType,
    Institution,
)
from gc_lead_engine.tools.scoring import rank_contacts_for_output, score_contact, score_contacts


def test_score_contact_promotes_relevant_partnership_contact() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="Director of International Partnerships",
        email="alex.example@example.ac.uk",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/international",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Director of International Partnerships",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.contact_type == ContactType.PARTNERSHIPS
    assert scored.confidence >= 0.65
    assert "domain_match" in (scored.score_reason or "")


def test_score_contacts_rejects_unscoped_generic_contact() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contact = Contact(
        institution_id="inst-1",
        email="info@example.ac.uk",
        role="info",
        confidence=0.55,
        cleanup_flags=["generic_inbox"],
    )

    approved, rejected = score_contacts(institution, [contact], AgentPolicy(min_contact_confidence=0.65))

    assert approved == []
    assert rejected[0].status == ContactStatus.REJECTED
    assert "unscoped_generic_inbox" in (rejected[0].score_reason or "")


def test_inferred_email_requires_review() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="Director of Global Engagement",
        email="alex.example@example.ac.uk",
        confidence=0.8,
        email_source="inferred",
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.NEEDS_REVIEW
    assert "inferred_email_requires_review" in (scored.score_reason or "")


def test_score_contact_rejects_manchester_style_false_positive_departments() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contacts = [
        Contact(
            institution_id="inst-1",
            role="Accommodation Office",
            email="accommodation@example.ac.uk",
            confidence=0.72,
        ),
        Contact(
            institution_id="inst-1",
            role="Conference Sales Office",
            email="conference@example.ac.uk",
            confidence=0.72,
        ),
        Contact(
            institution_id="inst-1",
            role="Student Homes International enquiries nearby",
            email="manchesterstudenthomes@example.ac.uk",
            confidence=0.72,
        ),
        Contact(
            institution_id="inst-1",
            role="International student housing",
            email="housing@example.ac.uk",
            confidence=0.72,
        ),
        Contact(
            institution_id="inst-1",
            role="Protocol office",
            email="protocollo@example.ac.uk",
            confidence=0.72,
        ),
    ]

    approved, rejected = score_contacts(institution, contacts, AgentPolicy(min_contact_confidence=0.65))

    assert approved == []
    assert len(rejected) == 5
    assert all(contact.status == ContactStatus.REJECTED for contact in rejected)
    assert {contact.score_reason for contact in rejected} == {"irrelevant_mailbox"}


def test_score_contact_rejects_generic_certified_email_even_on_mobility_page() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        role="International mobility call for staff",
        email="ateneo@pec.example.it",
        confidence=0.72,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "certified_generic_mailbox"


def test_score_contact_rejects_unscoped_external_erasmus_mailbox() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        email="erasmushe@external-provider.eu",
        confidence=0.68,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert "unscoped_external_contact" in (scored.score_reason or "")


def test_score_contact_rejects_alumni_mailbox_from_generic_contact_page() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contact = Contact(
        institution_id="inst-1",
        email="alumni@example.ac.uk",
        role="International students Accommodation Alumni and donors",
        confidence=0.72,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_rejects_external_document_credit_contact() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contact = Contact(
        institution_id="inst-1",
        email="sales@stockphotos.example",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/documents/international/global-engagement.pdf",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="Stock photo credit Stock Photos Ltd sales@stockphotos.example",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "external_document_contact"


def test_score_contact_rejects_placeholder_email_from_auth_shell() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        email="mario.rossi@example.it",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url=(
                    "https://idp.example.it/adfs/ls?wa=wsignin1.0"
                    "&wctx=https%3A%2F%2Fintranet.example.it%2FPagine%2FProgrammaTeachingStaffMobility.aspx"
                ),
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="mario.rossi@example.it",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "auth_shell_page"


def test_score_contact_accepts_relevant_global_partnership_mailbox() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    contact = Contact(
        institution_id="inst-1",
        role="International Partnerships Office",
        email="international.partnerships@example.ac.uk",
        confidence=0.68,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.contact_type == ContactType.PARTNERSHIPS


def test_score_contact_treats_ac_uk_institution_name_alias_as_domain_match() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Liverpool",
        homepage_url="https://www.liv.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        role="International Partnership Manager",
        email="xfwu@liverpool.ac.uk",
        confidence=0.68,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "domain_match" in (scored.score_reason or "")
    assert "domain_mismatch" not in (scored.score_reason or "")


def test_score_contact_keeps_unrelated_external_domain_mismatch() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Manchester",
        homepage_url="https://www.manchester.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        role="International Partnerships Office",
        email="contact@uominnovationfactory.com",
        confidence=0.68,
        cleanup_flags=["generic_inbox"],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert "domain_mismatch" in (scored.score_reason or "")


def test_score_contact_accepts_italian_internationalization_context() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        role="Coordinatori di Area per l'Internazionalizzazione e rapporti internazionali",
        email="relint@example.it",
        confidence=0.68,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.contact_type in {ContactType.PARTNERSHIPS, ContactType.GENERIC_INTERNATIONAL}


def test_score_contact_salvages_italian_mobility_student_mailbox_from_noisy_page() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        email="sportellomobstud@example.it",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://example.it/internazionale/outgoing",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet=(
                    "Application information. Settore Sportello per la Mobilità "
                    "Internazionale sportellomobstud@example.it"
                ),
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "irrelevant_scope" not in (scored.score_reason or "")


def test_score_contact_uses_relevant_source_url_when_snippet_has_boilerplate() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        email="fabio.guidetti@example.it",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url=(
                    "https://example.it/ateneo/rapporti-internazionali/"
                    "coordinatori-di-area-per-linternazionalizzazione/"
                ),
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="privacy cookie fabio.guidetti@example.it",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED


def test_score_contact_penalizes_weak_document_only_context() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    contact = Contact(
        institution_id="inst-1",
        email="urp@example.it",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url="https://example.it/docs/international-student-guide.pdf",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="urp@example.it",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert "weak_document_context" in (scored.score_reason or "")


def test_rank_contacts_for_output_prefers_same_domain_relevant_contacts() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.it")
    external = Contact(
        institution_id="inst-1",
        email="global.partner@partner.edu",
        role="International partner office",
        confidence=1.0,
        contact_type=ContactType.GLOBAL_ENGAGEMENT,
    )
    internal = Contact(
        institution_id="inst-1",
        email="erasmus@example.it",
        role="Erasmus mobility office",
        confidence=0.95,
        contact_type=ContactType.GENERIC_INTERNATIONAL,
    )

    ranked = rank_contacts_for_output(institution, [external, internal])

    assert ranked == [internal, external]
