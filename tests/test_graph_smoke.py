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
    LLMExtractionAudit,
    PageVisit,
    RunMode,
    RunResult,
)
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.runtime import RuntimeContext
from gc_lead_engine.storage import LocalStorage
from gc_lead_engine.tools.contact_extract import ExtractionStats


def _llm_audit(index: int) -> LLMExtractionAudit:
    return LLMExtractionAudit(
        source_url=f"https://example.ac.uk/page-{index}",
        model="test-model",
        prompt_version="test",
        input_sha256=f"hash-{index}",
        prompt="Extract contacts",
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


def test_seed_success_with_emailless_leads_still_queues_deep_probe() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.seed(),
            "approved_contacts": [
                Contact(institution_id="inst-1", email="global@example.ac.uk", confidence=0.8),
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.8,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["llm_extracted", "missing_email"],
                ),
            ],
        }
    )

    state.update(nodes.finalise_success_node(state))

    assert state["result"].success is True
    assert state["result"].needs_deep_probe is True


def test_seed_success_with_rejected_emailless_leads_still_queues_deep_probe() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.seed(),
            "approved_contacts": [
                Contact(institution_id="inst-1", email="global@example.ac.uk", confidence=0.8),
            ],
            "rejected_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.4,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["llm_extracted", "missing_email"],
                ),
            ],
        }
    )

    state.update(nodes.finalise_success_node(state))

    assert state["result"].success is True
    assert state["result"].needs_deep_probe is True


def test_deep_probe_success_with_emailless_leads_does_not_requeue() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.deep_probe(),
            "approved_contacts": [
                Contact(institution_id="inst-1", email="global@example.ac.uk", confidence=0.8),
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.8,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["llm_extracted", "missing_email"],
                ),
            ],
        }
    )

    state.update(nodes.finalise_success_node(state))

    assert state["result"].success is True
    assert state["result"].needs_deep_probe is False


def test_deep_probe_empty_exhausted_queue_does_not_requeue() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.deep_probe(),
            "page_queue": [],
            "pages_to_extract": [],
            "approved_contacts": [],
        }
    )

    state.update(nodes.finalise_empty_or_deep_probe_node(state))

    assert state["result"].success is False
    assert state["result"].needs_deep_probe is False


def test_deep_probe_empty_llm_budget_exhausted_does_not_requeue() -> None:
    policy = AgentPolicy.deep_probe()
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": policy,
            "llm_extraction_audits": [
                _llm_audit(index) for index in range(policy.llm_max_pages_per_run)
            ],
            "page_queue": [
                CandidatePage(
                    institution_id="inst-1", url="https://example.ac.uk/more", source="test"
                )
            ],
            "approved_contacts": [],
        }
    )

    state.update(nodes.finalise_empty_or_deep_probe_node(state))

    assert state["result"].success is False
    assert state["result"].needs_deep_probe is False


def test_deep_probe_empty_recent_blocked_fetches_do_not_requeue() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.deep_probe(),
            "page_queue": [
                CandidatePage(
                    institution_id="inst-1", url="https://example.ac.uk/more", source="test"
                )
            ],
            "approved_contacts": [],
            "page_visits": [
                PageVisit(
                    institution_id="inst-1",
                    run_id="run-1",
                    url=f"https://example.ac.uk/page-{index}",
                    status_code=403,
                )
                for index in range(15)
            ],
        }
    )

    state.update(nodes.finalise_empty_or_deep_probe_node(state))

    assert state["result"].success is False
    assert state["result"].needs_deep_probe is False


def test_score_contacts_adds_named_lead_probe_pages_for_emailless_people() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.seed(),
            "homepage": HomepageResolution(
                institution_id="inst-1",
                input_url="https://example.ac.uk",
                resolved_url="https://example.ac.uk/international",
                confidence=0.9,
                method="test",
            ),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.8,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
            ],
        }
    )

    output = nodes.score_contacts_node(state)

    probe_pages = [page for page in output["page_queue"] if page.source == "named_lead_probe"]
    assert probe_pages
    assert all(page.url.startswith("https://example.ac.uk/") for page in probe_pages)
    assert any("Alex+Example" in page.url for page in probe_pages)
    assert all(page.score < 0.35 for page in probe_pages)


def test_deep_probe_limits_named_lead_probe_pages() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.deep_probe(),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name=f"Person {index}",
                    role="Director of International Partnerships",
                    confidence=0.8,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                )
                for index in range(10)
            ],
        }
    )

    output = nodes.score_contacts_node(state)
    probe_pages = [page for page in output["page_queue"] if page.source == "named_lead_probe"]

    assert len(probe_pages) == 3
    assert all("/search?query=" in page.url for page in probe_pages)


