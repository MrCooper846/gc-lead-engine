from __future__ import annotations

from gc_lead_engine.models import AgentPolicy, HomepageResolution, Institution
from gc_lead_engine.tools.discovery import discover_candidate_pages, rank_candidate_pages, score_candidate_url
from gc_lead_engine.tools.url_utils import normalize_url, same_site, site_root


def test_url_normalization_and_site_root() -> None:
    assert normalize_url("Example.ac.uk/") == "https://example.ac.uk"
    assert normalize_url("/international", base_url="https://example.ac.uk") == (
        "https://example.ac.uk/international"
    )
    assert site_root("https://www.department.example.ac.uk/path") == "example.ac.uk"
    assert same_site("https://staff.example.ac.uk/people", "https://www.example.ac.uk")


def test_score_candidate_url_prefers_international_contact_pages() -> None:
    good = score_candidate_url("https://example.ac.uk/international-partnerships/contact")
    bad = score_candidate_url("https://example.ac.uk/privacy/cookies")

    assert good > bad
    assert good >= 0.6


def test_score_candidate_url_prefers_italian_international_pages() -> None:
    good = score_candidate_url(
        "https://example.it/ateneo/rapporti-internazionali/coordinatori-di-area-per-linternazionalizzazione/"
    )
    bad = score_candidate_url("https://example.it/privacy/cookie")

    assert good > bad
    assert good >= 0.6


def test_score_candidate_url_penalizes_auth_shell_pages_with_relevant_redirects() -> None:
    url = (
        "https://idp.example.it/adfs/ls?wa=wsignin1.0"
        "&wctx=https%3A%2F%2Fintranet.example.it%2FPagine%2FProgrammaTeachingStaffMobility.aspx"
    )

    assert score_candidate_url(url) < 0.22


def test_discover_candidate_pages_adds_common_paths_and_homepage_links() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    html = """
    <html>
      <body>
        <a href="/international/partnerships">Global partnerships</a>
        <a href="https://other.example.com/contact">External contact</a>
      </body>
    </html>
    """

    pages = discover_candidate_pages(institution, homepage, AgentPolicy(max_pages=50), homepage_html=html)
    urls = {page.url for page in pages}

    assert "https://example.ac.uk/international" in urls
    assert "https://example.ac.uk/erasmus" in urls
    assert "https://example.ac.uk/ateneo/rapporti-internazionali" in urls
    assert "https://example.ac.uk/en/pagina-strutturale/staff" in urls
    assert "https://example.ac.uk/en/pagina/academic-and-technical-administrative-staff-disciplinary-unit" in urls
    assert "https://example.ac.uk/en/internationalstrategies" in urls
    assert "https://example.ac.uk/international/partnerships" in urls
    assert "https://other.example.com/contact" not in urls
    assert pages[0].score >= pages[-1].score


def test_discover_candidate_pages_adds_sitemap_urls() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50),
        sitemap_urls=["https://example.ac.uk/about/international-partnerships"],
    )
    page = next(page for page in pages if page.url == "https://example.ac.uk/about/international-partnerships")

    assert page.source == "sitemap"
    assert page.reason == "sitemap URL matched discovery terms"


def test_discover_candidate_pages_adds_cms_urls() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50),
        cms_urls=["https://example.ac.uk/it/contatti/relazioni-internazionali"],
    )
    page = next(page for page in pages if page.url == "https://example.ac.uk/it/contatti/relazioni-internazionali")

    assert page.source == "cms"
    assert page.reason == "CMS API URL matched discovery terms"


def test_rank_candidate_pages_avoids_failed_urls_by_default() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    failed = "https://example.ac.uk/international"

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50, retry_dead_pages=False),
        previous_trace={"failed_urls": [failed]},
    )

    assert failed not in {page.url for page in pages}


def test_rank_candidate_pages_penalizes_failed_urls_when_retry_allowed() -> None:
    institution = Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk")
    homepage = HomepageResolution(
        institution_id="inst-1",
        input_url="https://example.ac.uk",
        resolved_url="https://example.ac.uk",
        confidence=0.9,
        method="test",
    )
    failed = "https://example.ac.uk/international"

    pages = discover_candidate_pages(
        institution,
        homepage,
        AgentPolicy(max_pages=50, retry_dead_pages=True),
        previous_trace={"failed_urls": [failed]},
    )
    failed_page = next(page for page in pages if page.url == failed)

    assert failed_page.already_seen
    assert failed_page.score < score_candidate_url(failed)


def test_rank_candidate_pages_caps_by_policy() -> None:
    pages = discover_candidate_pages(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        HomepageResolution(
            institution_id="inst-1",
            input_url="https://example.ac.uk",
            resolved_url="https://example.ac.uk",
            confidence=0.9,
            method="test",
        ),
        AgentPolicy(max_pages=3),
    )

    assert len(pages) == 3


def test_rank_candidate_pages_keeps_homepage_when_capping() -> None:
    pages = discover_candidate_pages(
        Institution(id="inst-1", name="Example University", homepage_url="https://example.ac.uk"),
        HomepageResolution(
            institution_id="inst-1",
            input_url="https://example.ac.uk",
            resolved_url="https://example.ac.uk",
            confidence=0.9,
            method="test",
        ),
        AgentPolicy(max_pages=3),
    )

    assert len(pages) == 3
    assert "https://example.ac.uk" in {page.url for page in pages}
