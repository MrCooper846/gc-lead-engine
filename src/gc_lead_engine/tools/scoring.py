from __future__ import annotations

import re

from gc_lead_engine.models import AgentPolicy, Contact, ContactStatus, ContactType, Institution
from gc_lead_engine.tools.url_utils import site_root

HIGH_VALUE_TERMS = {
    ContactType.PARTNERSHIPS: (
        "partnership",
        "partnerships",
        "strategic partnerships",
        "international relations",
        "relazioni internazionali",
        "rapporti internazionali",
    ),
    ContactType.GLOBAL_ENGAGEMENT: (
        "global engagement",
        "global office",
        "international office",
        "internationalisation",
        "internationalization",
        "internazionalizzazione",
        "dimensione internazionale",
    ),
    ContactType.INTERNATIONAL_ADMISSIONS: (
        "international admissions",
        "international recruitment",
        "student recruitment",
    ),
    ContactType.GENERIC_INTERNATIONAL: (
        "international",
        "internazionale",
        "internazionali",
        "mobility",
        "mobilità",
        "mobilita",
        "exchange",
        "erasmus",
    ),
}
NEGATIVE_TERMS = (
    "accommodation",
    "accommodation office",
    "applicant",
    "application",
    "apply",
    "careers",
    "conference sales",
    "conference",
    "course enquiries",
    "enrolment",
    "enrollment",
    "finance",
    "foundation year",
    "helpdesk",
    "hr",
    "human resources",
    "it support",
    "media",
    "non-university student accommodation",
    "payroll",
    "press",
    "privacy",
    "programme enquiries",
    "prospective student",
    "prospective students",
    "registry",
    "scholarship",
    "scholarships",
    "student accommodation",
    "student homes",
    "student welfare",
    "tuition fees",
)
HARD_NEGATIVE_LOCALPART_TERMS = (
    "accommodation",
    "alumni",
    "careers",
    "conference",
    "events",
    "finance",
    "helpdesk",
    "homes",
    "housing",
    "hr",
    "media",
    "payroll",
    "press",
    "protocollo",
    "registry",
    "richiesta",
    "codicifiscali",
    "federazioneweb",
    "studenthomes",
    "support",
)
RELEVANT_MAILBOX_TERMS = (
    "cooperation",
    "cooperazione",
    "erasmus",
    "exchange",
    "global",
    "globalopportunities",
    "international",
    "internationaldesk",
    "internazionale",
    "internazionali",
    "mobstud",
    "mobility",
    "mobilita",
    "intstrat",
    "partnership",
    "relations",
    "relint",
    "studyabroad",
)
STRONG_POSITIVE_TERMS = (
    "global engagement",
    "global office",
    "global opportunities",
    "international cooperation",
    "international office",
    "international partnership",
    "international partnerships",
    "international relations",
    "internationalisation",
    "internationalization",
    "internazionalizzazione",
    "relazioni internazionali",
    "rapporti internazionali",
    "dimensione internazionale",
    "mobilita internazionale",
    "mobilità internazionale",
    "mobility",
    "office of global engagement",
    "partnerships",
    "strategic partnership",
    "strategic partnerships",
    "study abroad",
)
WEAK_POSITIVE_TERMS = (
    "erasmus",
    "exchange",
    "global",
    "international",
    "internazionale",
    "internazionali",
    "mobilita",
    "mobilità",
    "overseas",
)
STRUCTURAL_NEGATIVE_TERMS = (
    "privacy",
    "cookie",
    "noreply",
    "no-reply",
)
SENIOR_TERMS = ("director", "head", "manager", "officer", "coordinator", "vice", "dean")


def score_contacts(
    institution: Institution,
    contacts: list[Contact],
    policy: AgentPolicy,
) -> tuple[list[Contact], list[Contact]]:
    approved: list[Contact] = []
    rejected: list[Contact] = []
    for contact in contacts:
        scored = score_contact(institution, contact, policy)
        if scored.confidence >= policy.min_contact_confidence and scored.status != ContactStatus.REJECTED:
            approved.append(scored)
        else:
            rejected.append(scored)
    return approved, rejected


def rank_contacts_for_output(institution: Institution, contacts: list[Contact]) -> list[Contact]:
    return sorted(contacts, key=lambda contact: _output_rank_key(institution, contact), reverse=True)


