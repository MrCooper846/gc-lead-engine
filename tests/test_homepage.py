from __future__ import annotations

from urllib.error import HTTPError, URLError

from gc_lead_engine.graph import nodes
from gc_lead_engine.models import Institution
from gc_lead_engine.tools import homepage
from tests.test_fetch import FakeResponse


def test_resolve_homepage_uses_browser_like_headers(monkeypatch) -> None:
    seen_requests = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_requests.append(request)
        return FakeResponse(b"<html><body>Example</body></html>", url="https://example.it")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(id="inst-1", name="Example", homepage_url="example.it")
    )

    assert result.resolved_url == "https://example.it"
    assert "Mozilla/5.0" in seen_requests[0].get_header("User-agent")
    assert "text/html" in seen_requests[0].get_header("Accept")
    assert "it;q=0.8" in seen_requests[0].get_header("Accept-language")


def test_resolve_homepage_recovers_missing_homepage_from_official_country_domain(
    monkeypatch,
) -> None:
    seen_urls = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_urls.append(request.full_url)
        if request.full_url == "https://www.kookmin.ac.kr":
            return FakeResponse(
                b"<html><title>Kookmin University</title><body>Kookmin University official site</body></html>",
                url="https://www.kookmin.ac.kr",
            )
        raise URLError("not found")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(id="inst-1", name="Kookmin University", country_code="KR", homepage_url=None)
    )

    assert result.resolved_url == "https://www.kookmin.ac.kr"
    assert result.method == "recovered_official_domain"
    assert result.confidence >= 0.68
    assert len(result.recovery_attempts) <= homepage.MAX_RECOVERY_ATTEMPTS
    assert seen_urls[0] == "https://www.kookmin.ac.kr"


def test_resolve_homepage_replaces_dead_homepage_with_validated_official_guess(monkeypatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        if request.full_url == "https://bad.example":
            raise URLError("Name or service not known")
        if request.full_url == "https://www.aston.ac.uk":
            return FakeResponse(
                b"<html><title>Aston University</title><body>Aston University official homepage</body></html>",
                url="https://www.aston.ac.uk",
            )
        raise URLError("not found")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(
            id="inst-1",
            name="Aston University",
            country_code="GB",
            homepage_url="https://bad.example",
        )
    )

    assert result.resolved_url == "https://www.aston.ac.uk"
    assert result.method == "recovered_official_domain"
    assert result.recovery_attempts[0]["candidate_url"] == "https://bad.example"
    assert any(
        item["candidate_url"] == "https://www.aston.ac.uk" for item in result.recovery_attempts
    )


def test_resolve_homepage_keeps_blocked_provided_academic_domain(monkeypatch) -> None:
    seen_urls = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_urls.append(request.full_url)
        if request.full_url == "https://www.gcu.ac.uk":
            raise HTTPError(
                url="https://www.gcu.ac.uk",
                code=403,
                msg="Forbidden",
                hdrs=None,
                fp=None,
            )
        raise AssertionError("blocked provided domain should not trigger recovery")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(
            id="inst-1",
            name="Glasgow Caledonian University",
            country_code="GB",
            homepage_url="https://www.gcu.ac.uk",
        )
    )

    assert result.resolved_url == "https://www.gcu.ac.uk"
    assert result.method == "provided_url_http_error"
    assert result.confidence == 0.55
    assert seen_urls == ["https://www.gcu.ac.uk"]


def test_resolve_homepage_recovers_after_provided_404(monkeypatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        if request.full_url == "https://old.aston.ac.uk":
            raise HTTPError(
                url="https://old.aston.ac.uk",
                code=404,
                msg="Not Found",
                hdrs=None,
                fp=None,
            )
        if request.full_url == "https://www.aston.ac.uk":
            return FakeResponse(
                b"<html><title>Aston University</title><body>Aston University official homepage</body></html>",
                url="https://www.aston.ac.uk",
            )
        raise URLError("not found")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(
            id="inst-1",
            name="Aston University",
            country_code="GB",
            homepage_url="https://old.aston.ac.uk",
        )
    )

    assert result.resolved_url == "https://www.aston.ac.uk"
    assert result.method == "recovered_official_domain"


def test_homepage_domain_similarity_uses_registered_academic_domain() -> None:
    assert (
        homepage._registered_domain("https://international.example.ac.uk/path") == "example.ac.uk"
    )
    assert (
        homepage._domain_name_similarity(
            "Example University", "https://international.example.ac.uk"
        )
        >= 0.8
    )


def test_homepage_domain_similarity_handles_abbreviations_and_fuzzy_names() -> None:
    assert (
        homepage._domain_name_similarity(
            "Cardiff Metropolitan University", "https://www.cardiffmet.ac.uk"
        )
        >= 0.8
    )
    assert (
        homepage._domain_name_similarity("Birmingham City University", "https://www.bcu.ac.uk")
        >= 0.8
    )


def test_resolve_homepage_rejects_social_vendor_domain(monkeypatch) -> None:
    seen_urls = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_urls.append(request.full_url)
        raise AssertionError("social domains should be rejected before HTTP validation")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(
            id="inst-1",
            name="XY",
            country_code="GB",
            homepage_url="https://www.linkedin.com/school/xy",
        )
    )

    assert result.resolved_url is None
    assert result.method == "provided_url_rejected"
    assert result.confidence == 0.0
    assert seen_urls == []


def test_resolve_homepage_recovery_attempts_are_bounded(monkeypatch) -> None:
    seen_urls = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_urls.append(request.full_url)
        raise URLError("not found")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(
        Institution(id="inst-1", name="Cardiff Metropolitan University", country_code="GB")
    )

    assert result.resolved_url is None
    assert len(result.recovery_attempts) <= homepage.MAX_RECOVERY_ATTEMPTS
    assert len(seen_urls) <= homepage.MAX_RECOVERY_ATTEMPTS


def test_resolve_homepage_trace_includes_recovery_metadata(monkeypatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        if request.full_url == "https://www.essex.ac.uk":
            return FakeResponse(
                b"<html><title>University of Essex</title><body>University of Essex official homepage</body></html>",
                url="https://www.essex.ac.uk",
            )
        raise URLError("not found")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1",
                name="University of Essex",
                country_code="GB",
                homepage_url=None,
            )
        }
    )
    state.update(nodes.resolve_homepage_node(state))

    trace_data = state["trace"][-1].data
    assert trace_data["input_url"] is None
    assert trace_data["resolved_url"] == "https://www.essex.ac.uk"
    assert trace_data["method"] == "recovered_official_domain"
    assert trace_data["confidence"] >= 0.68
    assert trace_data["recovery_attempts"]
    assert state["institution"].homepage_url == "https://www.essex.ac.uk"