def test_deep_probe_skips_low_confidence_malformed_named_lead_probe_pages() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.deep_probe(),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="results for discuss further",
                    role="Manager Email: internationalpartnerships@example.ac.uk where 0 match all words",
                    confidence=0.26,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
            ],
        }
    )

    output = nodes.score_contacts_node(state)

    assert not [page for page in output["page_queue"] if page.source == "named_lead_probe"]


def test_deep_probe_skips_named_lead_probe_pages_when_near_stop_threshold() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.deep_probe(),
            "raw_contacts": [
                *[
                    Contact(
                        institution_id="inst-1",
                        email=f"contact{index}@example.ac.uk",
                        role="International Partnerships",
                        confidence=0.8,
                    )
                    for index in range(4)
                ],
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.8,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
            ],
        }
    )

    output = nodes.score_contacts_node(state)

    assert not [page for page in output["page_queue"] if page.source == "named_lead_probe"]


def test_score_contacts_skips_named_lead_probe_pages_when_llm_disabled() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy.seed().model_copy(update={"allow_llm_extraction": False}),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.8,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
            ],
        }
    )

    output = nodes.score_contacts_node(state)

    assert not [page for page in output["page_queue"] if page.source == "named_lead_probe"]


def test_score_contacts_compacts_raw_contacts_before_scoring() -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(min_contact_confidence=0.55),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="Director of International Partnerships",
                    confidence=0.7,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    email="alex@example.ac.uk",
                    confidence=0.8,
                ),
            ],
        }
    )

    output = nodes.score_contacts_node(state)

    assert len(output["raw_contacts"]) == 1
    assert output["raw_contacts"][0].email == "alex@example.ac.uk"
    assert output["raw_contacts"][0].role == "Director of International Partnerships"


def test_extract_contacts_skips_page_with_only_known_named_emails(monkeypatch) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Global Team",
                    email="global@example.ac.uk",
                    confidence=0.8,
                )
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/contact",
                    final_url="https://example.ac.uk/contact",
                    success=True,
                    text="Contact the Global Team at global@example.ac.uk.",
                )
            ],
        }
    )

    def fail_extract(*args, **kwargs):
        raise AssertionError("known email page should not be extracted again")

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fail_extract)

    output = nodes.extract_contacts_node(state)

    assert output["raw_contacts"] == state["raw_contacts"]
    assert output["trace"][-1].data["skipped_known_email_pages"] == 1


def test_extract_contacts_keeps_known_email_page_when_contact_needs_name(monkeypatch) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    email="alex@example.ac.uk",
                    confidence=0.7,
                )
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/people/alex",
                    final_url="https://example.ac.uk/people/alex",
                    success=True,
                    text="Alex Example, International Partnerships Director. alex@example.ac.uk",
                )
            ],
        }
    )

    def fake_extract(institution, page, policy):
        return [
            Contact(
                institution_id=institution.id,
                name="Alex Example",
                email="alex@example.ac.uk",
                confidence=0.9,
            )
        ], ExtractionStats()

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fake_extract)

    output = nodes.extract_contacts_node(state)

    assert output["trace"][-1].data["skipped_known_email_pages"] == 0
    assert len(output["raw_contacts"]) == 2


def test_extract_contacts_keeps_known_email_page_when_contact_needs_role(monkeypatch) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    email="alex@example.ac.uk",
                    confidence=0.7,
                )
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/people/alex",
                    final_url="https://example.ac.uk/people/alex",
                    success=True,
                    text=(
                        "Alex Example is Director of International Partnerships. "
                        "Contact alex@example.ac.uk."
                    ),
                )
            ],
        }
    )

    def fake_extract(institution, page, policy):
        return [
            Contact(
                institution_id=institution.id,
                name="Alex Example",
                role="Director of International Partnerships",
                email="alex@example.ac.uk",
                confidence=0.9,
            )
        ], ExtractionStats()

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fake_extract)

    output = nodes.extract_contacts_node(state)

    assert output["trace"][-1].data["skipped_known_email_pages"] == 0
    assert len(output["raw_contacts"]) == 2


def test_extract_contacts_skips_known_email_page_when_it_cannot_enrich_contact(monkeypatch) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    email="alex@example.ac.uk",
                    confidence=0.7,
                )
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/contact",
                    final_url="https://example.ac.uk/contact",
                    success=True,
                    text="General enquiries: alex@example.ac.uk.",
                )
            ],
        }
    )

    def fail_extract(*args, **kwargs):
        raise AssertionError("known email-only page should not be extracted again")

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fail_extract)

    output = nodes.extract_contacts_node(state)

    assert output["raw_contacts"] == state["raw_contacts"]
    assert output["trace"][-1].data["skipped_known_email_pages"] == 1