def score_contact(institution: Institution, contact: Contact, policy: AgentPolicy) -> Contact:
    role_scope = _role_scope_text(contact)
    evidence_scope = _evidence_scope_text(contact)
    broad_scope = _contact_haystack(contact)
    localpart = contact.email.split("@", 1)[0].lower() if contact.email else ""
    scoped_text = f"{role_scope} {evidence_scope}"
    reasons: list[str] = []
    score = contact.confidence
    hard_reject = _hard_reject_reason(contact, role_scope, evidence_scope, localpart)
    if hard_reject:
        return _scored_copy(
            contact,
            confidence=0.0,
            contact_type=ContactType.UNKNOWN,
            status=ContactStatus.REJECTED,
            reasons=[hard_reject],
        )

    if contact.email:
        score += 0.08
        reasons.append("has_email")
    else:
        score -= 0.25
        reasons.append("missing_email")

    if contact.name:
        score += 0.05
        reasons.append("has_name")

    contact_type, type_score = classify_contact_type(role_scope)
    if contact_type == ContactType.UNKNOWN:
        contact_type, type_score = classify_contact_type(evidence_scope)
    if contact_type != ContactType.UNKNOWN:
        score += type_score
        reasons.append(contact_type.value)
    elif not _has_relevant_mailbox(localpart):
        score -= 0.30
        reasons.append("no_relevant_scope")

    if any(term in role_scope for term in SENIOR_TERMS):
        score += 0.06
        reasons.append("senior_role")

    if "generic_inbox" in contact.cleanup_flags:
        if _has_relevant_scope(role_scope, evidence_scope, localpart):
            score -= 0.03
            reasons.append("scoped_generic_inbox")
        else:
            score -= 0.45
            reasons.append("unscoped_generic_inbox")

    if contact.email and institution.homepage_url:
        if _email_domain_matches_homepage(contact.email, institution.homepage_url, institution=institution):
            score += 0.05
            reasons.append("domain_match")
        else:
            score -= 0.08
            reasons.append("domain_mismatch")
            if not contact.name and not contact.role:
                score -= 0.20
                reasons.append("unscoped_external_contact")

    if any(term in scoped_text for term in NEGATIVE_TERMS) and not _has_strong_positive(scoped_text):
        score -= 0.35
        reasons.append("negative_signal")

    if any(term in broad_scope for term in STRUCTURAL_NEGATIVE_TERMS) and not _has_relevant_scope(
        role_scope, evidence_scope, localpart
    ):
        score -= 0.20
        reasons.append("structural_negative_signal")

    if _is_document_source(contact) and not _has_role_or_mailbox_relevance(role_scope, localpart):
        score -= 0.20
        reasons.append("weak_document_context")

    if not _has_relevant_scope(role_scope, evidence_scope, localpart):
        score -= 0.25
        reasons.append("insufficient_relevant_scope")

    if contact.email_source == "inferred" and policy.require_review_for_inferred_emails:
        status = ContactStatus.NEEDS_REVIEW
        score -= 0.12
        reasons.append("inferred_email_requires_review")
    elif score >= policy.min_contact_confidence:
        status = ContactStatus.QUALIFIED
    else:
        status = ContactStatus.REJECTED

    return _scored_copy(contact, confidence=score, contact_type=contact_type, status=status, reasons=reasons)


def classify_contact_type(haystack: str) -> tuple[ContactType, float]:
    for contact_type, terms in HIGH_VALUE_TERMS.items():
        if any(term in haystack for term in terms):
            if contact_type == ContactType.PARTNERSHIPS:
                return contact_type, 0.20
            if contact_type == ContactType.GLOBAL_ENGAGEMENT:
                return contact_type, 0.18
            if contact_type == ContactType.INTERNATIONAL_ADMISSIONS:
                return contact_type, 0.12
            return contact_type, 0.10
    if "admissions" in haystack:
        return ContactType.GENERIC_ADMISSIONS, 0.04
    return ContactType.UNKNOWN, 0.0


def _scored_copy(
    contact: Contact,
    *,
    confidence: float,
    contact_type: ContactType,
    status: ContactStatus,
    reasons: list[str],
) -> Contact:
    score = max(0.0, min(1.0, confidence))
    return contact.model_copy(
        update={
            "confidence": score,
            "score": score,
            "score_reason": ", ".join(reasons) or "no scoring signals",
            "contact_type": contact_type,
            "status": status,
        }
    )


def _hard_reject_reason(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
    localpart: str,
) -> str | None:
    if not contact.email:
        return None
    if localpart.startswith(("noreply", "no-reply", "donotreply", "do-not-reply")):
        return "junk_mailbox"
    if _is_auth_shell_source(contact):
        return "auth_shell_page"
    if _is_certified_email_address(contact.email) and not _has_relevant_mailbox(localpart):
        return "certified_generic_mailbox"
    if _is_document_source(contact) and not _email_domain_matches_any_source(contact.email, contact):
        return "external_document_contact"
    if any(term in localpart for term in HARD_NEGATIVE_LOCALPART_TERMS):
        return "irrelevant_mailbox"
    scoped_text = f"{role_scope} {evidence_scope}"
    if (
        any(term in scoped_text for term in NEGATIVE_TERMS)
        and not _has_strong_positive(scoped_text)
        and not _has_relevant_mailbox(localpart)
    ):
        return "irrelevant_scope"
    return None


def _has_relevant_scope(role_scope: str, evidence_scope: str, localpart: str) -> bool:
    scoped_text = f"{role_scope} {evidence_scope}"
    return _has_strong_positive(scoped_text) or _has_relevant_mailbox(localpart)


def _has_role_or_mailbox_relevance(role_scope: str, localpart: str) -> bool:
    return _has_strong_positive(role_scope) or _has_relevant_mailbox(localpart)


