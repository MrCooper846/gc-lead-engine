from __future__ import annotations

from gc_lead_engine.models import AgentPolicy, EvidenceType, FetchedPage, Institution
from gc_lead_engine.tools.contact_extract import extract_contacts_from_page, normalize_email


def test_normalize_email() -> None:
    assert normalize_email(" MailTo:Person@Example.ac.uk?subject=Hi ") == "person@example.ac.uk"
    assert normalize_email("u003eurp@example.ac.uk") == "urp@example.ac.uk"
    assert normalize_email("bad value") == ""


def test_extract_contacts_from_mailto_and_visible_email() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/international",
        final_url="https://example.ac.uk/international",
        success=True,
        html="""
        <a href="mailto:global@example.ac.uk">Global Office</a>
        <p>Director of International Partnerships: alex.example@example.ac.uk +44 20 1234 5678</p>
        """,
        text="Director of International Partnerships: alex.example@example.ac.uk +44 20 1234 5678",
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )
    by_email = {contact.email: contact for contact in contacts}

    assert set(by_email) == {"global@example.ac.uk", "alex.example@example.ac.uk"}
    assert by_email["global@example.ac.uk"].evidence[0].evidence_type == EvidenceType.MAILTO
    assert by_email["global@example.ac.uk"].cleanup_flags == []
    assert by_email["alex.example@example.ac.uk"].role
    assert by_email["alex.example@example.ac.uk"].phone == "+44 20 1234 5678"
    assert by_email["alex.example@example.ac.uk"].evidence


def test_extract_obfuscated_email_marks_recovery() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/contact",
        final_url="https://example.ac.uk/contact",
        success=True,
        text="International office: international [at] example [dot] ac [dot] uk",
    )

    [contact] = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    assert contact.email == "international@example.ac.uk"
    assert "obfuscation_recovered" in contact.cleanup_flags
    assert contact.evidence[0].evidence_type == EvidenceType.OBFUSCATED_EMAIL


def test_extract_contacts_from_encoded_html_and_javascript_strings() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/international",
        final_url="https://example.ac.uk/international",
        success=True,
        html="""
        <div data-contact="international&#64;example.ac.uk">International Office</div>
        <script>const email = "erasmus\\u0040example.ac.uk";</script>
        <a href="/contact?email=partnerships%40example.ac.uk">Partnership contacts</a>
        """,
        text="International Office",
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    by_email = {contact.email: contact for contact in contacts}
    assert {
        "international@example.ac.uk",
        "erasmus@example.ac.uk",
        "partnerships@example.ac.uk",
    }.issubset(by_email)
    assert by_email["international@example.ac.uk"].evidence[0].extraction_method == "decoded_html_regex"
    assert by_email["erasmus@example.ac.uk"].evidence[0].extraction_method == "decoded_html_regex"


def test_extract_contacts_handles_deeply_nested_html_without_recursion_error() -> None:
    nested = "International Office <a href='mailto:global@example.ac.uk'>global@example.ac.uk</a>"
    for _ in range(1200):
        nested = f"<div>{nested}</div>"
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/international",
        final_url="https://example.ac.uk/international",
        success=True,
        html=nested,
        text="International Office global@example.ac.uk",
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    assert {contact.email for contact in contacts} == {"global@example.ac.uk"}


def test_extracts_name_and_role_from_staff_card_heading() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global-team",
        final_url="https://example.ac.uk/global-team",
        success=True,
        html="""
        <article>
          <h3>Dr Jane Smith</h3>
          <p>Director of Global Engagement</p>
          <p>Email: <a href="mailto:jane.smith@example.ac.uk">jane.smith@example.ac.uk</a></p>
        </article>
        """,
        text="Dr Jane Smith Director of Global Engagement jane.smith@example.ac.uk",
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    contact = {item.email: item for item in contacts}["jane.smith@example.ac.uk"]
    assert contact.name == "Dr Jane Smith"
    assert contact.role == "Director of Global Engagement"


def test_extracts_name_after_role_from_br_separated_card() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global-team",
        final_url="https://example.ac.uk/global-team",
        success=True,
        html="""
        <p><strong>Head of Global Partnerships (Europe)</strong><br>
        Claire Example<br>
        Email: <a href="mailto:c.example@example.ac.uk">c.example@example.ac.uk</a></p>
        """,
        text="Head of Global Partnerships Claire Example c.example@example.ac.uk",
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    contact = {item.email: item for item in contacts}["c.example@example.ac.uk"]
    assert contact.name == "Claire Example"
    assert contact.role == "Head of Global Partnerships (Europe)"


def test_extracts_name_from_prose_before_email() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/partnerships",
        final_url="https://example.ac.uk/partnerships",
        success=True,
        text=(
            "If you wish to discuss collaborations and partnerships, please contact "
            "Dr Anna Cupani (a.cupani@example.ac.uk)."
        ),
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    contact = {item.email: item for item in contacts}["a.cupani@example.ac.uk"]
    assert contact.name == "Dr Anna Cupani"
    assert "partnerships" in (contact.role or "").lower()


def test_extracts_closest_matching_name_when_sentence_has_multiple_emails() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/partnerships",
        final_url="https://example.ac.uk/partnerships",
        success=True,
        text=(
            "If you wish to discuss collaborations and partnerships, please contact "
            "Dr Anna Cupani (a.cupani@example.ac.uk) and Prof Paul Taylor "
            "(p.taylor@example.ac.uk)."
        ),
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )
    by_email = {item.email: item for item in contacts}

    assert by_email["a.cupani@example.ac.uk"].name == "Dr Anna Cupani"
    assert by_email["p.taylor@example.ac.uk"].name == "Prof Paul Taylor"


def test_does_not_promote_title_case_phrase_as_name_when_email_disagrees() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/research",
        final_url="https://example.ac.uk/research",
        success=True,
        html="""
        <p>Past Research Seed Funds</p>
        <p>International partnerships contact:
        <a href="mailto:kerry.mcelroy@example.ac.uk">kerry.mcelroy@example.ac.uk</a></p>
        """,
        text="Past Research Seed Funds International partnerships contact kerry.mcelroy@example.ac.uk",
    )

    contacts = extract_contacts_from_page(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        page,
        AgentPolicy(),
    )

    assert {item.email: item for item in contacts}["kerry.mcelroy@example.ac.uk"].name is None


def test_extract_person_without_email_only_when_policy_allows() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/people",
        success=True,
        text="Alex Example is Director of International Partnerships and works with global partners.",
    )
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")

    assert extract_contacts_from_page(institution, page, AgentPolicy(allow_email_inference=False)) == []

    contacts = extract_contacts_from_page(institution, page, AgentPolicy(allow_email_inference=True))

    assert contacts
    assert contacts[0].candidate_status == "person_without_email"
    assert contacts[0].email is None
