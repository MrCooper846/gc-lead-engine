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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="info@example.ac.uk",
        role="info",
        confidence=0.55,
        cleanup_flags=["generic_inbox"],
    )

    approved, rejected = score_contacts(
        institution, [contact], AgentPolicy(min_contact_confidence=0.65)
    )

    assert approved == []
    assert rejected[0].status == ContactStatus.REJECTED
    assert "unscoped_generic_inbox" in (rejected[0].score_reason or "")


def test_score_contact_rejects_library_service_mailbox_even_on_contact_page() -> None:
    institution = Institution(
        id="inst-1", name="Aston University", homepage_url="https://www.aston.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        role="International Office",
        email="libraryandlearning@aston.ac.uk",
        confidence=0.9,
        source_urls=["https://www.aston.ac.uk/about/visit/contact"],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_penalizes_page_heading_as_person_name() -> None:
    institution = Institution(
        id="inst-1", name="Aston University", homepage_url="https://www.aston.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="English Language Requirements",
        email="abs_exchange@aston.ac.uk",
        confidence=0.75,
        source_urls=["https://www.aston.ac.uk/international/erasmus/incoming-exchange"],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert "page_heading_as_name" in (scored.score_reason or "")


def test_score_contact_rejects_hr_service_contact_near_international_office_text() -> None:
    institution = Institution(
        id="inst-1", name="Aston University", homepage_url="https://www.aston.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Ifrah Jabeen",
        role="Academic Services, Admissions, Recruitment and Outreach and International Office",
        email="i.jabeen3@aston.ac.uk",
        confidence=0.9,
        evidence=[
            ContactEvidence(
                source_url="https://www.aston.ac.uk/staff-public/hr/hr-contacts",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="html_regex",
                snippet="Ifrah Jabeen, HR Assistant - Student Placement",
                confidence=0.9,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_hr_contact"


def test_score_contact_rejects_historical_project_contact() -> None:
    institution = Institution(
        id="inst-1", name="Aston University", homepage_url="https://www.aston.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Selena Teeling",
        email="s.teeling@aston.ac.uk",
        confidence=0.9,
        evidence=[
            ContactEvidence(
                source_url="https://www.aston.ac.uk/international/global-engagement/british-council-creative-spark",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="visible_regex",
                snippet=(
                    "Project dates 2 November 2018 - 30 June 2022. Grant: 114657. "
                    "Project contacts at Aston University Geoff Parkes and Selena Teeling s.teeling@aston.ac.uk"
                ),
                confidence=0.9,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_project_contact"


def test_score_contact_rejects_roleless_ask_mailbox_even_on_relevant_page() -> None:
    institution = Institution(
        id="inst-1", name="Aston University", homepage_url="https://www.aston.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="ask@aston.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.aston.ac.uk/international/international-partnerships",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="International partnerships ask@aston.ac.uk",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_keeps_roleless_international_enquiries_mailbox() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="international-enquiries@example.ac.uk",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/international/contact",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="International enquiries international-enquiries@example.ac.uk",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED


def test_inferred_email_requires_review() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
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

    approved, rejected = score_contacts(
        institution, contacts, AgentPolicy(min_contact_confidence=0.65)
    )

    assert approved == []
    assert len(rejected) == 5
    assert all(contact.status == ContactStatus.REJECTED for contact in rejected)
    assert {contact.score_reason for contact in rejected} == {"irrelevant_mailbox"}


def test_score_contact_rejects_generic_certified_email_even_on_mobility_page() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
    contact = Contact(
        institution_id="inst-1",
        email="erasmushe@external-provider.eu",
        confidence=0.68,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert "unscoped_external_contact" in (scored.score_reason or "")


def test_score_contact_rejects_alumni_mailbox_from_generic_contact_page() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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


def test_score_contact_accepts_korean_oia_mailbox_and_context() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.kr"
    )
    contact = Contact(
        institution_id="inst-1",
        role="Office of International Affairs",
        email="oia@example.ac.kr",
        confidence=0.68,
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.contact_type == ContactType.GLOBAL_ENGAGEMENT


def test_score_contact_rejects_roleless_regex_email_without_relevant_mailbox() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.kr"
    )
    contact = Contact(
        institution_id="inst-1",
        email="random.person@example.ac.kr",
        confidence=0.74,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.kr/international/news",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_regex",
                snippet="International program notice random.person@example.ac.kr",
                confidence=0.74,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert "unscoped_roleless_email" in (scored.score_reason or "")
    assert "weak_regex_only" in (scored.score_reason or "")


def test_score_contact_rejects_public_relations_mailbox_even_near_international_text() -> None:
    institution = Institution(
        id="inst-1", name="Kookmin University", homepage_url="https://kookmin.ac.kr"
    )
    contact = Contact(
        institution_id="inst-1",
        email="kookminpr@kookmin.ac.kr",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://english.kookmin.ac.kr/kookmin/people/694",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_regex",
                snippet="Director International Affairs kookminpr@kookmin.ac.kr",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_rejects_machine_generated_mailbox_alias() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="44b6276a8fdc4bd786262eb5308d24e2@example.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/study/international/meet-our-team",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_regex",
                snippet="International recruitment 44b6276a8fdc4bd786262eb5308d24e2@example.ac.uk",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "machine_generated_mailbox"


def test_score_contact_keeps_roleless_korean_oia_mailbox() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.kr"
    )
    contact = Contact(
        institution_id="inst-1",
        email="oia@example.ac.kr",
        confidence=0.74,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.kr/oia",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Office of International Affairs oia@example.ac.kr",
                confidence=0.74,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED


def test_score_contact_uses_relevant_source_url_when_snippet_has_boilerplate() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.it"
    )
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


def test_rank_contacts_for_output_prefers_partnership_and_mobility_over_roleless_admissions_people() -> (
    None
):
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    admissions_person = Contact(
        institution_id="inst-1",
        name="Alex Example",
        email="alex.example@example.ac.uk",
        confidence=1.0,
        contact_type=ContactType.INTERNATIONAL_ADMISSIONS,
    )
    articulation = Contact(
        institution_id="inst-1",
        email="articulation@example.ac.uk",
        confidence=0.83,
        contact_type=ContactType.PARTNERSHIPS,
    )
    study_abroad = Contact(
        institution_id="inst-1",
        email="studyabroad@example.ac.uk",
        confidence=0.9,
        contact_type=ContactType.GENERIC_INTERNATIONAL,
    )

    ranked = rank_contacts_for_output(
        institution,
        [admissions_person, articulation, study_abroad],
    )

    assert ranked == [study_abroad, articulation, admissions_person]


def test_score_contact_rejects_named_student_lead_without_email() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="MSc International Relations Student",
        confidence=0.8,
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.confidence == 0.0
    assert scored.score_reason == "student_person_contact"


def test_score_contact_keeps_student_recruitment_staff_role_without_email() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="International Student Recruitment Officer",
        confidence=0.8,
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.QUALIFIED
    assert "senior_role" in (scored.score_reason or "")


def test_score_contact_rejects_school_outreach_mailbox_on_partnership_page() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="schoolsandcolleges@example.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/about-us/partnerships/gallery",
                evidence_type=EvidenceType.PAGE_TEXT,
                extraction_method="llm_contact_extraction",
                snippet="Contact schoolsandcolleges@example.ac.uk to book your school for outreach days.",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_rejects_school_partnership_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="South Thames College",
        homepage_url="https://www.south-thames.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="schoolspartnership@stcg.ac.uk",
        confidence=0.78,
        evidence=[
            ContactEvidence(
                source_url="https://stcg.ac.uk/contact/further-contacts-stc",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet="Schools partnership schoolspartnership@stcg.ac.uk",
                confidence=0.78,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "schools_liaison_mailbox"


def test_score_contact_rejects_academic_school_service_mailbox() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="csad@example.ac.uk",
        role="For international student enquiries, please contact our International Office on",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/about/contact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="email_context_window",
                snippet=(
                    "Academic Schools Cardiff School of Art & Design Email: "
                    "csad@example.ac.uk Tel: 029 2020 5898"
                ),
                confidence=0.76,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "academic_school_service_mailbox"


def test_score_contact_rejects_generic_executive_quote_without_email() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Professor David Mba",
        role="Vice Chancellor",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/about-us/partnerships/knowledge-quarter",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="This collaboration is a statement of intent.",
                confidence=0.85,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "generic_executive_without_email"


def test_score_contact_keeps_scoped_international_executive_without_email() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Dr Esther Wilkinson",
        role="Vice Chancellor (China Programmes)",
        confidence=0.8,
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.score_reason != "generic_executive_without_email"
    assert "insufficient_relevant_scope" in (scored.score_reason or "")


def test_score_contact_rejects_project_academic_without_email_on_partnership_story() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Professor Stephanie Example",
        role="Lead Academic",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/collaborate/global-bu/international-partnerships/project-story",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="The partnership is steered by lead academic Professor Stephanie Example.",
                confidence=0.85,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "project_academic_without_email"


def test_score_contact_rejects_project_challenge_owner_without_email_on_partnership_story() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Chris Courage",
        role="Challenge Owner",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/collaborate/global-bu/international-partnerships/challenge",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="Chris Courage Challenge Owner",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "project_academic_without_email"


def test_score_contact_rejects_generic_registration_mailbox() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="General Registration Guidance",
        role="Admissions Office",
        email="registration@example.ac.uk",
        confidence=0.93,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/international/visas-and-immigration/registration",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="heading_sibling",
                snippet="General Registration Guidance eVision Registration Task",
                confidence=0.93,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "generic_admissions_mailbox"


def test_score_contact_rejects_generic_admissions_mailbox_on_course_page() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        role="Admissions Office",
        email="admissions@example.ac.uk",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/study/courses/global-challenges",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="contact the Admissions Office",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "generic_admissions_mailbox"


def test_score_contact_rejects_short_admit_mailbox_on_broad_contact_page() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        email="pgadmit@example.ac.uk",
        confidence=0.82,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/about/contact-us",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Postgraduate admissions enquiries pgadmit@example.ac.uk",
                confidence=0.82,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "generic_admissions_mailbox"


def test_score_contact_rejects_postgraduate_taught_admissions_mailbox() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        role="Director",
        email="pgtadmissions@example.ac.uk",
        confidence=0.82,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/postgraduate-taught/meet-us",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Email the Postgraduate Taught Admissions Team at pgtadmissions@example.ac.uk",
                confidence=0.82,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "generic_admissions_mailbox"


def test_score_contact_rejects_academic_profile_with_international_discipline_context() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        role="Head of",
        email="stefano.pagliari.1@example.ac.uk",
        confidence=0.76,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/about/people/academics/stefano-pagliari",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="email_context_window",
                snippet=(
                    "Dr Stefano Pagliari Head of Department, International Politics; "
                    "Reader in International Politics School of Policy & Global Affairs"
                ),
                confidence=0.76,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_academic_profile"


def test_score_contact_rejects_academic_quality_governance_feedback_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="quality-policyandgovernance@example.ac.uk",
        confidence=0.82,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/aqs/codes-of-practice/collaborative-partnerships",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet=(
                    "Please send feedback on this Code of Practice for Collaborative "
                    "Partnerships to quality-policyandgovernance@example.ac.uk."
                ),
                confidence=0.82,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "academic_quality_governance_contact"


def test_score_contact_rejects_international_student_loans_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        role="Officer",
        email="usloans@example.ac.uk",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international-students/my-finances",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Email the North American Loans Officer for tuition fee confirmation forms.",
                confidence=0.85,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_rejects_generic_international_mailbox_on_immigration_page() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="international@example.ac.uk",
        confidence=0.82,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/immigration-and-visas",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Contact international@example.ac.uk for immigration and visa enquiries.",
                confidence=0.82,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "immigration_or_visa_contact"


def test_score_contact_rejects_research_integrity_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        role="Pro-Vice-Chancellor for Research and Knowledge Exchange",
        email="researchintegrity@example.ac.uk",
        confidence=0.88,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/research/research-integrity/contact-us",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Contact researchintegrity@example.ac.uk for research integrity matters.",
                confidence=0.88,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_research_contact"


def test_score_contact_rejects_research_centre_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="ccse@example.ac.uk",
        confidence=0.83,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/research/centres-and-institutes/example-centre/contact-us",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                snippet="Contact the research centre at ccse@example.ac.uk.",
                confidence=0.83,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_research_contact"


def test_score_contact_rejects_international_student_advice_support_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="internationaladvice@example.ac.uk",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/contact-us/key-contacts",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet=(
                    "Disability support Email: disability@example.ac.uk "
                    "International students Email: internationaladvice@example.ac.uk "
                    "Mental Health Email: mentalhealth@example.ac.uk"
                ),
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "international_student_advice_contact"


def test_score_contact_rejects_compact_international_student_advice_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="intstudentadvice@example.ac.uk",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/support/fees-and-finance/contact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet=(
                    "If you have difficulties paying your fees or have VISA queries, "
                    "please contact the Global Engagement Welfare Team: intstudentadvice@example.ac.uk"
                ),
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "international_student_advice_contact"


def test_score_contact_rejects_external_generic_partner_info_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Faq Items",
        email="info@partner-college.org",
        confidence=0.82,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/partnerships/our-global-network",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="llm_contact_extraction",
                snippet="Partner College FAQ Items info@partner-college.org",
                confidence=0.82,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "page_heading_as_name"


def test_score_contact_rejects_external_partner_executive_without_email() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Dr Richa Arora",
        role="COO & Head of Institution",
        confidence=0.86,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/our-partnerships",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="Dr Richa Arora COO & Head of Institution, RAK Campus",
                confidence=0.86,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "external_partner_person_without_email"


def test_score_contact_rejects_external_partner_professor_without_email() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Professor Masanori Ito",
        role="Professor",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/our-partnerships",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="Professor Masanori Ito, partner university academic contact",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "external_partner_person_without_email"


def test_score_contact_rejects_executive_education_story_person_without_email() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Dr Leila Alinaghian",
        role="Director of the Full-time MBA and Associate Professor",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/som/press/new-international-partnership-to-benefit-mba-students",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="Dr Leila Alinaghian welcomed the new executive education partnership.",
                confidence=0.85,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "executive_education_story_person_without_email"


def test_score_contact_rejects_page_not_found_source_email() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="vwt@example.ac.uk",
        confidence=0.75,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/Page%20not%20found?item=%2finternational%2fcontact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="Footer contact vwt@example.ac.uk",
                confidence=0.75,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "page_not_found_source"


def test_score_contact_rejects_international_agent_hub_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="The Americas",
        role="Manager",
        email="americas@example.ac.uk",
        confidence=0.86,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/agent-hub",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="table_row",
                snippet="The Americas Manager americas@example.ac.uk",
                confidence=0.86,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "international_agent_contact"


def test_score_contact_rejects_internal_agent_portal_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Agents Portal Apply",
        email="international.agents@example.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/agents",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="html_card",
                snippet=(
                    "International Agents Portal. Existing BCU agents can obtain their login "
                    "details by emailing international.agents@example.ac.uk. Apply to become "
                    "a BCU International Agent. Agent Authority Form Procedure."
                ),
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "page_heading_as_name"


def test_score_contact_rejects_business_school_professor_profile_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Professor Constantinos Alexiou Contact",
        email="constantinos.alexiou@example.ac.uk",
        confidence=0.83,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/som/people/professor-constantinos-alexiou",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="email_context_window",
                snippet="Professor Constantinos Alexiou, School of Management, contact email.",
                confidence=0.83,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_academic_profile"


def test_score_contact_rejects_research_graduate_school_service_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="gradschool@example.ac.uk",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/contact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="Postgraduate Research Enquiries Email: gradschool@example.ac.uk",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_research_contact"


def test_score_contact_rejects_research_training_service_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="rise@example.ac.uk",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/research/research-environment/research-and-innovation-development-programme",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="Research Training in ITrent. For enquiries, contact rise@example.ac.uk.",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_research_contact"


def test_score_contact_rejects_search_result_sourced_staff_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Health Dr Heather Baglee",
        role="Director",
        email="h.baglee@example.ac.uk",
        confidence=0.93,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/search?query=Dr+Heather+Baglee+Director+for",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="email_context_window",
                snippet="Course Director School of Health h.baglee@example.ac.uk",
                confidence=0.93,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "search_result_source_contact"


def test_score_contact_rejects_global_village_student_ambassador_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Moira Samson Get",
        email="m.l.samson@example.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international-students/global-village",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="html_card",
                snippet="Read her Q&A. Get in touch to know more about her student experience.",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "student_ambassador_contact"


def test_score_contact_rejects_non_person_emailless_blog_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Suzhou and Hong Kong",
        role="International Partnerships",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/blogs/school-of-health/forging-international-partnerships",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="llm_contact_extraction",
                snippet="Forging international partnerships for the School of Health",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "non_person_emailless_contact"


def test_score_contact_rejects_short_unscoped_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="vwt@example.ac.uk",
        confidence=0.75,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/partnerships",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="Unscoped footer email vwt@example.ac.uk",
                confidence=0.75,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_rejects_federal_aid_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Before You Arrive",
        email="federalaid@example.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/study/fees-funding/funding-north-americans/federal-loan-guidance",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="Federal Aid correspondence must be directed to federalaid@example.ac.uk.",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_rejects_webteam_meta_author_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="webteam@example.ac.uk",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/about/internationalpartnerships",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_regex",
                snippet='<meta name="author" content="webteam@example.ac.uk"> International partnerships',
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "irrelevant_mailbox"


def test_score_contact_clears_institution_name_from_generic_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Birmingham City University",
        homepage_url="https://www.bcu.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Birmingham City University",
        email="international.enquiries@bcu.ac.uk",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://www.bcu.ac.uk/international/contact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet="International/EU prospective student enquiries international.enquiries@bcu.ac.uk",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.name is None
    assert "has_name" not in (scored.score_reason or "")


def test_score_contact_clears_malformed_name_but_keeps_useful_role_email() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Bristol",
        homepage_url="https://www.bristol.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name=". Inbound Study Abroad",
        role="Centre for Study Abroad team",
        email="cfsa-inbound@bristol.ac.uk",
        confidence=0.72,
        evidence=[
            ContactEvidence(
                source_url="https://www.bristol.ac.uk/international/contact",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet="Inbound Study Abroad Centre for Study Abroad team cfsa-inbound@bristol.ac.uk",
                confidence=0.72,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.name is None
    assert "malformed_name_removed" in scored.cleanup_flags
    assert "has_name" not in (scored.score_reason or "")


def test_score_contact_rejects_malformed_roleless_name_with_email() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Bristol",
        homepage_url="https://www.bristol.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Transfer Plan. If",
        email="global-transfer-student@bristol.ac.uk",
        confidence=0.73,
        evidence=[
            ContactEvidence(
                source_url="https://www.bristol.ac.uk/international/global-transfer-programme/contact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet="Transfer Plan. If you need help email global-transfer-student@bristol.ac.uk",
                confidence=0.73,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "malformed_contact_name"


def test_score_contact_rejects_relevant_mailbox_on_unapproved_alternate_domain() -> None:
    institution = Institution(
        id="inst-1",
        name="Cardiff University",
        homepage_url="https://www.cardiff.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Tîm Partneriaethau Rhyngwladol",
        email="internationalpartnershipsandvisits@caerdydd.ac.uk",
        confidence=0.95,
        evidence=[
            ContactEvidence(
                source_url="https://www.cardiff.ac.uk/cy/global/global-partnerships/xiamen-university",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet="Tîm Partneriaethau Rhyngwladol internationalpartnershipsandvisits@caerdydd.ac.uk",
                confidence=0.95,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason == "unapproved_alternate_domain"


def test_score_contact_penalizes_external_generic_inbox_without_page_heading_name() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="info@partner-college.org",
        confidence=0.82,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/international/partnerships/our-global-network",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="International partnerships partner information info@partner-college.org",
                confidence=0.82,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.REJECTED
    assert scored.score_reason in {"external_generic_inbox", "irrelevant_mailbox"}


def test_score_contact_keeps_people_page_international_partnerships_office_contact() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://www.example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        role="International Partnerships Manager",
        email="alex.example@example.ac.uk",
        confidence=0.85,
        evidence=[
            ContactEvidence(
                source_url="https://www.example.ac.uk/about/people/academics/alex-example",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="table_row",
                snippet="International Partnerships Manager, International Partnerships Team",
                confidence=0.85,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.score_reason != "irrelevant_academic_profile"


def test_score_contact_keeps_scoped_partnership_staff_without_email() -> None:
    institution = Institution(
        id="inst-1", name="Example University", homepage_url="https://example.ac.uk"
    )
    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="International Partnerships Development Manager",
        confidence=0.8,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/international/meet-the-partnerships-team",
                evidence_type=EvidenceType.STAFF_PROFILE,
                extraction_method="table_row",
                snippet="Alex Example International Partnerships Development Manager",
                confidence=0.8,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy.deep_probe())

    assert scored.score_reason != "project_academic_without_email"
    assert scored.status == ContactStatus.QUALIFIED


def test_score_contact_keeps_international_recruitment_contact_with_support_context() -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        name="Jake Duffin",
        role="Associate Director of International Recruitment",
        email="jake.duffin@example.ac.uk",
        confidence=0.9,
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/global/contact",
                evidence_type=EvidenceType.STAFF_PROFILE,
                snippet=(
                    "Associate Director of International Recruitment Jake Duffin "
                    "jake.duffin@example.ac.uk Department support contact"
                ),
                extraction_method="table_row",
                confidence=0.9,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.contact_type == ContactType.INTERNATIONAL_ADMISSIONS


def test_score_contact_keeps_external_agent_on_official_recruitment_listing() -> None:
    institution = Institution(
        id="inst-1",
        name="Wrexham University",
        homepage_url="https://wrexham.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="rejulesh@globalstudylink.co.uk",
        phone="02038568180",
        confidence=0.62,
        evidence=[
            ContactEvidence(
                source_url="https://wrexham.ac.uk/international-students/international-recruitment-offices",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet=(
                    "International Recruitment Offices. Agents are paid by the University for "
                    "recruiting students. Global Study Link Phone: 02038568180 "
                    "Email: rejulesh@globalstudylink.co.uk"
                ),
                confidence=0.62,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert scored.contact_type == ContactType.INTERNATIONAL_ADMISSIONS
    assert "official_recruitment_listing" in (scored.score_reason or "")
    assert "unscoped_external_contact" not in (scored.score_reason or "")


def test_score_contact_keeps_external_agent_on_redirected_ac_uk_representative_page() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Worcester",
        homepage_url="https://www.worcester.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="hanoi@isc-intake.com",
        phone="+84 024 3941 1906",
        confidence=0.62,
        evidence=[
            ContactEvidence(
                source_url="https://www.worc.ac.uk/study/International/local-representatives-near-you.aspx",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet=(
                    "English Requirements Vietnam Local Representatives Hanoi - ISC Education "
                    "Phone: +84 024 3941 1906 Email: hanoi@isc-intake.com"
                ),
                confidence=0.62,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "official_recruitment_listing" in (scored.score_reason or "")
    assert scored.score_reason != "irrelevant_scope"


def test_score_contact_keeps_external_agent_on_official_country_page() -> None:
    institution = Institution(
        id="inst-1",
        name="Oxford Brookes University",
        homepage_url="https://www.brookes.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="jeddah@visionedu.co.uk",
        phone="+966 12 123 4567",
        confidence=0.62,
        evidence=[
            ContactEvidence(
                source_url="https://www.brookes.ac.uk/study/international-students/your-country/saudi-arabia",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet=(
                    "Global Vision for Academic Services Office No. 1 Jeddah "
                    "Email: jeddah@visionedu.co.uk"
                ),
                confidence=0.62,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "official_recruitment_listing" in (scored.score_reason or "")
    assert "unscoped_external_contact" not in (scored.score_reason or "")


def test_score_contact_keeps_sparse_external_agent_on_official_country_page() -> None:
    institution = Institution(
        id="inst-1",
        name="Oxford Brookes University",
        homepage_url="https://www.brookes.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="rawalpindi@gostudyin.com",
        phone="+92 51 4264181",
        confidence=0.62,
        evidence=[
            ContactEvidence(
                source_url="https://www.brookes.ac.uk/study/international-students/your-country/pakistan",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet=(
                    "ASFE ARCADE 953 Ground Floor, Main Service Road West Islamabad Expressway, "
                    "Dhok Kala Khan, Rawalpindi, Pakistan Tel: +92 51 4264181 rawalpindi@gostudyin.com"
                ),
                confidence=0.62,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "official_recruitment_listing" in (scored.score_reason or "")
    assert scored.score_reason != "irrelevant_scope"


def test_score_contact_keeps_generic_external_agent_inbox_on_official_country_page() -> None:
    institution = Institution(
        id="inst-1",
        name="Oxford Brookes University",
        homepage_url="https://www.brookes.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="info@globalstudyuk.com",
        phone="+44 (0)20 7486 4762",
        confidence=0.62,
        cleanup_flags=["generic_inbox"],
        evidence=[
            ContactEvidence(
                source_url="https://www.brookes.ac.uk/study/international-students/your-country/other-countries",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet="Global Study +44 (0)20 7486 4762 info@globalstudyuk.com",
                confidence=0.62,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "scoped_generic_inbox" in (scored.score_reason or "")
    assert "unscoped_generic_inbox" not in (scored.score_reason or "")


def test_score_contact_keeps_external_agent_on_official_agents_page() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Buckingham",
        homepage_url="https://www.buckingham.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="andrew@globalstudyuk.com",
        phone="+44 020 7486 4762",
        confidence=0.62,
        evidence=[
            ContactEvidence(
                source_url="https://www.buckingham.ac.uk/international/agents",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_card",
                snippet=(
                    "Global Study UK Agent type: Representative "
                    "Email: andrew@globalstudyuk.com Tel: +44 020 7486 4762"
                ),
                confidence=0.62,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "official_recruitment_listing" in (scored.score_reason or "")
    assert "unscoped_external_contact" not in (scored.score_reason or "")


def test_score_contact_keeps_same_domain_international_team_on_official_contact_page() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Leeds",
        homepage_url="https://www.leeds.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="chinateam@leeds.ac.uk",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url="https://www.leeds.ac.uk/international-students/doc/international-students-contact-us",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet="China Based in Beijing and Chengdu. Email the China team at chinateam@leeds.ac.uk",
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "domain_match" in (scored.score_reason or "")
    assert scored.score_reason != "irrelevant_scope"


def test_score_contact_keeps_same_domain_business_partnership_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="University of Leeds",
        homepage_url="https://www.leeds.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="researchcollaboration@leeds.ac.uk",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url=(
                    "https://www.leeds.ac.uk/business-partnerships-access-expertise/"
                    "doc/access-innovate-uk-funding"
                ),
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="visible_regex",
                snippet=(
                    "Contact our team. To explore an opportunity, email the Innovation and "
                    "Business Development team at researchcollaboration@leeds.ac.uk"
                ),
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "domain_match" in (scored.score_reason or "")
    assert scored.score_reason != "irrelevant_scope"


def test_score_contact_keeps_same_domain_global_programmes_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="London School of Economics and Political Science",
        homepage_url="https://www.lse.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="e.gallacher@lse.ac.uk",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url="https://www.lse.ac.uk/study-at-lse/global-programmes",
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="html_regex",
                snippet='{"type":"_link","value":"e.gallacher@lse.ac.uk","properties":{"link":{"uri":"mailto:e.gallacher@lse.ac.uk"}}}',
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "domain_match" in (scored.score_reason or "")
    assert scored.score_reason != "irrelevant_scope"


def test_score_contact_keeps_same_domain_vc_international_scholarship_mailbox() -> None:
    institution = Institution(
        id="inst-1",
        name="Newcastle University",
        homepage_url="https://www.ncl.ac.uk",
    )
    contact = Contact(
        institution_id="inst-1",
        email="scholarship.applications@newcastle.ac.uk",
        confidence=0.68,
        evidence=[
            ContactEvidence(
                source_url=(
                    "https://www.ncl.ac.uk/undergraduate/fees-funding/"
                    "scholarships-bursaries/vc-international"
                ),
                evidence_type=EvidenceType.DIRECT_EMAIL,
                extraction_method="mailto",
                snippet=(
                    "How to apply Eligible candidates will automatically be awarded a "
                    "Vice-Chancellor's International Scholarship. Email: "
                    "scholarship.applications@newcastle.ac.uk"
                ),
                confidence=0.68,
            )
        ],
    )

    scored = score_contact(institution, contact, AgentPolicy(min_contact_confidence=0.65))

    assert scored.status == ContactStatus.QUALIFIED
    assert "domain_match" in (scored.score_reason or "")
    assert "irrelevant_mailbox" not in (scored.score_reason or "")
    assert scored.score_reason != "irrelevant_scope"