def _has_strong_positive(text: str) -> bool:
    return any(term in text for term in STRONG_POSITIVE_TERMS) or (
        any(term in text for term in WEAK_POSITIVE_TERMS)
        and any(
            term in text
            for term in (
                "office",
                "ufficio",
                "partnership",
                "relations",
                "relazioni",
                "rapporti",
                "cooperation",
                "cooperazione",
                "mobility",
                "mobilita",
            )
        )
    )


def _has_relevant_mailbox(localpart: str) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    return any(term in compact for term in RELEVANT_MAILBOX_TERMS)


def _contact_haystack(contact: Contact) -> str:
    parts = [
        contact.name,
        contact.role,
        contact.email,
        contact.department,
        " ".join(contact.source_urls),
        " ".join(item.snippet or "" for item in contact.evidence),
        " ".join(contact.cleanup_flags),
    ]
    return re.sub(r"\s+", " ", " ".join(part or "" for part in parts).lower())


def _role_scope_text(contact: Contact) -> str:
    parts = [contact.name, contact.role, contact.department, contact.email]
    return re.sub(r"\s+", " ", " ".join(part or "" for part in parts).lower())


def _evidence_scope_text(contact: Contact) -> str:
    snippets = []
    for item in contact.evidence:
        snippets.append(re.sub(r"[^a-z0-9]+", " ", item.source_url.lower()))
        snippet = (item.snippet or "").lower()
        if contact.email and contact.email in snippet:
            snippets.append(_window_around(snippet, contact.email, radius=80))
        elif item.evidence_type.value == "mailto":
            snippets.append(snippet)
    return re.sub(r"\s+", " ", " ".join(snippets).lower())


def _window_around(text: str, needle: str, *, radius: int) -> str:
    index = text.find(needle.lower())
    if index < 0:
        return text[: radius * 2]
    return text[max(0, index - radius) : index + len(needle) + radius]


def _email_domain_matches_homepage(
    email: str,
    homepage_url: str,
    *,
    institution: Institution | None = None,
) -> bool:
    email_domain = email.split("@", 1)[1].lower()
    home_root = site_root(homepage_url)
    email_root = site_root(f"https://{email_domain}")
    if not home_root or not email_root:
        return False
    if email_root == home_root or email_domain.endswith(home_root):
        return True
    if institution and email_root.endswith(".ac.uk") and home_root.endswith(".ac.uk"):
        return _ac_uk_domain_matches_institution_name(email_root, institution.name)
    return False


def _ac_uk_domain_matches_institution_name(email_root: str, institution_name: str) -> bool:
    label = email_root.removesuffix(".ac.uk").rsplit(".", 1)[-1]
    if len(label) < 4:
        return False
    tokens = {
        token
        for token in re.split(r"[^a-z0-9]+", institution_name.lower())
        if len(token) >= 4 and token not in {"university", "college", "london"}
    }
    return label in tokens


def _is_document_source(contact: Contact) -> bool:
    urls = [*contact.source_urls, *(item.source_url for item in contact.evidence)]
    return any(_looks_like_document_url(url) for url in urls)


def _is_certified_email_address(email: str) -> bool:
    domain = email.split("@", 1)[1].lower()
    return domain.startswith("pec.") or ".pec." in domain or domain.endswith(".pec.it")


def _email_domain_matches_any_source(email: str, contact: Contact) -> bool:
    urls = [*contact.source_urls, *(item.source_url for item in contact.evidence)]
    return any(_email_domain_matches_homepage(email, url) for url in urls)


def _is_auth_shell_source(contact: Contact) -> bool:
    urls = [*contact.source_urls, *(item.source_url for item in contact.evidence)]
    auth_terms = (
        "/adfs/",
        "/login",
        "/signin",
        "authenticate.aspx",
        "samlrequest=",
        "relaystate=",
        "wtrealm=",
        "wctx=",
    )
    return any(any(term in url.lower() for term in auth_terms) for url in urls)


def _looks_like_document_url(url: str) -> bool:
    lowered = url.lower().split("?", 1)[0].split("#", 1)[0]
    return lowered.endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"))


def _output_rank_key(institution: Institution, contact: Contact) -> tuple[float, float, float, float, float, float]:
    role_scope = _role_scope_text(contact)
    localpart = contact.email.split("@", 1)[0].lower() if contact.email else ""
    same_domain = (
        1.0
        if contact.email
        and institution.homepage_url
        and _email_domain_matches_homepage(contact.email, institution.homepage_url, institution=institution)
        else 0.0
    )
    relevance = 1.0 if _has_role_or_mailbox_relevance(role_scope, localpart) else 0.0
    type_rank = {
        ContactType.PARTNERSHIPS: 5.0,
        ContactType.GLOBAL_ENGAGEMENT: 4.0,
        ContactType.INTERNATIONAL_ADMISSIONS: 3.0,
        ContactType.GENERIC_INTERNATIONAL: 2.0,
        ContactType.GENERIC_ADMISSIONS: 1.0,
    }.get(contact.contact_type, 0.0)
    has_name = 1.0 if contact.name else 0.0
    non_document = 0.0 if _is_document_source(contact) else 1.0
    return (
        same_domain,
        relevance,
        contact.confidence,
        type_rank,
        has_name,
        non_document,
    )