def test_extract_contacts_skips_known_email_contact_on_mixed_page(monkeypatch) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="International Partnerships Director",
                    email="alex@example.ac.uk",
                    confidence=0.8,
                )
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/international",
                    final_url="https://example.ac.uk/international",
                    success=True,
                    text=("Alex Example alex@example.ac.uk. Sam Example sam@example.ac.uk."),
                )
            ],
        }
    )

    def fake_extract(institution, page, policy):
        return [
            Contact(
                institution_id=institution.id,
                name="Alex Example",
                role="International Partnerships Director",
                email="alex@example.ac.uk",
                confidence=0.8,
            ),
            Contact(
                institution_id=institution.id,
                name="Sam Example",
                email="sam@example.ac.uk",
                confidence=0.8,
            ),
        ], ExtractionStats()

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fake_extract)

    output = nodes.extract_contacts_node(state)

    assert [contact.email for contact in output["raw_contacts"]] == [
        "alex@example.ac.uk",
        "sam@example.ac.uk",
    ]
    assert output["trace"][-1].data["skipped_known_email_contacts"] == 1


def test_extract_contacts_keeps_known_email_contact_when_mixed_page_enriches_it(
    monkeypatch,
) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    email="alex@example.ac.uk",
                    confidence=0.7,
                )
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/international",
                    final_url="https://example.ac.uk/international",
                    success=True,
                    text=("Alex Example alex@example.ac.uk. Sam Example sam@example.ac.uk."),
                )
            ],
        }
    )

    def fake_extract(institution, page, policy):
        return [
            Contact(
                institution_id=institution.id,
                name="Alex Example",
                email="alex@example.ac.uk",
                confidence=0.9,
            ),
            Contact(
                institution_id=institution.id,
                name="Sam Example",
                email="sam@example.ac.uk",
                confidence=0.8,
            ),
        ], ExtractionStats()

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fake_extract)

    output = nodes.extract_contacts_node(state)

    assert [contact.email for contact in output["raw_contacts"]] == [
        "alex@example.ac.uk",
        "alex@example.ac.uk",
        "sam@example.ac.uk",
    ]
    assert output["trace"][-1].data["skipped_known_email_contacts"] == 0


def test_extract_contacts_keeps_known_email_contact_when_person_name_replaces_placeholder(
    monkeypatch,
) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Global Team",
                    email="alex@example.ac.uk",
                    confidence=0.8,
                ),
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="International Partnerships Director",
                    confidence=0.7,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/people/alex",
                    final_url="https://example.ac.uk/people/alex",
                    success=True,
                    text="Alex Example, International Partnerships Director: alex@example.ac.uk.",
                )
            ],
        }
    )

    def fake_extract(institution, page, policy):
        return [
            Contact(
                institution_id=institution.id,
                name="Alex Example",
                role="International Partnerships Director",
                email="alex@example.ac.uk",
                confidence=0.7,
            )
        ], ExtractionStats()

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fake_extract)

    output = nodes.extract_contacts_node(state)

    assert [contact.email for contact in output["raw_contacts"]] == [
        "alex@example.ac.uk",
        None,
        "alex@example.ac.uk",
    ]
    assert output["trace"][-1].data["skipped_known_email_contacts"] == 0


def test_extract_contacts_keeps_known_email_page_when_it_mentions_unresolved_named_lead(
    monkeypatch,
) -> None:
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="Example University",
                homepage_url="https://example.ac.uk",
            ),
            "policy": AgentPolicy(allow_llm_extraction=False),
            "raw_contacts": [
                Contact(
                    institution_id="inst-1",
                    name="Global Team",
                    email="global@example.ac.uk",
                    confidence=0.8,
                ),
                Contact(
                    institution_id="inst-1",
                    name="Alex Example",
                    role="International Partnerships Director",
                    confidence=0.7,
                    email_source="missing",
                    candidate_status="person_without_email",
                    cleanup_flags=["missing_email"],
                ),
            ],
            "pages_to_extract": [
                FetchedPage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/people/alex",
                    final_url="https://example.ac.uk/people/alex",
                    success=True,
                    text="Alex Example works with the Global Team. Email global@example.ac.uk.",
                )
            ],
        }
    )

    def fake_extract(institution, page, policy):
        return [
            Contact(
                institution_id=institution.id,
                name="Alex Example",
                role="International Partnerships Director",
                email="alex@example.ac.uk",
                confidence=0.9,
            )
        ], ExtractionStats()

    monkeypatch.setattr(nodes, "extract_contacts_from_page_with_stats", fake_extract)

    output = nodes.extract_contacts_node(state)

    assert output["trace"][-1].data["skipped_known_email_pages"] == 0
    assert any(contact.email == "alex@example.ac.uk" for contact in output["raw_contacts"])


