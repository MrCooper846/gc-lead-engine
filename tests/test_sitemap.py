from __future__ import annotations

from email.message import Message
from typing import Self
from urllib.error import HTTPError

import pytest

from gc_lead_engine.models import AgentPolicy
from gc_lead_engine.tools import sitemap


class FakeTextResponse:
    def __init__(self, body: str) -> None:
        self._body = body.encode("utf-8")
        self.headers = Message()
        self.headers["content-type"] = "application/xml; charset=utf-8"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_discover_sitemap_urls_reads_robots_and_filters_relevant_same_site_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = {
        "https://example.it/robots.txt": "Sitemap: https://example.it/site-index.xml\n",
        "https://example.it/sitemap.xml": _urlset(["https://example.it/privacy"]),
        "https://example.it/site-index.xml": _urlset(
            [
                "https://example.it/international/partnerships",
                "https://example.it/it/rapporti-internazionali",
                "https://other.example/international",
                "https://example.it/news",
            ]
        ),
    }
    seen_requests = []

    def fake_urlopen(request: object, timeout: float) -> FakeTextResponse:
        seen_requests.append(request)
        url = request.full_url
        if url not in responses:
            raise HTTPError(url, 404, "missing", hdrs=None, fp=None)
        return FakeTextResponse(responses[url])

    monkeypatch.setattr(sitemap, "urlopen", fake_urlopen)

    urls = sitemap.discover_sitemap_urls("https://example.it", AgentPolicy(max_pages=5))

    assert urls == [
        "https://example.it/international/partnerships",
        "https://example.it/it/rapporti-internazionali",
    ]
    assert "Mozilla/5.0" in seen_requests[0].get_header("User-agent")


def _urlset(urls: list[str]) -> str:
    items = "".join(f"<url><loc>{url}</loc></url>" for url in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset>{items}</urlset>'
