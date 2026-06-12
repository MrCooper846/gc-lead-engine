from __future__ import annotations

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from gc_lead_engine.models import HomepageResolution, Institution
from gc_lead_engine.tools.http_headers import default_http_headers
from gc_lead_engine.tools.url_utils import normalize_url


def resolve_homepage(institution: Institution, timeout: float = 10.0) -> HomepageResolution:
    input_url = institution.homepage_url
    normalized = normalize_url(input_url or "")
    if not normalized:
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=None,
            confidence=0.0,
            method="provided_url_invalid",
            notes=["No usable homepage URL was provided."],
        )

    request = Request(normalized, headers=default_http_headers())
    try:
        with urlopen(request, timeout=timeout) as response:
            final_url = normalize_url(response.geturl())
            confidence = 0.95 if final_url else 0.75
            return HomepageResolution(
                institution_id=institution.id,
                input_url=input_url,
                resolved_url=final_url or normalized,
                confidence=confidence,
                method="provided_url_http",
            )
    except HTTPError as exc:
        if 300 <= exc.code < 500 and exc.url:
            return HomepageResolution(
                institution_id=institution.id,
                input_url=input_url,
                resolved_url=normalize_url(exc.url) or normalized,
                confidence=0.55,
                method="provided_url_http_error",
                notes=[f"HTTP {exc.code} while resolving homepage."],
            )
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=normalized,
            confidence=0.35,
            method="provided_url_http_error",
            notes=[f"HTTP {exc.code} while resolving homepage."],
        )
    except (TimeoutError, URLError) as exc:
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=normalized,
            confidence=0.4,
            method="provided_url_unverified",
            notes=[str(exc)],
        )
