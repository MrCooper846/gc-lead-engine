from __future__ import annotations

from urllib.parse import unquote, urljoin, urlparse

from gc_lead_engine.locales import LocalePack, all_locale_pack, locale_pack_for_institution
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    HomepageResolution,
    Institution,
    RunMode,
)
from gc_lead_engine.tools.html import extract_links
from gc_lead_engine.tools.url_utils import normalize_url, same_site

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
    "relaystate",
    "samlrequest",
    "wctx",
    "wtrealm",
    "intranet",
}

DEEP_PROBE_EXCLUDED_TERMS = {
    "academic-partnership",
    "academic-quality",
    "academic-quality-services",
    "academic-development-and-quality",
    "accommodation",
    "admissions/agents",
    "admissions/campus-tour",
    "admissions-faq",
    "admissions/course-application-form",
    "admissions/digital-prospectus",
    "admissions/fees-and-finance",
    "admissions/how-to-apply",
    "admissions/international",
    "admissions/open-days",
    "admissionshelp",
    "apprenticeships",
    "application-process",
    "application-toolkit",
    "arriving-in-the-uk",
    "article-categories",
    "article-tags",
    "beckett-sport",
    "beckettfood",
    "business-collaborate",
    "business-and-industry/contact-us",
    "business/choose-cranfield",
    "business/develop-your-people",
    "business/maritime-knowledge-hub",
    "business-partnership",
    "business/recruitment",
    "blogs/",
    "blog/posts",
    "botanical-gardens",
    "campus-life/starting/international",
    "case-study",
    "case-studies",
    "centre-for-sustainable-soils",
    "centres-and-institutes",
    "commercialisation",
    "collaborate/our-partnerships",
    "collaborate/support-us",
    "collaborate/volunteer",
    "contact-us/complaints",
    "contact-us/contact-us",
    "contact-us/find-us",
    "contact-us/key-contacts",
    "contact-admissions",
    "contact-us/enroly",
    "contact-us/refer",
    "contact-us/request-a-call",
    "contact-us/social",
    "contact-us-1/contact-us",
    "course-search",
    "consultancy",
    "counselling",
    "college-calendar",
    "cookie-usage",
    "course-handbooks",
    "country-specific-information",
    "/courses",
    "courses/all-courses",
    "courses/free-maths-and-english-courses",
    "clearing",
    "current-students",
    "degree-apprenticeships",
    "doctoral-academy",
    "driving-in-the-uk",
    "digital-prospectus",
    "directory",
    "dbs-checks",
    "education-development-service",
    "experience/adobe-creative-campus",
    "experience/kingston-connect",
    "experience/our-campuses",
    "experience/outreach",
    "educational-representatives",
    "equality-diversity-and-inclusion",
    "edgbaston-cricket",
    "enterprise",
    "erasmus",
    "executive-development",
    "english-language-entry-requirements",
    "english-language-programmes",
    "english-language-requirements",
    "english-language-support",
    "fees-and-funding",
    "fees-funding",
    "federal-aid",
    "federal-loan",
    "forms/contact-us-enquiry",
    "form/ask-a-question",
    "international/enquiry-form",
    "course-enquiries-form",
    "funding-north-americans",
    "funding-opportunities",
    "global-village",
    "go-abroad-at-bcu",
    "global/apply",
    "global-outlook",
    "global/student-reviews",
    "global/study-abroad/advisers",
    "global/study-abroad/blog",
    "global/study-abroad/dates",
    "global/study-abroad/fees",
    "global/study-abroad/guidance",
    "global/study-abroad/modules",
    "global/study-abroad/welcome",
    "global/pre-arrival",
    "global/buddyscheme",
    "goglobal/outbound/funding-and-finance",
    "goglobal/outbound/partner-universities",
    "goglobal/outbound/studentstories",
    "goglobal/outbound/terms",
    "goglobal/outbound/year-abroad-opportunities",
    "guides/guidance-scams",
    "guides/pay-your-tuition-fees",
    "how-to-pay",
    "industry-partnership",
    "industrial-advisory",
    "immigration-and-visas",
    "immigration/enquiry",
    "international-agents",
    "international/agents",
    "agent-hub",
    "international/applying-to-essex",
    "international/degree-preparation-courses",
    "international-advice-service",
    "international/immigration-and-international-students-advice",
    "international/fees-scholarships",
    "international/brochure",
    "international/prospectus",
    "international/preparing-for-the-uk/getting-your-visa",
    "international/postgraduate",
    "international/undergraduate",
    "international/ug-direct-application",
    "international-admissions-timeline",
    "international/welcome/employability",
    "international/welcome/student-life-and-support",
    "international/welcome/study-uk",
    "international/visas-and-pre-arrival",
    "international/a-to-z-of-countries",
    "international/why-study-here",
    "international/your-application",
    "international-policing",
    "accepted-qualifications",
    "international/immigration-and-international-students-advice/student-travel-guide",
    "international/partnerships/frequently-asked-questions",
    "international/partnerships/study-online-with-upgrad",
    "partner-institutions/international-partnerships",
    "innovation-and-business",
    "jobs",
    "knowledge-exchange",
    "knowledge-base",
    "knowledge-transfer",
    "knowledge-transfer-partnership",
    "codes-of-practice",
    "ktp",
    "legal",
    "local-representatives-near-you",
    "logins",
    "my-finances",
    "modules/search",
    "news/",
    "open-days-and-events",
    "orientation-programme",
    "our-research/partnerships",
    "page not found",
    "met-sport",
    "medicine/international-student-experience",
    "mathematics-for-ai-in-real-world-systems",
    "philanthropic-partnership",
    "planning-your-travel",
    "performance-sport",
    "partners/talent-gateway",
    "phonebook",
    "pre-sessional",
    "pre-arrival-information",
    "press",
    "postgraduate-taught",
    "postgraduate-research",
    "postgraduate/research",
    "postgraduate/psychology-conversion",
    "postgraduate/law-general",
    "postgraduate/how-to-apply",
    "postgraduate/join-our-mailing-list",
    "postgraduate/postgraduate-professional-placement",
    "project",
    "research-centre",
    "research-centres",
    "research/institutes-centres",
    "research-integrity",
    "research-environment",
    "research-excellence-framework",
    "research-impact",
    "research-project",
    "research/spotlights",
    "research/stories",
    "research/showcase",
    "research/recognition",
    "research/facilities",
    "research/research-degrees",
    "researcher-development-concordat",
    "school-partnership",
    "school-partnerships",
    "schools-and-colleges",
    "search?",
    "short-courses",
    "sitemap",
    "som/people",
    "/about/staff",
    "/staff",
    "/people",
    "sportbu",
    "student-blog",
    "student-info/how-to-apply",
    "students/new/international",
    "student/it-services",
    "student-life/international",
    "student-life/what-our-international-students-say",
    "student-life/new-students-guide/international-prearrival-guide",
    "student-referral",
    "student-records",
    "student-voices",
    "student-life/welcome",
    "study/welcome",
    "student-services",
    "student/emergencies",
    "student/fees",
    "student/advice-and-support",
    "student/student-life",
    "student/values",
    "student/resources",
    "/students/contact",
    "student/travel-and-transport",
    "studying-sport-and-exercise-nutrition-as-an-international-student",
    "student-finance",
    "student-support",
    "student-life",
    "staff-and-students/student-support",
    "support/fees-and-finance",
    "subjects",
    "sustainability/contact-us",
    "sustainability",
    "sustainable-essex-programme",
    "som/expertise/sustainability",
    "studentfutures",
    "library-and-resources",
    "library-about-us",
    "library/contact",
    "library/library-contact",
    "library/library-hours",
    "law/cplp/contact-us",
    "life/colchester-campus",
    "live-recruitment",
    "maps-and-directions",
    "professional-services/student-academic-and-corporate-services",
    "subjects/english-language",
    "subjects/english-international-students",
    "subjects/global-studies",
    "subjects/international-relations",
    "undergraduate/",
    "strategic-partnership",
    "undergraduate/applying",
    "study/courses/undergraduate",
    "study/cpd",
    "study/our-icp-foundation-year-courses",
    "study/professional-and-flexible-learning",
    "study/schools-and-colleges",
    "study/subject-area",
    "study/studying-online",
    "study/undergraduate",
    "study-online",
    "study/virtual-experiences",
    "widening-participation",
    "work-with-us",
    "un-global-compact",
    "university-collections",
    "visit-us",
    "visa-advice",
    "visa-immigration-advice",
    "visas-and-immigration",
    "visas-immigration-and-cas",
    "wales-and-the-world",
    "where-can-i-travel-to-study-abroad",
    "welcome/international-students/feel-at-home",
    "welcome/international-students/support-services",
    "work-with-academics",
    "working-at-cranfield",
    "why-birmingham",
    "privacy-policy",
    "gdpr",
    "terms-of-use",
    "terms-and-conditions",
    "trial/contact-us",
    "your-country",
    "year-abroad-opportunities/visa",
    "contextual-admissions",
    "international-students/meet-us",
    "international-students/funding",
    "international-students/how-to-apply",
    "international-students/international-college",
    "international-students/courses",
    "international-students/london-pathway-college",
    "international-students/order-an-international-prospectus",
    "international-students/request-a-prospectus",
    "international-students/starting-",
    "international-students/tuition-fees",
    "international-students/get-in-touch",
    "international-students/course-fees-and-living-costs",
    "international-students/scholarships",
    "som/funding/international-scholarships",
    "international-arrival-guide",
    "meet-and-greet-service",
    "sign-up-for-messages",
    "goglobal/outbound/get-ready",
    "goglobal/outbound/parents",
    "collections/international-students",
    "visiting-study-abroad/exchange/partners",
    "it-support",
    "it-services/help",
    "international-referral-programme",
    "student-information/international-students/managing-your-money",
    "/student-information",
    "research/equine-science",
    "research/rural-economy",
    "research/the-retail-institute",
    "about-us/governance",
    "about-us/history",
    "about-us/our-campus",
    "about-us/partners-and-accreditations",
    "about-us/policies",
    "about-us/partnerships/ikon-gallery",
    "about-us/partnerships/birmingham-knowledge-quarter",
    "about/how-to-find-us",
    "about/our-partners",
    "about/our-people",
    "athena-swan",
    "structure-and-governance/our-people",
    "medicine/your-stories",
    "the-college/contact-us",
    "dylan-thomas-prize",
    "cultural-institute/contact-us",
    "school-of-education-and-social-policy/contact-us",
    "staffsite",
    "sport/",
    "/sport",
    "arena",
    "wivenhoe-park",
    "work-for-us",
    "study/open-days",
    "study/a-new-way-to-learn",
    "study/foundation",
    "study/future-skills",
    "study/graduation",
    "study/online-courses",
    "study/order-a-guide",
    "study/postgraduate-degrees",
    "study/short-course",
    "study-abroad/essex-students",
    "study-abroad/international-student-exchange-program",
    "stem/stem-development",
    "/services",
    "/tours",
}

