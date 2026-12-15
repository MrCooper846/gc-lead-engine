from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import tldextract
from rapidfuzz import fuzz

from gc_lead_engine.models import HomepageResolution, Institution
from gc_lead_engine.tools.html import extract_title_and_text
from gc_lead_engine.tools.http_headers import default_http_headers
from gc_lead_engine.tools.url_utils import normalize_url

MAX_RECOVERY_ATTEMPTS = 8
GOOD_PROVIDED_CONFIDENCE = 0.75
GOOD_RECOVERY_CONFIDENCE = 0.68

NAME_STOPWORDS = {
    "and",
    "college",
    "institute",
    "institutes",
    "of",
    "school",
    "the",
    "university",
}
NAME_ABBREVIATIONS = {
    "metropolitan": "met",
}
DISALLOWED_DOMAIN_TERMS = {
    "academia.edu",
    "facebook.com",
    "findamasters.com",
    "instagram.com",
    "linkedin.com",
    "openalex.org",
    "researchgate.net",
    "twitter.com",
    "wikipedia.org",
    "x.com",
    "youtube.com",
}
COUNTRY_SUFFIXES = {
    "GB": ("ac.uk",),
    "KR": ("ac.kr", "edu"),
    "AU": ("edu.au",),
    "IT": ("it",),
}
FALLBACK_SUFFIXES = ("edu", "ac.uk")
_TLDEXTRACT = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)


@dataclass(frozen=True)
class _Validation:
    url: str
    success: bool
    confidence: float
    method: str
    note: str = ""


def resolve_homepage(institution: Institution, timeout: float = 10.0) -> HomepageResolution:
    input_url = institution.homepage_url
    normalized = normalize_url(input_url or "")
    attempts: list[dict] = []

    provided = _validate_candidate(
        normalized,
        institution,
        timeout=timeout,
        method="provided_url_http",
    )
    if normalized:
        attempts.append(_attempt_record(normalized, provided))
    if _can_use_provided(provided):
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=provided.url,
            confidence=provided.confidence,
            method=provided.method,
            notes=[provided.note] if provided.note else [],
            recovery_attempts=attempts,
        )

    recovery = _recover_homepage(
        institution,
        timeout=timeout,
        attempts=attempts,
        skip_urls={normalized} if normalized else set(),
    )
    if recovery is not None:
        notes = []
        if normalized:
            notes.append(f"Original homepage was not used: {provided.note or provided.method}.")
        else:
            notes.append("No usable homepage URL was provided.")
        notes.append(f"Recovered homepage from deterministic candidate: {recovery.url}.")
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=recovery.url,
            confidence=recovery.confidence,
            method="recovered_official_domain",
            notes=notes,
            recovery_attempts=attempts,
        )

    if not normalized:
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=None,
            confidence=0.0,
            method="provided_url_invalid",
            notes=["No usable homepage URL was provided."],
            recovery_attempts=attempts,
        )
    if _is_disallowed_domain(normalized):
        return HomepageResolution(
            institution_id=institution.id,
            input_url=input_url,
            resolved_url=None,
            confidence=0.0,
            method="provided_url_rejected",
            notes=[
                provided.note or "Provided homepage domain is not an official institution site."
            ],
            recovery_attempts=attempts,
        )
    return HomepageResolution(
        institution_id=institution.id,
        input_url=input_url,
        resolved_url=normalized,
        confidence=provided.confidence,
        method=provided.method,
        notes=[provided.note] if provided.note else [],
        recovery_attempts=attempts,
    )


def _recover_homepage(
    institution: Institution,
    *,
    timeout: float,
    attempts: list[dict],
    skip_urls: set[str],
) -> _Validation | None:
    best: _Validation | None = None
    for candidate in _homepage_candidates(institution):
        if len(attempts) >= MAX_RECOVERY_ATTEMPTS + len(skip_urls):
            break
        if candidate in skip_urls:
            continue
        validation = _validate_candidate(
            candidate,
            institution,
            timeout=timeout,
            method="recovery_candidate_http",
        )
        attempts.append(_attempt_record(candidate, validation))
        if (
            validation.success
            and validation.confidence >= GOOD_RECOVERY_CONFIDENCE
            and (best is None or validation.confidence > best.confidence)
        ):
            best = validation
            if validation.confidence >= 0.9:
                break
    return best


