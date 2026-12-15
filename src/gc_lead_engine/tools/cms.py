from __future__ import annotations

import json
from collections.abc import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

from gc_lead_engine.locales import locale_pack_for_country
from gc_lead_engine.models import AgentPolicy
from gc_lead_engine.tools.discovery import score_candidate_url
from gc_lead_engine.tools.http_headers import default_http_headers
from gc_lead_engine.tools.url_utils import normalize_url, same_site


def discover_cms_urls(
    site_url: str,
    policy: AgentPolicy,
    *,
    timeout: float = 10.0,
) -> list[str]:
    normalized_site = normalize_url(site_url)
    if not normalized_site or not policy.allow_http:
        return []

    locale_pack = locale_pack_for_country(None, normalized_site)
    discovered: dict[str, float] = {}
    for endpoint in _cms_endpoint_urls(normalized_site, locale_pack.search_terms):
        for url in _read_cms_candidate_urls(endpoint, timeout=timeout):
            normalized = normalize_url(url, base_url=normalized_site)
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


def _cms_endpoint_urls(site_url: str, search_terms: tuple[str, ...]) -> list[str]:
    urls: list[str] = []
    for term in search_terms:
        urls.append(
            urljoin(site_url, "/wp-json/wp/v2/search")
            + "?"
            + urlencode({"search": term, "subtype": "page", "per_page": "20"})
        )
        urls.append(
            urljoin(site_url, "/wp-json/wp/v2/pages")
            + "?"
            + urlencode({"search": term, "per_page": "20"})
        )
        urls.append(
            urljoin(site_url, "/jsonapi/node/page")
            + "?"
            + urlencode(
                {
                    "filter[title][operator]": "CONTAINS",
                    "filter[title][value]": term,
                    "page[limit]": "20",
                }
            )
        )
    return urls


def _read_cms_candidate_urls(endpoint_url: str, *, timeout: float) -> list[str]:
    data = _read_json(endpoint_url, timeout=timeout)
    if data is None:
        return []
    return list(_iter_urls_from_json(data))


def _read_json(url: str, *, timeout: float) -> object | None:
    request = Request(
        url, headers={**default_http_headers(), "Accept": "application/json,*/*;q=0.8"}
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            text = raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
            return json.loads(text)
    except (HTTPError, TimeoutError, URLError, ValueError):
        return None


def _iter_urls_from_json(value: object) -> Iterable[str]:
    if isinstance(value, list):
        for item in value:
            yield from _iter_urls_from_json(item)
        return

    if not isinstance(value, dict):
        return

    for key in ("url", "link", "href"):
        item = value.get(key)
        if isinstance(item, str):
            yield item

    path = value.get("path")
    if isinstance(path, dict):
        alias = path.get("alias")
        if isinstance(alias, str):
            yield alias

    attributes = value.get("attributes")
    if isinstance(attributes, dict):
        nested_path = attributes.get("path")
        if isinstance(nested_path, dict):
            alias = nested_path.get("alias")
            if isinstance(alias, str):
                yield alias

    links = value.get("links")
    if isinstance(links, dict):
        for link_value in links.values():
            if isinstance(link_value, str):
                yield link_value
            elif isinstance(link_value, dict):
                href = link_value.get("href")
                if isinstance(href, str):
                    yield href

    for item in value.values():
        if isinstance(item, (dict, list)):
            yield from _iter_urls_from_json(item)
