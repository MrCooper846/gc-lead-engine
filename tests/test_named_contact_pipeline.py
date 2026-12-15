from __future__ import annotations

from gc_lead_engine.graph import nodes
from gc_lead_engine.models import AgentPolicy, ContactStatus, FetchedPage, Institution
from gc_lead_engine.tools.contact_extract import (
    email_matches_name,
    extract_contacts_from_page,
    extract_contacts_from_page_with_stats,
    extract_email,
    extract_person_blocks,
    extract_phone,
    extract_role,
    looks_like_person_name,
    role_relevance_score,
)
from gc_lead_engine.tools.scoring import score_contacts


def _institution() -> Institution:
    return Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")


def test_named_contact_extracted_from_staff_card_with_evidence() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global/team",
        final_url="https://example.ac.uk/global/team",
        success=True,
        html="""
        <div class="staff-card">
          <a href="/profiles/jane-smith"><h3>Dr Jane Smith</h3></a>
          <p>Director of International Partnerships</p>
          <p>jane.smith@example.ac.uk</p>
          <p>+44 20 7000 1234</p>
        </div>
        """,
        text="Dr Jane Smith Director of International Partnerships jane.smith@example.ac.uk +44 20 7000 1234",
    )

    contacts, stats = extract_contacts_from_page_with_stats(_institution(), page, AgentPolicy())
    contact = {item.email: item for item in contacts}["jane.smith@example.ac.uk"]

    assert contact.name == "Dr Jane Smith"
    assert contact.role == "Director of International Partnerships"
    assert contact.phone == "+44 20 7000 1234"
    assert contact.evidence
    assert "html_card" in {item.extraction_method for item in contact.evidence}
    assert stats.person_blocks_found >= 1
    assert stats.named_contacts_with_email >= 1


def test_named_contact_extracted_from_table_row() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/international/contacts",
        success=True,
        html="""
        <table>
          <tr><th>Name</th><th>Role</th><th>Email</th><th>Department</th></tr>
          <tr>
            <td>Alex Rivera</td>
            <td>International Recruitment Manager</td>
            <td>alex.rivera@example.ac.uk</td>
            <td>Global Office</td>
          </tr>
        </table>
        """,
        text="Alex Rivera International Recruitment Manager alex.rivera@example.ac.uk Global Office",
    )

    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())
    contact = {item.email: item for item in contacts}["alex.rivera@example.ac.uk"]

    assert contact.name == "Alex Rivera"
    assert contact.role == "International Recruitment Manager"
    assert contact.department == "Global Office"
    assert "table_row" in {item.extraction_method for item in contact.evidence}


def test_named_contact_table_rows_with_th_cells_keep_each_row_position() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/international/meet-the-partnerships-team",
        success=True,
        html="""
        <table>
          <thead>
            <tr><th>Name</th><th>Position</th><th>Email</th></tr>
            <tr>
              <th>Sergine Monple</th>
              <th>Director of Global Engagement</th>
              <th><a href="mailto:s.monple@example.ac.uk">s.monple@example.ac.uk</a></th>
            </tr>
            <tr>
              <th><a href="/international/staff-profile-of-caroline-pearson">Caroline Pearson</a></th>
              <th>Senior International Partnerships Development Officer</th>
              <th><a href="mailto:c.pearson@example.ac.uk">c.pearson@example.ac.uk</a></th>
            </tr>
            <tr>
              <th><a href="/international/staff-profile-of-rachel-wang">Rachel Wang</a></th>
              <th>Country Manager of China</th>
              <th><a href="mailto:r.wang@example.ac.uk">r.wang@example.ac.uk</a></th>
            </tr>
          </thead>
        </table>
        """,
        text=(
            "Sergine Monple Director of Global Engagement s.monple@example.ac.uk "
            "Caroline Pearson Senior International Partnerships Development Officer c.pearson@example.ac.uk "
            "Rachel Wang Country Manager of China r.wang@example.ac.uk"
        ),
    )

    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())
    by_email = {item.email: item for item in contacts}

    assert (
        by_email["c.pearson@example.ac.uk"].role
        == "Senior International Partnerships Development Officer"
    )
    assert by_email["r.wang@example.ac.uk"].role == "Country Manager of China"


def test_named_contact_extracted_from_heading_sibling_structure() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/people",
        success=True,
        html="""
        <section>
          <h3>Professor Maya Chen</h3>
          <p>Head of Global Engagement</p>
          <p>Email: <a href="mailto:maya.chen@example.ac.uk">maya.chen@example.ac.uk</a></p>
        </section>
        """,
        text="Professor Maya Chen Head of Global Engagement maya.chen@example.ac.uk",
    )

    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())
    contact = {item.email: item for item in contacts}["maya.chen@example.ac.uk"]

    assert contact.name == "Professor Maya Chen"
    assert contact.role == "Head of Global Engagement"
    assert "heading_sibling" in {item.extraction_method for item in contact.evidence}


def test_email_context_window_extracts_nearby_name_and_role() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/partnerships",
        success=True,
        text=(
            "For international partnerships in the Gulf region, contact "
            "Dr Sam Patel, Global Partnerships Manager, at sam.patel@example.ac.uk."
        ),
    )

    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())
    contact = {item.email: item for item in contacts}["sam.patel@example.ac.uk"]

    assert contact.name == "Dr Sam Patel"
    assert "Global Partnerships Manager" in (contact.role or "")
    assert "email_context_window" in {item.extraction_method for item in contact.evidence}