DEEP_PROBE_CROSS_INSTITUTION_PATH_TERMS = {
    "about-brookes",
    "about-rau",
    "welcome-pakistan",
}

DEEP_PROBE_GENERIC_GUESS_PATHS = {
    "/contact-us/contact-us",
    "/global/contact-us",
    "/goglobal/contact-us",
    "/go-global/contact-us",
    "/international/global-partnerships",
    "/international-partnerships",
    "/partnerships",
    "/study/study-abroad-and-exchanges/contact-us",
    "/study-abroad/contact-us",
}

DEEP_PROBE_EXCLUDED_EXACT_PATHS = {
    "/about",
    "/about-us",
    "/admissions",
    "/experience",
    "/international/welcome",
    "/medicine",
    "/rankings",
    "/research",
    "/scholarships",
    "/searching",
    "/short",
    "/stories",
    "/student",
    "/students",
    "/study",
    "/study-abroad",
    "/study/postgraduate",
    "/undergraduate",
}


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

    locale_pack = locale_pack_for_institution(institution)
    failed_urls = set((previous_trace or {}).get("failed_urls", []))
    candidates: dict[str, CandidatePage] = {}

    def add(url: str, source: str, reason: str, depth: int = 0, anchor_text: str = "") -> None:
        normalized = normalize_url(url, base_url=homepage.resolved_url)
        if not normalized or normalized in candidates:
            return
        if deep_probe_excluded_url(normalized, policy=policy, anchor_text=anchor_text):
            return
        if policy.mode == RunMode.DEEP_PROBE and _is_deep_probe_generic_guess(
            normalized, source=source
        ):
            return
        if not policy.retry_dead_pages and normalized in failed_urls:
            return
        score = score_candidate_url(normalized, anchor_text=anchor_text, locale_pack=locale_pack)
        if policy.mode == RunMode.DEEP_PROBE:
            score = _deep_probe_score_adjustment(normalized, score)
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
    for path in locale_pack.common_paths:
        add(urljoin(homepage.resolved_url, path), "heuristic", f"common path {path}", depth=1)
    if policy.mode != RunMode.DEEP_PROBE:
        for path in _institution_specific_common_paths(homepage.resolved_url):
            add(
                urljoin(homepage.resolved_url, path),
                "heuristic",
                f"institution-specific path {path}",
                depth=1,
            )

    if homepage_html:
        for href, anchor_text in extract_links(homepage_html, homepage.resolved_url):
            normalized = normalize_url(href)
            if normalized and same_site(normalized, homepage.resolved_url):
                add(
                    normalized,
                    "homepage_link",
                    "same-site homepage link",
                    depth=1,
                    anchor_text=anchor_text,
                )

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
        if page.source != "named_lead_probe" and deep_probe_excluded_url(page.url, policy=policy):
            continue
        penalty = 0.25 if page.url in failed_urls and not policy.retry_dead_pages else 0.0
        depth_penalty = min(0.2, page.depth * 0.04)
        score = page.score
        if policy.mode == RunMode.DEEP_PROBE:
            score = _deep_probe_score_adjustment(page.url, score)
        score = max(0.0, min(1.0, score - penalty - depth_penalty))
        rescored.append(
            page.model_copy(update={"score": score, "already_seen": page.url in failed_urls})
        )
    ranked = sorted(rescored, key=_candidate_rank_key, reverse=True)
    if len(ranked) <= policy.max_pages:
        return ranked

    discovered_pages = [
        page for page in ranked if page.source != "homepage" and page.source != "heuristic"
    ]
    discovered_limit = max(1, policy.max_pages // 3)
    protected_pages = [
        *[page for page in ranked if page.source == "homepage"],
        *discovered_pages[:discovered_limit],
        *[page for page in ranked if page.source == "heuristic"],
    ]
    selected: list[CandidatePage] = []
    seen: set[str] = set()
    for page in protected_pages:
        if len(selected) >= policy.max_pages:
            break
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
    return sorted(selected, key=_candidate_rank_key, reverse=True)


def _candidate_rank_key(page: CandidatePage) -> tuple[float, int, int, str]:
    return (page.score, _deep_probe_priority(page.url), -page.depth, page.url)


def _deep_probe_priority(url: str) -> int:
    path = (urlparse(url).path or "").rstrip("/").lower()
    if path in {"/global/contact", "/global/global-partnerships"}:
        return 2
    if path.endswith("/contact-us"):
        return 0
    return 1


def score_candidate_url(
    url: str,
    *,
    anchor_text: str = "",
    locale_pack: LocalePack | None = None,
) -> float:
    parsed = urlparse(url)
    haystack = f"{parsed.path} {anchor_text}".lower().replace("-", " ").replace("_", " ")
    score = 0.08
    pack = locale_pack or all_locale_pack()
    for term, weight in pack.discovery_positive_terms.items():
        if term in haystack:
            score += weight
    if parsed.path in {"", "/"}:
        score += 0.06
    if any(term in haystack for term in NEGATIVE_TERMS):
        score -= 0.35
    if url.lower().endswith(".pdf"):
        score += 0.05
    return max(0.0, min(1.0, score))


def _deep_probe_score_adjustment(url: str, score: float) -> float:
    parsed = urlparse(url)
    path = (parsed.path or "").lower().replace("_", "-")
    adjusted = score
    if any(
        term in path
        for term in (
            "contact-us",
            "get-in-touch",
        )
    ):
        adjusted += 0.24
    elif path in {"/contact", "/contacts"}:
        adjusted += 0.06
    if path.rstrip("/") in {"/global/contact", "/global/global-partnerships"}:
        adjusted += 0.50
    if any(
        term in path
        for term in (
            "country-specific-information",
            "your-country",
            "entry-requirements",
            "english-language-requirements",
            "approved-tests",
            "student-courses",
        )
    ):
        adjusted -= 0.16
    return max(0.0, min(1.0, adjusted))


def deep_probe_excluded_url(
    url: str,
    *,
    policy: AgentPolicy,
    anchor_text: str = "",
) -> bool:
    if policy.mode != RunMode.DEEP_PROBE:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith(
        (
            "blackboard.",
            "canvas.",
            "experience.",
            "help.",
            "howto.",
            "hymsvle.",
            "intranet.",
            "intadvice.",
            "london.",
            "support.",
        )
    ):
        return True
    if host.endswith(".sharepoint.com"):
        return True
    query = parsed.query.lower()
    if query in {"highvis", "lowvis"}:
        return True
    path = parsed.path.rstrip("/").lower()
    if path in DEEP_PROBE_EXCLUDED_EXACT_PATHS:
        return True
    if path.endswith(".pdf"):
        return True
    if path.startswith("/cdn-cgi/"):
        return True
    if path.endswith("/search"):
        return True
    if _is_deep_probe_partner_profile_url(parsed.path):
        return True
    haystack = unquote(f"{parsed.path} {parsed.query} {anchor_text}").lower().replace("_", "-")
    if any(term in haystack for term in DEEP_PROBE_EXCLUDED_TERMS):
        return True
    return any(term in haystack for term in DEEP_PROBE_CROSS_INSTITUTION_PATH_TERMS)


def _is_deep_probe_partner_profile_url(path: str) -> bool:
    normalized = (path or "").lower().replace("_", "-")
    if "global-partnerships-map" in normalized:
        return True
    if "/global-partnerships/" not in normalized:
        return False
    return not any(
        term in normalized
        for term in ("/contact", "contact-", "/team", "team.", "/office", "office-")
    )


def _is_deep_probe_generic_guess(url: str, *, source: str) -> bool:
    if source != "heuristic":
        return False
    parsed = urlparse(url)
    path = (parsed.path or "").rstrip("/") or "/"
    return path.lower() in DEEP_PROBE_GENERIC_GUESS_PATHS


def _institution_specific_common_paths(homepage_url: str) -> list[str]:
    label = _homepage_label(homepage_url)
    if not label:
        return []
    paths = [
        f"/international/{label}-global-partnerships",
        f"/global/{label}-global-partnerships",
    ]
    if label == "leeds":
        paths.extend(
            [
                "/business-partnerships/doc/commercialisation",
                "/business-partnerships-access-expertise/doc/access-innovate-uk-funding",
                "/business-partnerships-access-expertise/doc/knowledge-transfer-partnerships",
                "/business-partnerships-access-expertise/doc/work-with-academics",
                "/business-partnerships-apprenticeships/doc/setting-apprenticeship",
                "/business-partnerships/doc/recruit-students",
                "/philanthropic-partnerships",
            ]
        )
    if label == "hw":
        paths.extend(
            [
                (
                    "/about/professional-services/governance-and-legal-services/policy-and-governance/"
                    "secretariat/university-executive/university-executive-committees/"
                    "programme-management-board/partnerships-management-and-approval-group"
                ),
                "/about/professional-services/registry-services/academic-registry",
                (
                    "/about/professional-services/registry-services/academic-registry/"
                    "academic-quality/academic-partnerships-and-accreditation"
                ),
                (
                    "/about/professional-services/registry-services/academic-registry/"
                    "academic-quality/academic-partnerships-and-accreditation/accreditation"
                ),
                (
                    "/about/our-schools/engineering-and-physical-sciences/research/"
                    "research-centres-and-strategic-partnerships"
                ),
                (
                    "/about/our-schools/engineering-and-physical-sciences/research/"
                    "research-centres-and-strategic-partnerships/optical-molecular-sensing-and-imaging-irc"
                ),
                "/about/our-schools/energy-geoscience-infrastructure-and-society/working-with-industry/knowledge-transfer-partnerships",
            ]
        )
    return paths


def _homepage_label(homepage_url: str) -> str:
    hostname = (urlparse(homepage_url).hostname or "").lower()
    parts = [part for part in hostname.split(".") if part and part != "www"]
    if not parts:
        return ""
    if len(parts) >= 3 and tuple(parts[-2:]) in {("ac", "uk"), ("edu", "au")}:
        return parts[-3]
    if len(parts) >= 2:
        return parts[-2]
    return parts[0]
