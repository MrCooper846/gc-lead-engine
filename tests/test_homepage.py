from __future__ import annotations

from gc_lead_engine.models import Institution
from gc_lead_engine.tools import homepage
from tests.test_fetch import FakeResponse


def test_resolve_homepage_uses_browser_like_headers(monkeypatch) -> None:
    seen_requests = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_requests.append(request)
        return FakeResponse(b"<html><body>Example</body></html>", url="https://example.it")

    monkeypatch.setattr(homepage, "urlopen", fake_urlopen)

    result = homepage.resolve_homepage(Institution(id="inst-1", name="Example", homepage_url="example.it"))

    assert result.resolved_url == "https://example.it"
    assert "Mozilla/5.0" in seen_requests[0].get_header("User-agent")
    assert "text/html" in seen_requests[0].get_header("Accept")
    assert "it;q=0.8" in seen_requests[0].get_header("Accept-language")
