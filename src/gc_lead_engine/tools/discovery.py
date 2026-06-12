from __future__ import annotations

from urllib.parse import urljoin, urlparse

from gc_lead_engine.models import AgentPolicy, CandidatePage, HomepageResolution, Institution
from gc_lead_engine.tools.html import extract_links
from gc_lead_engine.tools.url_utils import normalize_url, same_site

POSITIVE_TERMS = {
    "international": 0.32,
    "internazionale": 0.32,
    "internazionali": 0.32,
    "internazionalizzazione": 0.32,
    "global": 0.28,
    "partnership": 0.30,
    "partnerships": 0.30,
    "rapporti internazionali": 0.34,
    "relazioni internazionali": 0.34,
    "admissions": 0.20,
    "recruitment": 0.18,
    "contact": 0.22,
    "contatti": 0.22,
    "contacts": 0.22,
    "directory": 0.16,
    "staff": 0.14,
    "personale": 0.14,
    "docenti": 0.12,
    "strutture": 0.12,
    "rubrica": 0.12,
    "pagina strutturale": 0.10,
    "people": 0.14,
    "mobility": 0.18,
    "mobilita": 0.18,
    "exchange": 0.18,
    "erasmus": 0.16,
    "accordi": 0.14,
    "cooperazione": 0.14,
}

NEGATIVE_TERMS = {
    "privacy",
    "cookie",
    "cookies",
    "login",
    "signin",
    "news",
    "event",
    "events",
    "alumni",
    "jobs",
    "careers",
    "adfs",
    "authenticate",
    "login",
    "relaystate",
    "samlrequest",
    "signin",
    "wctx",
    "wtrealm",
    "intranet",
}

COMMON_PATHS = [
    "/international",
    "/en/international",
    "/it/internazionale",
    "/internazionale",
    "/international-office",
    "/global",
    "/global-engagement",
    "/partnerships",
    "/international-partnerships",
    "/international-admissions",
    "/admissions/international",
    "/contact",
    "/contacts",
    "/contatti",
    "/directory",
    "/staff",
    "/people",
    "/en/pagina-strutturale/staff",
    "/it/pagina-strutturale/personale",
    "/it/pagina-strutturale/docenti",
    "/it/pagina-strutturale/contatti",
    "/en/pagina/academic-and-technical-administrative-staff-disciplinary-unit",
    "/it/pagina/settore-disciplinare-docenti-e-personale-tecnico-amministrativo",
    "/ateneo/organizzazione/persone",
    "/it/ricerca/organizzazione-e-infrastrutture-di-ricerca",
    "/it/con-societa-e-impresa/persone-e-comunita",
    "/it/con-societa-e-impresa/cooperazione-e-sviluppo",
    "/it/con-societa-e-impresa/imprese-e-non-profit",
    "/en/ricerca/internazionale",
    "/en/internationalstrategies",
    "/erasmus",
    "/international/erasmus",
    "/relazioni-internazionali",
    "/rapporti-internazionali",
    "/ateneo/rapporti-internazionali",
    "/ateneo/rapporti-internazionali/coordinatori-di-area-per-linternazionalizzazione",
    "/relazioni-internazionali-didattica-mobilita",
    "/it/ateneo/dimensione-internazionale",
    "/en/internazionale/internazionalizzazione",
    "/en/about-us/international-relations/area-coordinators-for-internationalisation",
]


def discover_candidate_pages(
    institution: Institution,
    homepage: HomepageResolution,
    policy: AgentPolicy,
    previous_trace: dict | None = None,
    homepage_html: str | None = None,
    sitemap_urls: list[str] | None = None,
    cms_urls: list[str] | None = None,
) -> list[CandidatePage]:
    if not homepage.resolved_url:
        return []

    failed_urls = set((previous_trace or {}).get("failed_urls", []))
    candidates: dict[str, CandidatePage] = {}

    def add(url: str, source: str, reason: str, depth: int = 0, anchor_text: str = "") -> None:
        normalized = normalize_url(url, base_url=homepage.resolved_url)
        if not normalized or normalized in candidates:
            return
        if not policy.retry_dead_pages and normalized in failed_urls:
            return
        score = score_candidate_url(normalized, anchor_text=anchor_text)
        candidates[normalized] = CandidatePage(
            institution_id=institution.id,
            url=normalized,
            source=source,
            score=score,
            reason=reason,
            depth=depth,
            already_seen=normalized in failed_urls,
        )

    add(homepage.resolved_url, "homepage", "resolved homepage", depth=0)
    for path in COMMON_PATHS:
        add(urljoin(homepage.resolved_url, path), "heuristic", f"common path {path}", depth=1)

    if homepage_html:
        for href, anchor_text in extract_links(homepage_html, homepage.resolved_url):
            normalized = normalize_url(href)
            if normalized and same_site(normalized, homepage.resolved_url):
                add(normalized, "homepage_link", "same-site homepage link", depth=1, anchor_text=anchor_text)

    for url in sitemap_urls or []:
        add(url, "sitemap", "sitemap URL matched discovery terms", depth=1)

    for url in cms_urls or []:
        add(url, "cms", "CMS API URL matched discovery terms", depth=1)

    return rank_candidate_pages(list(candidates.values()), policy, previous_trace=previous_trace)


def rank_candidate_pages(
    pages: list[CandidatePage],
    policy: AgentPolicy,
    previous_trace: dict | None = None,
) -> list[CandidatePage]:
    failed_urls = set((previous_trace or {}).get("failed_urls", []))
    rescored: list[CandidatePage] = []
    for page in pages:
        penalty = 0.25 if page.url in failed_urls and not policy.retry_dead_pages else 0.0
        depth_penalty = min(0.2, page.depth * 0.04)
        score = max(0.0, min(1.0, page.score - penalty - depth_penalty))
        rescored.append(page.model_copy(update={"score": score, "already_seen": page.url in failed_urls}))
    ranked = sorted(rescored, key=lambda item: (item.score, -item.depth, item.url), reverse=True)
    if len(ranked) <= policy.max_pages:
        return ranked

    homepage_pages = [page for page in ranked if page.source == "homepage"]
    selected: list[CandidatePage] = []
    seen: set[str] = set()
    for page in homepage_pages:
        if page.url not in seen:
            selected.append(page)
            seen.add(page.url)
    for page in ranked:
        if len(selected) >= policy.max_pages:
            break
        if page.url in seen:
            continue
        selected.append(page)
        seen.add(page.url)
    return selected


def score_candidate_url(url: str, *, anchor_text: str = "") -> float:
    parsed = urlparse(url)
    haystack = f"{parsed.path} {anchor_text}".lower().replace("-", " ").replace("_", " ")
    score = 0.08
    for term, weight in POSITIVE_TERMS.items():
        if term in haystack:
            score += weight
    if parsed.path in {"", "/"}:
        score += 0.06
    if any(term in haystack for term in NEGATIVE_TERMS):
        score -= 0.35
    if url.lower().endswith(".pdf"):
        score += 0.05
    return max(0.0, min(1.0, score))
