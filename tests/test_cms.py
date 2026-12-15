from __future__ import annotations

import json
from email.message import Message
from typing import Self

import pytest

from gc_lead_engine.models import AgentPolicy
from gc_lead_engine.tools import cms


class FakeJsonResponse:
    def __init__(self, payload: object) -> None:
        self._body = json.dumps(payload).encode("utf-8")
        self.headers = Message()
        self.headers["content-type"] = "application/json; charset=utf-8"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_discover_cms_urls_reads_wordpress_and_drupal_shapes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_requests = []

    def fake_urlopen(request: object, timeout: float) -> FakeJsonResponse:
        seen_requests.append(request)
        if "/wp-json/wp/v2/search" in request.full_url:
            return FakeJsonResponse(
                [
                    {"url": "https://example.it/international/partnerships"},
                    {"url": "https://other.example/international"},
                    {"url": "https://example.it/privacy"},
                ]
            )
        if "/wp-json/wp/v2/pages" in request.full_url:
            return FakeJsonResponse([{"link": "https://example.it/it/rapporti-internazionali"}])
        return FakeJsonResponse(
            {
                "data": [
                    {
                        "attributes": {
                            "path": {"alias": "/it/contatti/relazioni-internazionali"},
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(cms, "urlopen", fake_urlopen)

    urls = cms.discover_cms_urls("https://example.it", AgentPolicy(max_pages=5))

    assert urls[0] == "https://example.it/international/partnerships"
    assert set(urls[:3]) == {
        "https://example.it/international/partnerships",
        "https://example.it/it/rapporti-internazionali",
        "https://example.it/it/contatti/relazioni-internazionali",
    }
    assert "Mozilla/5.0" in seen_requests[0].get_header("User-agent")
    assert "application/json" in seen_requests[0].get_header("Accept")