def _validate_candidate(
    url: str,
    institution: Institution,
    *,
    timeout: float,
    method: str,
) -> _Validation:
    normalized = normalize_url(url)
    if not normalized:
        return _Validation(
            url="",
            success=False,
            confidence=0.0,
            method="candidate_invalid",
            note="URL could not be normalised.",
        )
    if _is_disallowed_domain(normalized):
        return _Validation(
            url=normalized,
            success=False,
            confidence=0.0,
            method="candidate_rejected",
            note="Domain is a social, media, directory, or vendor domain.",
        )

    request = Request(normalized, headers=default_http_headers())
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
            html = raw.decode("utf-8", errors="replace")
            final_url = normalize_url(response.geturl()) or normalized
            if _is_disallowed_domain(final_url):
                return _Validation(
                    url=final_url,
                    success=False,
                    confidence=0.0,
                    method="candidate_rejected",
                    note="Redirected to a social, media, directory, or vendor domain.",
                )
            title, text = _safe_title_and_text(html, final_url)
            confidence = _homepage_confidence(institution, final_url, title=title, text=text)
            return _Validation(
                url=final_url,
                success=confidence >= GOOD_RECOVERY_CONFIDENCE or method == "provided_url_http",
                confidence=confidence,
                method=method,
                note=f"Validated with HTTP {getattr(response, 'status', 200)}.",
            )
    except HTTPError as exc:
        final_url = normalize_url(exc.url) or normalized
        if exc.code in {401, 403, 429} and final_url and not _is_disallowed_domain(final_url):
            return _Validation(
                url=final_url,
                success=True,
                confidence=0.55,
                method="provided_url_http_error"
                if method == "provided_url_http"
                else "recovery_candidate_http_error",
                note=f"HTTP {exc.code} while resolving homepage.",
            )
        if 300 <= exc.code < 400 and final_url and not _is_disallowed_domain(final_url):
            return _Validation(
                url=final_url,
                success=True,
                confidence=0.55,
                method="provided_url_http_error"
                if method == "provided_url_http"
                else "recovery_candidate_http_error",
                note=f"HTTP {exc.code} while resolving homepage.",
            )
        return _Validation(
            url=final_url,
            success=False,
            confidence=0.35,
            method="provided_url_http_error"
            if method == "provided_url_http"
            else "recovery_candidate_http_error",
            note=f"HTTP {exc.code} while resolving homepage.",
        )
    except TimeoutError:
        return _Validation(
            url=normalized,
            success=False,
            confidence=0.25,
            method="provided_url_timeout"
            if method == "provided_url_http"
            else "recovery_candidate_timeout",
            note="HTTP fetch timed out.",
        )
    except (ConnectionResetError, URLError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        return _Validation(
            url=normalized,
            success=False,
            confidence=0.3,
            method="provided_url_unverified"
            if method == "provided_url_http"
            else "recovery_candidate_unverified",
            note=str(reason),
        )


def _homepage_candidates(institution: Institution) -> list[str]:
    labels = _candidate_labels(institution.name)
    suffixes = COUNTRY_SUFFIXES.get((institution.country_code or "").upper(), FALLBACK_SUFFIXES)
    candidates: list[str] = []
    seen: set[str] = set()
    for label in labels:
        for suffix in suffixes:
            for host in (f"www.{label}.{suffix}", f"{label}.{suffix}"):
                url = f"https://{host}"
                if url not in seen:
                    seen.add(url)
                    candidates.append(url)
                if len(candidates) >= MAX_RECOVERY_ATTEMPTS:
                    return candidates
    return candidates


def _candidate_labels(name: str) -> list[str]:
    tokens = _name_tokens(name)
    if not tokens:
        return []
    labels: list[str] = []
    primary = [token for token in tokens if token not in NAME_STOPWORDS]
    if primary:
        labels.append("".join(primary))
        labels.append("".join(NAME_ABBREVIATIONS.get(token, token) for token in primary))
        labels.append(primary[0])
    acronym = "".join(token[0] for token in tokens if token not in {"of", "the", "and"})
    if len(acronym) >= 2:
        labels.append(acronym)
    output: list[str] = []
    seen: set[str] = set()
    for label in labels:
        if len(label) < 3 or label in seen:
            continue
        seen.add(label)
        output.append(label)
    return output


def _name_tokens(name: str) -> list[str]:
    return [token for token in re.split(r"[^a-z0-9]+", name.lower()) if token]


def _homepage_confidence(institution: Institution, url: str, *, title: str, text: str) -> float:
    confidence = 0.45
    if _has_country_official_suffix(institution, url):
        confidence += 0.22
    confidence += 0.18 * _domain_name_similarity(institution.name, url)
    haystack = f"{title} {text[:5000]}".lower()
    if _text_mentions_institution(institution.name, haystack):
        confidence += 0.12
    if title:
        confidence += 0.03
    return max(0.0, min(0.95, confidence))


def _domain_name_similarity(name: str, url: str) -> float:
    label = _registered_domain_label(url)
    tokens = [token for token in _name_tokens(name) if token not in NAME_STOPWORDS]
    if not tokens or not label:
        return 0.0
    compact_name = "".join(tokens)
    abbreviated = "".join(NAME_ABBREVIATIONS.get(token, token) for token in tokens)
    acronym = "".join(token[0] for token in _name_tokens(name) if token not in {"of", "the", "and"})
    candidates = [compact_name, abbreviated, acronym, *tokens]
    best = max((fuzz.ratio(label, candidate) for candidate in candidates if candidate), default=0)
    partial = max(
        (fuzz.partial_ratio(label, candidate) for candidate in candidates if candidate), default=0
    )
    token_overlap = sum(1 for token in tokens if token in label or label in token) / max(
        1, len(tokens)
    )
    return min(1.0, max(best / 100, partial / 100 * 0.9, token_overlap))


def _text_mentions_institution(name: str, text: str) -> bool:
    tokens = [token for token in _name_tokens(name) if token not in NAME_STOPWORDS]
    if not tokens:
        return False
    if sum(1 for token in tokens if token in text) >= max(1, min(2, len(tokens))):
        return True
    compact_name = "".join(tokens)
    compact_text = re.sub(r"[^a-z0-9]+", "", text.lower())
    return bool(compact_name and fuzz.partial_ratio(compact_name, compact_text[:8000]) >= 92)


def _has_country_official_suffix(institution: Institution, url: str) -> bool:
    root = _registered_domain(url)
    country_suffixes = COUNTRY_SUFFIXES.get((institution.country_code or "").upper(), ())
    suffixes = (*country_suffixes, "edu", "edu.au", "ac.uk", "ac.kr")
    return any(root.endswith(f".{suffix}") or root == suffix for suffix in suffixes)


def _is_disallowed_domain(url: str) -> bool:
    hostname = (urlparse(normalize_url(url)).hostname or "").lower()
    registered = _registered_domain(url)
    return any(
        hostname == term or hostname.endswith(f".{term}") or registered == term
        for term in DISALLOWED_DOMAIN_TERMS
    )


def _registered_domain(url: str) -> str:
    hostname = (urlparse(normalize_url(url)).hostname or "").lower()
    if not hostname:
        return ""
    extracted = _TLDEXTRACT(hostname)
    return extracted.top_domain_under_public_suffix or hostname


def _registered_domain_label(url: str) -> str:
    registered = _registered_domain(url)
    return registered.split(".", 1)[0] if registered else ""


def _can_use_provided(validation: _Validation) -> bool:
    blocked_but_same_domain = (
        validation.success
        and validation.method == "provided_url_http_error"
        and validation.confidence >= 0.5
    )
    return (
        validation.success
        and (validation.confidence >= GOOD_PROVIDED_CONFIDENCE or blocked_but_same_domain)
        and validation.url
        and not _is_disallowed_domain(validation.url)
    )


def _attempt_record(candidate: str, validation: _Validation) -> dict:
    return {
        "candidate_url": candidate,
        "resolved_url": validation.url or None,
        "success": validation.success,
        "confidence": validation.confidence,
        "method": validation.method,
        "note": validation.note,
    }


def _safe_title_and_text(html: str, final_url: str) -> tuple[str, str]:
    try:
        return extract_title_and_text(html, final_url)
    except AssertionError:
        return "", ""
