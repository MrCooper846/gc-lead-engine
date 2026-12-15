from __future__ import annotations

import gzip
from email.message import Message
from typing import Self
from urllib.error import HTTPError

import pytest

from gc_lead_engine.models import AgentPolicy, CandidatePage, FailureType, FetchedPage, FetchMethod
from gc_lead_engine.tools import http_fetch


class FakeResponse:
    status = 200

    def __init__(self, body: bytes, url: str = "https://example.ac.uk/contact") -> None:
        self._body = body
        self._url = url
        self.headers = Message()
        self.headers["content-type"] = "text/html; charset=utf-8"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body

    def geturl(self) -> str:
        return self._url


def test_fetch_page_success(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_requests = []

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen_requests.append(request)
        return FakeResponse(
            b"<html><title>Contact</title><body><h1>International Office</h1></body></html>"
        )

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)
    page = http_fetch.fetch_page(
        CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test"),
        AgentPolicy(),
    )

    assert page.success
    assert page.title == "Contact"
    assert "International Office" in page.text
    assert page.content_hash
    assert "Mozilla/5.0" in seen_requests[0].get_header("User-agent")
    assert "text/html" in seen_requests[0].get_header("Accept")
    assert "it;q=0.8" in seen_requests[0].get_header("Accept-language")


def test_fetch_page_decodes_gzip_response(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        response = FakeResponse(
            gzip.compress(b"<html><title>Contact</title><body>International Office</body></html>")
        )
        response.headers["content-encoding"] = "gzip"
        return response

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)

    page = http_fetch.fetch_page(
        CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test"),
        AgentPolicy(),
    )

    assert page.success
    assert page.title == "Contact"
    assert "International Office" in page.text


def test_fetch_page_marks_access_block_pages_as_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        return FakeResponse(b"<html><body>31.120.17.155 has been banned</body></html>")

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)

    page = http_fetch.fetch_page(
        CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test"),
        AgentPolicy(allow_playwright=False),
    )

    assert not page.success
    assert page.failure_type == FailureType.BLOCKED
    assert page.failure_reason == "Fetched page appears to be an access-block page."


def test_fetch_page_returns_failure_for_unparseable_html(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        return FakeResponse(b"<![\xd0\xb7\xff\x00\x04")

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)

    page = http_fetch.fetch_page(
        CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test"),
        AgentPolicy(allow_playwright=False),
    )

    assert not page.success
    assert page.failure_type == FailureType.EMPTY_CONTENT
    assert page.failure_reason
    assert "could not be parsed" in page.failure_reason


def test_fetch_page_returns_failure_for_connection_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        raise ConnectionResetError(104, "Connection reset by peer")

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)

    page = http_fetch.fetch_page(
        CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test"),
        AgentPolicy(),
    )

    assert not page.success
    assert page.failure_type == FailureType.HTTP_ERROR
    assert "Connection reset by peer" in (page.failure_reason or "")


def test_fetch_page_returns_failure_for_invalid_url() -> None:
    page = http_fetch.fetch_page(
        CandidatePage(
            institution_id="inst-1",
            url="https://mailto:support@international.example.ac.uk",
            source="test",
        ),
        AgentPolicy(),
    )

    assert not page.success
    assert page.failure_type == FailureType.PARSE_ERROR
    assert page.failure_reason


def test_fetch_page_respects_policy() -> None:
    page = http_fetch.fetch_page(
        CandidatePage(institution_id="inst-1", url="https://example.ac.uk/contact", source="test"),
        AgentPolicy(allow_http=False),
    )

    assert not page.success
    assert page.failure_type == FailureType.BLOCKED


def test_fetch_page_uses_playwright_fallback_for_http_403(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        raise HTTPError(request.full_url, 403, "forbidden", hdrs=None, fp=None)

    def fake_render(candidate: CandidatePage, timeout: float) -> FetchedPage:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=candidate.url,
            method=FetchMethod.PLAYWRIGHT,
            text="International Office",
            html="<html><body>International Office</body></html>",
            success=True,
        )

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)
    monkeypatch.setattr(http_fetch, "render_page_with_playwright", fake_render)

    page = http_fetch.fetch_page(
        CandidatePage(
            institution_id="inst-1", url="https://example.ac.uk/international", source="test"
        ),
        AgentPolicy(allow_playwright=True),
    )

    assert page.success
    assert page.method == FetchMethod.PLAYWRIGHT
    assert page.text == "International Office"


def test_fetch_page_keeps_http_failure_when_playwright_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        raise HTTPError(request.full_url, 403, "forbidden", hdrs=None, fp=None)

    def fake_render(candidate: CandidatePage, timeout: float) -> FetchedPage:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.PLAYWRIGHT,
            success=False,
            failure_type=FailureType.BLOCKED,
            failure_reason="Playwright is not installed.",
        )

    monkeypatch.setattr(http_fetch, "urlopen", fake_urlopen)
    monkeypatch.setattr(http_fetch, "render_page_with_playwright", fake_render)

    page = http_fetch.fetch_page(
        CandidatePage(
            institution_id="inst-1", url="https://example.ac.uk/international", source="test"
        ),
        AgentPolicy(allow_playwright=True),
    )

    assert not page.success
    assert page.method == FetchMethod.HTTP
    assert page.failure_type == FailureType.HTTP_ERROR
    assert (
        page.failure_reason == "HTTP 403; Playwright fallback failed: Playwright is not installed."
    )