def test_irrelevant_academic_staff_page_does_not_promote_team_names() -> None:
    html = """
    <div class="staff-card">
      <h3>Research Team</h3>
      <p>Department of Physics</p>
      <p>physics@example.ac.uk</p>
    </div>
    <div class="staff-card">
      <h3>Course Enquiries</h3>
      <p>Undergraduate teaching office</p>
      <p>courses@example.ac.uk</p>
    </div>
    """

    blocks = extract_person_blocks(html=html, text="", source_url="https://example.ac.uk/physics")
    assert all(block.name is None or looks_like_person_name(block.name) for block in blocks)
    assert not any(block.name in {"Research Team", "Course Enquiries"} for block in blocks)


def test_acronym_profile_links_are_not_treated_as_people() -> None:
    html = """
    <div class="people-list">
      <a href="/research/arc">UCL ARC</a>
      <span>Creative partnerships with commercial organisations</span>
    </div>
    <div class="people-list">
      <span>Secretary</span>
      <a href="/staff/rachel-port">Rachel Port</a>
      <span>Global Engagement office</span>
    </div>
    """

    blocks = extract_person_blocks(html=html, text="", source_url="https://example.ac.uk/global")

    assert "UCL ARC" not in {block.name for block in blocks}
    assert "Rachel Port" in {block.name for block in blocks}


def test_profile_link_without_email_creates_medium_low_named_candidate() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global/team",
        success=True,
        html="""
        <div class="people-list">
          <a href="/staff/lina-ahmed">Dr Lina Ahmed</a>
          <span>International Partnerships Officer</span>
        </div>
        """,
        text="Dr Lina Ahmed International Partnerships Officer",
    )

    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())
    [contact] = [item for item in contacts if item.name == "Dr Lina Ahmed"]

    assert contact.email is None
    assert contact.role == "International Partnerships Officer"
    assert 0.35 <= contact.confidence < 0.65
    profile_evidence = [
        item for item in contact.evidence if item.extraction_method == "profile_link"
    ]
    assert profile_evidence
    assert profile_evidence[0].source_url.endswith("/staff/lina-ahmed")


def test_dedupe_merges_same_named_person_across_methods() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global/team",
        success=True,
        html="""
        <div class="staff-card">
          <h3>Dr Jane Smith</h3>
          <p>Director of International Partnerships</p>
          <a href="mailto:jane.smith@example.ac.uk">jane.smith@example.ac.uk</a>
        </div>
        """,
        text="Dr Jane Smith Director of International Partnerships jane.smith@example.ac.uk",
    )

    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())
    jane_contacts = [item for item in contacts if item.email == "jane.smith@example.ac.uk"]

    assert len(jane_contacts) == 1
    methods = {item.extraction_method for item in jane_contacts[0].evidence}
    assert {"html_card", "email_context_window", "mailto"}.issubset(methods)


def test_scoring_favours_international_admissions_recruitment_roles() -> None:
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/international/admissions",
        success=True,
        html="""
        <table>
          <tr><td>Amira Khan</td><td>International Admissions Officer</td><td>amira.khan@example.ac.uk</td></tr>
        </table>
        """,
        text="Amira Khan International Admissions Officer amira.khan@example.ac.uk",
    )
    contacts = extract_contacts_from_page(_institution(), page, AgentPolicy())

    approved, rejected = score_contacts(
        _institution(), contacts, AgentPolicy(min_contact_confidence=0.65)
    )

    assert rejected == []
    assert approved[0].status == ContactStatus.QUALIFIED
    assert "international_admissions" in (approved[0].score_reason or "")


def test_trace_counts_named_extraction_methods(monkeypatch) -> None:
    monkeypatch.delenv("GC_LEAD_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    page = FetchedPage(
        institution_id="inst-1",
        url="https://example.ac.uk/global/team",
        success=True,
        html="""
        <div class="staff-card">
          <h3>Dr Jane Smith</h3>
          <p>Director of International Partnerships</p>
          <a href="mailto:jane.smith@example.ac.uk">jane.smith@example.ac.uk</a>
        </div>
        """,
        text="Dr Jane Smith Director of International Partnerships jane.smith@example.ac.uk",
    )
    state = nodes.initialise_run(
        {
            "institution": _institution(),
            "policy": AgentPolicy(),
            "pages_to_extract": [page],
        }
    )

    state.update(nodes.extract_contacts_node(state))
    data = state["trace"][-1].data

    assert data["person_blocks_found"] >= 1
    assert data["named_contacts_created"] >= 1
    assert data["named_contacts_with_email"] >= 1
    assert data["extraction_method_counts"]["html_card"] >= 1


def test_helper_functions_are_conservative() -> None:
    assert looks_like_person_name("Dr Jane Smith")
    assert not looks_like_person_name("Research Team")
    assert extract_email("Email jane.smith@example.ac.uk") == "jane.smith@example.ac.uk"
    assert extract_phone("Tel +44 20 7000 1234") == "+44 20 7000 1234"
    assert extract_role("Director of International Recruitment jane.smith@example.ac.uk")
    assert role_relevance_score("International Recruitment Manager") > 0
    assert email_matches_name("jane.smith@example.ac.uk", "Dr Jane Smith")
