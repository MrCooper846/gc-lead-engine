from __future__ import annotations

import gzip
import hashlib
import zlib
from contextlib import suppress
from http.client import InvalidURL
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from gc_lead_engine.models import AgentPolicy, CandidatePage, FailureType, FetchedPage, FetchMethod
from gc_lead_engine.tools.html import extract_title_and_text
from gc_lead_engine.tools.http_headers import default_http_headers
from gc_lead_engine.tools.url_utils import normalize_url


def fetch_page(candidate: CandidatePage, policy: AgentPolicy, timeout: float = 20.0) -> FetchedPage:
    if not policy.allow_http:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.HTTP,
            success=False,
            failure_type=FailureType.BLOCKED,
            failure_reason="HTTP fetching is disabled by policy.",
        )

    request = Request(candidate.url, headers=default_http_headers())
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            html = _decode_response_body(raw, response.headers)
            final_url = normalize_url(response.geturl()) or candidate.url
            try:
                title, text = extract_title_and_text(html, final_url)
            except AssertionError as exc:
                return FetchedPage(
                    institution_id=candidate.institution_id,
                    url=candidate.url,
                    final_url=final_url,
                    status_code=response.status,
                    method=FetchMethod.HTTP,
                    content_hash=hashlib.sha256(raw).hexdigest(),
                    success=False,
                    failure_type=FailureType.EMPTY_CONTENT,
                    failure_reason=f"Fetched page could not be parsed as HTML: {exc}",
                )
            blocked_reason = _blocked_page_reason(text)
            if blocked_reason:
                return FetchedPage(
                    institution_id=candidate.institution_id,
                    url=candidate.url,
                    final_url=final_url,
                    status_code=response.status,
                    method=FetchMethod.HTTP,
                    title=title,
                    text=text,
                    html=html,
                    content_hash=hashlib.sha256(raw).hexdigest(),
                    success=False,
                    failure_type=FailureType.BLOCKED,
                    failure_reason=blocked_reason,
                )
            fetched = FetchedPage(
                institution_id=candidate.institution_id,
                url=candidate.url,
                final_url=final_url,
                status_code=response.status,
                method=FetchMethod.HTTP,
                title=title,
                text=text,
                html=html,
                content_hash=hashlib.sha256(raw).hexdigest(),
                success=bool(text.strip()),
                failure_type=FailureType.NONE if text.strip() else FailureType.EMPTY_CONTENT,
                failure_reason=(
                    None
                    if text.strip()
                    else "Fetched page could not be parsed into extractable HTML text."
                ),
            )
            if not fetched.success and policy.allow_playwright:
                return _fallback_to_playwright(
                    candidate, fetched, timeout=policy.playwright_timeout_seconds
                )
            return fetched
    except HTTPError as exc:
        fetched = FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=normalize_url(exc.url) or candidate.url,
            status_code=exc.code,
            method=FetchMethod.HTTP,
            success=False,
            failure_type=FailureType.HTTP_ERROR,
            failure_reason=f"HTTP {exc.code}",
        )
        if exc.code == 403 and policy.allow_playwright:
            return _fallback_to_playwright(
                candidate, fetched, timeout=policy.playwright_timeout_seconds
            )
        return fetched
    except TimeoutError:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.HTTP,
            success=False,
            failure_type=FailureType.TIMEOUT,
            failure_reason="HTTP fetch timed out.",
        )
    except URLError as exc:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.HTTP,
            success=False,
            failure_type=FailureType.HTTP_ERROR,
            failure_reason=str(exc.reason),
        )
    except ConnectionResetError as exc:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.HTTP,
            success=False,
            failure_type=FailureType.HTTP_ERROR,
            failure_reason=str(exc),
        )
    except (InvalidURL, ValueError) as exc:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.HTTP,
            success=False,
            failure_type=FailureType.PARSE_ERROR,
            failure_reason=str(exc),
        )


def render_page_with_playwright(candidate: CandidatePage, timeout: float = 30.0) -> FetchedPage:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.PLAYWRIGHT,
            success=False,
            failure_type=FailureType.BLOCKED,
            failure_reason="Playwright is not installed.",
        )

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=default_http_headers()["User-Agent"])
                page.set_extra_http_headers(
                    {
                        "Accept-Language": default_http_headers()["Accept-Language"],
                    }
                )
                page.goto(candidate.url, wait_until="domcontentloaded", timeout=timeout * 1000)
                with suppress(PlaywrightError):
                    page.wait_for_load_state("networkidle", timeout=min(timeout * 1000, 5000))
                html = page.content()
                final_url = normalize_url(page.url) or candidate.url
            finally:
                browser.close()
    except PlaywrightError as exc:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.PLAYWRIGHT,
            success=False,
            failure_type=FailureType.HTTP_ERROR,
            failure_reason=str(exc),
        )
    except TimeoutError:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            method=FetchMethod.PLAYWRIGHT,
            success=False,
            failure_type=FailureType.TIMEOUT,
            failure_reason="Playwright render timed out.",
        )

    raw = html.encode("utf-8", errors="replace")
    title, text = extract_title_and_text(html, final_url)
    blocked_reason = _blocked_page_reason(text)
    if blocked_reason:
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=final_url,
            method=FetchMethod.PLAYWRIGHT,
            title=title,
            text=text,
            html=html,
            content_hash=hashlib.sha256(raw).hexdigest(),
            success=False,
            failure_type=FailureType.BLOCKED,
            failure_reason=blocked_reason,
        )
    return FetchedPage(
        institution_id=candidate.institution_id,
        url=candidate.url,
        final_url=final_url,
        method=FetchMethod.PLAYWRIGHT,
        title=title,
        text=text,
        html=html,
        content_hash=hashlib.sha256(raw).hexdigest(),
        success=bool(text.strip()),
        failure_type=FailureType.NONE if text.strip() else FailureType.EMPTY_CONTENT,
        failure_reason=None if text.strip() else "Rendered page had no extractable text.",
    )


def _fallback_to_playwright(
    candidate: CandidatePage,
    original: FetchedPage,
    *,
    timeout: float,
) -> FetchedPage:
    rendered = render_page_with_playwright(candidate, timeout=timeout)
    if rendered.success:
        return rendered
    return original.model_copy(
        update={
            "failure_reason": (
                f"{original.failure_reason}; Playwright fallback failed: {rendered.failure_reason}"
            ),
        }
    )


def _decode_response_body(raw: bytes, headers) -> str:
    content_encoding = (headers.get("content-encoding") or "").lower()
    if "gzip" in content_encoding:
        raw = gzip.decompress(raw)
    elif "deflate" in content_encoding:
        raw = zlib.decompress(raw)
    return raw.decode(headers.get_content_charset() or "utf-8", errors="replace")


def _blocked_page_reason(text: str) -> str | None:
    normalized = " ".join(str(text or "").lower().split())
    blocked_phrases = (
        "has been banned",
        "access denied",
        "temporarily blocked",
        "request blocked",
        "forbidden",
    )
    if any(phrase in normalized for phrase in blocked_phrases):
        return "Fetched page appears to be an access-block page."
    return None
