from __future__ import annotations

import xml.etree.ElementTree as ET
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from gc_lead_engine.locales import locale_pack_for_country
from gc_lead_engine.models import AgentPolicy
from gc_lead_engine.tools.discovery import score_candidate_url
from gc_lead_engine.tools.http_headers import default_http_headers
from gc_lead_engine.tools.url_utils import normalize_url, same_site


def discover_sitemap_urls(
    site_url: str,
    policy: AgentPolicy,
    *,
    timeout: float = 10.0,
) -> list[str]:
    normalized_site = normalize_url(site_url)
    if not normalized_site or not policy.allow_http:
        return []

    locale_pack = locale_pack_for_country(None, normalized_site)
    sitemap_urls = _candidate_sitemap_urls(normalized_site, timeout=timeout)
    discovered: dict[str, float] = {}
    for sitemap_url in sitemap_urls:
        for url in _read_sitemap_urls(sitemap_url, timeout=timeout):
            normalized = normalize_url(url)
            if not normalized or not same_site(normalized, normalized_site):
                continue
            score = score_candidate_url(normalized, locale_pack=locale_pack)
            if score < 0.22:
                continue
            discovered[normalized] = max(score, discovered.get(normalized, 0.0))
            if len(discovered) >= max(policy.max_pages * 4, policy.max_pages):
                break
        if len(discovered) >= max(policy.max_pages * 4, policy.max_pages):
            break

    return [
        url
        for url, _score in sorted(
            discovered.items(),
            key=lambda item: (item[1], item[0]),
            reverse=True,
        )
    ]


def _candidate_sitemap_urls(site_url: str, *, timeout: float) -> list[str]:
    candidates = [urljoin(site_url, "/sitemap.xml")]
    for sitemap_url in _read_robots_sitemaps(urljoin(site_url, "/robots.txt"), timeout=timeout):
        if sitemap_url not in candidates:
            candidates.append(sitemap_url)
    return candidates


def _read_robots_sitemaps(robots_url: str, *, timeout: float) -> list[str]:
    text = _read_url_text(robots_url, timeout=timeout)
    if not text:
        return []
    output = []
    for line in text.splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip().lower() == "sitemap":
            normalized = normalize_url(value.strip())
            if normalized:
                output.append(normalized)
    return output


def _read_sitemap_urls(sitemap_url: str, *, timeout: float) -> list[str]:
    text = _read_url_text(sitemap_url, timeout=timeout)
    if not text:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []

    urls: list[str] = []
    for element in root.iter():
        if _local_name(element.tag) == "loc" and element.text:
            urls.append(element.text.strip())
    return urls


def _read_url_text(url: str, *, timeout: float) -> str | None:
    request = Request(url, headers=default_http_headers())
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
    except (HTTPError, TimeoutError, URLError):
        return None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