def test_fetch_pages_skips_low_value_deep_probe_links(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )
    state = nodes.initialise_run(
        {
            "institution": institution,
            "policy": AgentPolicy.deep_probe().model_copy(update={"max_pages": 10}),
            "page_queue": [
                CandidatePage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/international",
                    source="test",
                    score=0.9,
                )
            ],
        }
    )
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda candidate, policy, timeout=20.0: FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=candidate.url,
            success=True,
            text="International office",
            html="""
            <a href="/business/collaborate-with-us/knowledge-transfer-partnership">KTP</a>
            <a href="/international/contact-us">International contact</a>
            """,
        ),
    )

    output = nodes.fetch_pages_node(state)
    queued_urls = {page.url for page in output["page_queue"]}

    assert (
        "https://example.ac.uk/business/collaborate-with-us/knowledge-transfer-partnership"
        not in queued_urls
    )
    assert "https://example.ac.uk/international/contact-us" in queued_urls


def test_fetch_pages_does_not_requeue_previously_visited_links(monkeypatch) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )
    state = nodes.initialise_run(
        {
            "institution": institution,
            "policy": AgentPolicy.deep_probe().model_copy(update={"max_pages": 10}),
            "page_visits": [
                PageVisit(
                    institution_id="inst-1",
                    run_id="run-1",
                    url="https://example.ac.uk/international/contact-us",
                )
            ],
            "page_queue": [
                CandidatePage(
                    institution_id="inst-1",
                    url="https://example.ac.uk/international",
                    source="test",
                    score=0.9,
                )
            ],
        }
    )
    monkeypatch.setattr(
        nodes,
        "fetch_page",
        lambda candidate, policy, timeout=20.0: FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=candidate.url,
            success=True,
            text="International office",
            html='<a href="/international/contact-us">International contact</a>',
        ),
    )

    output = nodes.fetch_pages_node(state)

    assert "https://example.ac.uk/international/contact-us" not in {
        page.url for page in output["page_queue"]
    }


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


def test_checkpointed_runner_writes_node_checkpoints(monkeypatch, tmp_path) -> None:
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
    runtime = RuntimeContext(
        storage=LocalStorage(tmp_path),
        run_settings={"checkpoint": True},
    )

    result = run_single_institution(institution, AgentPolicy.seed(), runtime=runtime)
    latest = (
        tmp_path
        / "runs"
        / result.started_at.date().isoformat()
        / result.run_id
        / "checkpoints"
        / "latest.json"
    )

    assert latest.exists()
    assert "finalise_empty_or_deep_probe" in latest.read_text(encoding="utf-8")


def test_checkpointed_deep_probe_runner_loads_previous_failed_urls(monkeypatch, tmp_path) -> None:
    institution = Institution(
        id="inst-1",
        name="Example University",
        homepage_url="https://example.ac.uk",
    )
    storage = LocalStorage(tmp_path)
    storage.persist_run_result(
        RunResult(
            run_id="previous-run",
            mode=RunMode.DEEP_PROBE,
            institution_id="inst-1",
            institution_name="Example University",
            page_visits=[
                PageVisit(
                    institution_id="inst-1",
                    run_id="previous-run",
                    url="https://example.ac.uk/missing",
                    status_code=404,
                    failure_type=FailureType.HTTP_ERROR,
                )
            ],
            started_at=utc_now(),
            finished_at=utc_now(),
            success=False,
            needs_deep_probe=True,
        ),
        website="https://example.ac.uk",
    )
    captured: dict[str, object] = {}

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

    def fake_discover_candidate_pages(institution, homepage, policy, previous_trace=None):
        captured["previous_trace"] = previous_trace
        return []

    monkeypatch.setattr(nodes, "discover_candidate_pages", fake_discover_candidate_pages)
    runtime = RuntimeContext(storage=storage, run_settings={"checkpoint": True})

    run_single_institution(institution, AgentPolicy.deep_probe(), runtime=runtime)

    assert captured["previous_trace"] == {"failed_urls": ["https://example.ac.uk/missing"]}
