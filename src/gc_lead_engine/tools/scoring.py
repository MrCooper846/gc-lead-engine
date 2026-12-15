from __future__ import annotations

import re

from gc_lead_engine.locales import LocalePack, all_locale_pack, locale_pack_for_institution
from gc_lead_engine.models import AgentPolicy, Contact, ContactStatus, ContactType, Institution
from gc_lead_engine.tools.url_utils import site_root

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
    "library",
    "library and learning",
    "library services",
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
BASE_HARD_NEGATIVE_LOCALPART_TERMS = (
    "accommodation",
    "alumni",
    "careers",
    "conference",
    "events",
    "federalaid",
    "finance",
    "helpdesk",
    "homes",
    "housing",
    "hr",
    "learning",
    "library",
    "libraryandlearning",
    "loans",
    "media",
    "payroll",
    "press",
    "publicrelations",
    "protocol",
    "registrar",
    "registry",
    "schoolsandcolleges",
    "schoolandcollege",
    "studenthomes",
    "support",
    "webteam",
    "webmaster",
)
STRUCTURAL_NEGATIVE_TERMS = (
    "privacy",
    "cookie",
    "noreply",
    "no-reply",
)
SENIOR_TERMS = ("director", "head", "manager", "officer", "coordinator", "vice", "dean")
PAGE_HEADING_NAME_TERMS = (
    "agents portal",
    "apply to become",
    "english language requirement",
    "english language requirements",
    "entry requirement",
    "entry requirements",
    "faq",
    "faq items",
    "international fees",
    "scholarship",
    "scholarships",
    "tuition fees",
)


def score_contacts(
    institution: Institution,
    contacts: list[Contact],
    policy: AgentPolicy,
) -> tuple[list[Contact], list[Contact]]:
    approved: list[Contact] = []
    rejected: list[Contact] = []
    for contact in contacts:
        scored = score_contact(institution, contact, policy)
        if (
            scored.confidence >= policy.min_contact_confidence
            and scored.status != ContactStatus.REJECTED
        ):
            approved.append(scored)
        else:
            rejected.append(scored)
    return approved, rejected


def rank_contacts_for_output(institution: Institution, contacts: list[Contact]) -> list[Contact]:
    return sorted(
        contacts, key=lambda contact: _output_rank_key(institution, contact), reverse=True
    )


def score_contact(institution: Institution, contact: Contact, policy: AgentPolicy) -> Contact:
    contact = _clear_institution_name_contact(contact, institution)
    malformed_name_reject = _malformed_roleless_name_reason(contact)
    if malformed_name_reject:
        return _scored_copy(
            contact,
            confidence=0.0,
            contact_type=ContactType.UNKNOWN,
            status=ContactStatus.REJECTED,
            reasons=[malformed_name_reject],
        )
    contact = _clear_malformed_contact_name(contact)
    locale_pack = locale_pack_for_institution(institution)
    role_scope = _role_scope_text(contact)
    evidence_scope = _evidence_scope_text(contact)
    broad_scope = _contact_haystack(contact)
    localpart = contact.email.split("@", 1)[0].lower() if contact.email else ""
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    official_recruitment_listing = _is_official_external_recruitment_listing(
        institution,
        contact,
        evidence_scope=evidence_scope,
        broad_scope=broad_scope,
    )
    official_internal_context = _is_official_internal_context(institution, contact)
    reasons: list[str] = []
    score = contact.confidence
    hard_reject = _hard_reject_reason(
        institution,
        contact,
        role_scope,
        evidence_scope,
        localpart,
        locale_pack,
        official_recruitment_listing=official_recruitment_listing,
        official_internal_context=official_internal_context,
    )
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
        if _name_looks_like_page_heading(contact.name):
            score -= 0.35
            reasons.append("page_heading_as_name")

    contact_type, type_score = classify_contact_type(role_scope, locale_pack=locale_pack)
    if contact_type == ContactType.UNKNOWN:
        contact_type, type_score = classify_contact_type(evidence_scope, locale_pack=locale_pack)
    if contact_type != ContactType.UNKNOWN:
        score += type_score
        reasons.append(contact_type.value)
    elif official_internal_context:
        reasons.append("official_internal_context")
    elif not _has_relevant_mailbox(localpart, locale_pack):
        score -= 0.30
        reasons.append("no_relevant_scope")

    if any(term in role_scope for term in SENIOR_TERMS):
        score += 0.06
        reasons.append("senior_role")

    if "generic_inbox" in contact.cleanup_flags:
        if official_recruitment_listing or _has_relevant_scope(
            role_scope, evidence_scope, localpart, locale_pack
        ):
            score -= 0.03
            reasons.append("scoped_generic_inbox")
        else:
            score -= 0.45
            reasons.append("unscoped_generic_inbox")

    if (
        contact.email
        and not contact.name
        and not contact.role
        and not _has_relevant_mailbox(localpart, locale_pack)
        and not official_recruitment_listing
        and not official_internal_context
    ):
        score -= 0.30
        reasons.append("unscoped_roleless_email")
        if not _has_contact_directory_source(contact):
            score -= 0.15
            reasons.append("weak_identity_source")
        if _is_regex_only_source(contact) and not _has_contact_directory_source(contact):
            score -= 0.15
            reasons.append("weak_regex_only")

    if contact.email and institution.homepage_url:
        if _email_domain_matches_homepage(
            contact.email, institution.homepage_url, institution=institution
        ):
            score += 0.05
            reasons.append("domain_match")
        else:
            score -= 0.08
            reasons.append("domain_mismatch")
            if official_recruitment_listing:
                reasons.append("official_recruitment_listing")
            elif _is_generic_external_mailbox(localpart):
                score -= 0.45
                reasons.append("external_generic_inbox")
            elif not contact.name and not contact.role:
                score -= 0.20
                reasons.append("unscoped_external_contact")

    if (
        not official_recruitment_listing
        and not official_internal_context
        and any(term in scoped_text for term in NEGATIVE_TERMS)
        and not _has_strong_positive(scoped_text, locale_pack)
    ):
        score -= 0.35
        reasons.append("negative_signal")

    if any(term in broad_scope for term in STRUCTURAL_NEGATIVE_TERMS) and not _has_relevant_scope(
        role_scope, evidence_scope, localpart, locale_pack
    ):
        score -= 0.20
        reasons.append("structural_negative_signal")

    if _is_document_source(contact) and not _has_role_or_mailbox_relevance(
        role_scope, localpart, locale_pack
    ):
        score -= 0.20
        reasons.append("weak_document_context")

    if (
        not official_recruitment_listing
        and not official_internal_context
        and not _has_relevant_scope(role_scope, evidence_scope, localpart, locale_pack)
    ):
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

    return _scored_copy(
        contact, confidence=score, contact_type=contact_type, status=status, reasons=reasons
    )


def classify_contact_type(
    haystack: str,
    *,
    locale_pack: LocalePack | None = None,
) -> tuple[ContactType, float]:
    pack = locale_pack or all_locale_pack()
    for contact_type, terms in pack.high_value_terms.items():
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
    institution: Institution,
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
    localpart: str,
    locale_pack: LocalePack,
    *,
    official_recruitment_listing: bool = False,
    official_internal_context: bool = False,
) -> str | None:
    if contact.name and not contact.role and _name_looks_like_page_heading(contact.name):
        return "page_heading_as_name"
    if _is_student_person_contact(contact, role_scope):
        return "student_person_contact"
    if _is_generic_executive_without_email(contact, role_scope):
        return "generic_executive_without_email"
    if _is_project_academic_without_email(contact, role_scope, evidence_scope):
        return "project_academic_without_email"
    if _is_external_partner_person_without_email(contact, role_scope, evidence_scope):
        return "external_partner_person_without_email"
    if _is_executive_education_story_person_without_email(contact, role_scope, evidence_scope):
        return "executive_education_story_person_without_email"
    if _is_non_person_emailless_contact(contact, role_scope, evidence_scope):
        return "non_person_emailless_contact"
    if not contact.email:
        return None
    if _is_page_not_found_source(contact):
        return "page_not_found_source"
    if _is_search_result_source_contact(contact, role_scope, evidence_scope):
        return "search_result_source_contact"
    if _is_hr_service_contact(contact, role_scope, evidence_scope):
        return "irrelevant_hr_contact"
    if _is_historical_project_contact(contact, role_scope, evidence_scope):
        return "irrelevant_project_contact"
    if _is_research_admin_or_centre_contact(contact, role_scope, evidence_scope):
        return "irrelevant_research_contact"
    if _is_research_or_graduate_school_service_mailbox(
        contact, role_scope, evidence_scope, localpart
    ):
        return "irrelevant_research_contact"
    if _is_academic_school_service_mailbox(contact, evidence_scope, localpart):
        return "academic_school_service_mailbox"
    if _is_schools_liaison_mailbox(contact, role_scope, evidence_scope, localpart):
        return "schools_liaison_mailbox"
    if _is_unapproved_relevant_alternate_domain_contact(
        institution,
        contact,
        localpart,
        locale_pack,
        official_recruitment_listing=official_recruitment_listing,
    ):
        return "unapproved_alternate_domain"
    if _is_roleless_generic_mailbox(
        contact,
        localpart,
        locale_pack,
        official_recruitment_listing=official_recruitment_listing,
    ):
        return "irrelevant_mailbox"
    if _is_generic_admissions_or_registration_mailbox(
        localpart,
        official_recruitment_listing=official_recruitment_listing,
    ):
        return "generic_admissions_mailbox"
    if _is_academic_quality_governance_contact(contact, localpart, evidence_scope):
        return "academic_quality_governance_contact"
    if _is_immigration_or_visa_contact(contact, role_scope, evidence_scope, localpart, locale_pack):
        return "immigration_or_visa_contact"
    if _is_international_student_advice_contact(contact, role_scope, evidence_scope, localpart):
        return "international_student_advice_contact"
    if _is_global_village_or_student_ambassador_contact(contact, role_scope, evidence_scope):
        return "student_ambassador_contact"
    if _is_international_agent_contact(contact, role_scope, evidence_scope):
        return "international_agent_contact"
    if _is_business_school_academic_profile_contact(contact, role_scope, evidence_scope):
        return "irrelevant_academic_profile"
    if _is_irrelevant_academic_profile_contact(contact, role_scope, evidence_scope):
        return "irrelevant_academic_profile"
    if localpart.startswith(("noreply", "no-reply", "donotreply", "do-not-reply")):
        return "junk_mailbox"
    if _is_machine_generated_localpart(localpart):
        return "machine_generated_mailbox"
    if _is_auth_shell_source(contact):
        return "auth_shell_page"
    if _is_certified_email_address(contact.email) and not _has_relevant_mailbox(
        localpart, locale_pack
    ):
        return "certified_generic_mailbox"
    if _is_document_source(contact) and not _email_domain_matches_any_source(
        contact.email, contact
    ):
        return "external_document_contact"
    hard_negative_localparts = (
        *BASE_HARD_NEGATIVE_LOCALPART_TERMS,
        *locale_pack.hard_negative_localpart_terms,
    )
    if any(term in localpart for term in ("library", "libraryandlearning", "learning")):
        return "irrelevant_mailbox"
    if (
        any(term in localpart for term in hard_negative_localparts)
        and not official_recruitment_listing
        and not official_internal_context
    ):
        return "irrelevant_mailbox"
    if _is_public_relations_mailbox(localpart):
        return "irrelevant_mailbox"
    if _is_short_unscoped_mailbox(
        localpart,
        contact,
        locale_pack,
        official_recruitment_listing=official_recruitment_listing,
    ):
        return "irrelevant_mailbox"
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if (
        any(term in scoped_text for term in NEGATIVE_TERMS)
        and not _has_strong_positive(scoped_text, locale_pack)
        and not _has_relevant_mailbox(localpart, locale_pack)
        and not official_recruitment_listing
        and not official_internal_context
    ):
        return "irrelevant_scope"
    return None


def _has_relevant_scope(
    role_scope: str,
    evidence_scope: str,
    localpart: str,
    locale_pack: LocalePack,
) -> bool:
    scoped_text = f"{role_scope} {evidence_scope}"
    return _has_strong_positive(scoped_text, locale_pack) or _has_relevant_mailbox(
        localpart, locale_pack
    )


def _has_role_or_mailbox_relevance(
    role_scope: str,
    localpart: str,
    locale_pack: LocalePack,
) -> bool:
    return _has_strong_positive(role_scope, locale_pack) or _has_relevant_mailbox(
        localpart, locale_pack
    )


def _has_strong_positive(text: str, locale_pack: LocalePack) -> bool:
    return any(term in text for term in locale_pack.strong_positive_terms) or (
        any(term in text for term in locale_pack.weak_positive_terms)
        and any(term in text for term in locale_pack.positive_context_terms)
    )


def _has_relevant_mailbox(localpart: str, locale_pack: LocalePack) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    return any(term in compact for term in locale_pack.relevant_mailbox_terms)


def _name_looks_like_page_heading(name: str) -> bool:
    compact = re.sub(r"\s+", " ", name.strip().lower())
    return any(term in compact for term in PAGE_HEADING_NAME_TERMS)


def _clear_institution_name_contact(contact: Contact, institution: Institution) -> Contact:
    if not contact.name:
        return contact
    contact_name = re.sub(r"[^a-z0-9]+", "", contact.name.lower())
    institution_name = re.sub(r"[^a-z0-9]+", "", institution.name.lower())
    if contact_name and institution_name and contact_name == institution_name:
        return contact.model_copy(update={"name": None})
    return contact


def _malformed_roleless_name_reason(contact: Contact) -> str | None:
    if not contact.name or contact.role:
        return None
    if _name_looks_like_page_heading(contact.name):
        return None
    if _name_looks_like_malformed_extraction(contact.name):
        return "malformed_contact_name"
    return None


def _clear_malformed_contact_name(contact: Contact) -> Contact:
    if not contact.name or not _name_looks_like_malformed_extraction(contact.name):
        return contact
    if _name_looks_like_page_heading(contact.name):
        return contact
    return contact.model_copy(
        update={
            "name": None,
            "cleanup_flags": [*contact.cleanup_flags, "malformed_name_removed"],
        }
    )


def _name_looks_like_malformed_extraction(name: str) -> bool:
    text = re.sub(r"\s+", " ", name.strip())
    if not text:
        return False
    lowered = text.lower()
    if text[:1] in {".", ",", ";", ":"}:
        return True
    if "." in text and not re.search(r"\b(?:dr|mr|mrs|ms|miss|prof|professor)\.", lowered):
        return True
    sentence_fragments = (
        " if",
        " click",
        " apply",
        " transfer plan",
        " find out",
        " learn more",
    )
    return any(fragment in f" {lowered}" for fragment in sentence_fragments)


def _is_hr_service_contact(contact: Contact, role_scope: str, evidence_scope: str) -> bool:
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    scoped_text = f"{role_scope} {evidence_scope}"
    if (
        "/hr/" not in urls
        and "human resources" not in scoped_text
        and "hr assistant" not in scoped_text
    ):
        return False
    return not any(
        term in scoped_text
        for term in (
            "international recruitment",
            "international admissions",
            "global engagement",
            "international partnerships",
        )
    )


def _is_student_person_contact(contact: Contact, role_scope: str) -> bool:
    if not contact.name or contact.email:
        return False
    if "student" not in role_scope:
        return False
    return not any(term in role_scope for term in SENIOR_TERMS)


def _is_generic_executive_without_email(contact: Contact, role_scope: str) -> bool:
    if not contact.name or contact.email or not contact.role:
        return False
    role = re.sub(r"[^a-z\s&-]+", " ", contact.role.lower())
    role = re.sub(r"\s+", " ", role).strip()
    return role in {
        "chancellor",
        "chief executive",
        "president",
        "vice chancellor",
        "vice-chancellor",
        "vice chancellor and chief executive",
        "vice-chancellor and chief executive",
    }


def _is_project_academic_without_email(
    contact: Contact, role_scope: str, evidence_scope: str
) -> bool:
    if not contact.name or contact.email or not contact.role:
        return False
    scoped_text = f"{role_scope} {evidence_scope}"
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    if not any(
        term in scoped_text
        for term in (
            "academic",
            "associate fellow",
            "challenge owner",
            "lead academic",
            "lecturer",
            "researcher",
            "screenwriter",
        )
    ):
        return False
    return any(
        term in urls
        for term in (
            "/international-partnerships/",
            "/partnerships/",
            "collaboration",
            "project",
        )
    )


def _is_external_partner_person_without_email(
    contact: Contact, role_scope: str, evidence_scope: str
) -> bool:
    if not contact.name or contact.email or not contact.role:
        return False
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if not any(
        term in urls
        for term in ("/international/our-partnerships", "/partnerships/our-global-network")
    ):
        return False
    if any(
        term in scoped_text
        for term in (
            "international partnerships manager",
            "global engagement",
            "international office",
            "study abroad",
            "student exchange",
        )
    ):
        return False
    return any(
        term in scoped_text
        for term in (
            "chief operating officer",
            "coo",
            "director higher education",
            "head of institution",
            "partner college",
            "professor",
            "sim global education",
        )
    )


def _is_executive_education_story_person_without_email(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
) -> bool:
    if not contact.name or contact.email or not contact.role:
        return False
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if not any(term in urls for term in ("/som/press/", "executive-development")):
        return False
    if any(
        term in scoped_text
        for term in (
            "international partnerships manager",
            "global engagement",
            "international office",
        )
    ):
        return False
    return any(
        term in scoped_text
        for term in (
            "associate professor",
            "business relationships",
            "director of the full-time mba",
            "executive development",
            "trade program director",
        )
    )


def _is_non_person_emailless_contact(
    contact: Contact, role_scope: str, evidence_scope: str
) -> bool:
    if contact.email or not contact.name:
        return False
    name = contact.name.strip().lower()
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if any(
        term in scoped_text
        for term in (
            "director of international",
            "global engagement officer",
            "international development officer",
            "international partnerships manager",
            "regional manager",
        )
    ):
        return False
    looks_like_title_or_place_pair = (
        " and " in name
        or " & " in name
        or name.startswith(("school of ", "faculty of ", "department of "))
    )
    if not looks_like_title_or_place_pair:
        return False
    if any(term in urls for term in ("/blogs/", "/news/", "/press/", "/case-stud")):
        return True
    return any(
        term in scoped_text
        for term in (
            "forging international partnerships",
            "partnership spotlight",
            "research grant",
            "school of",
        )
    )


def _is_historical_project_contact(contact: Contact, role_scope: str, evidence_scope: str) -> bool:
    scoped_text = f"{role_scope} {evidence_scope}"
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    project_context = any(
        term in scoped_text
        for term in (
            "project contacts",
            "project partner",
            "project dates",
            "grant:",
            "workshop",
        )
    ) or any(term in urls for term in ("creative-spark", "knowledge-transfer", "case-study"))
    if not project_context:
        return False
    return not any(
        term in scoped_text
        for term in (
            "international recruitment",
            "international admissions",
            "student recruitment",
            "regional recruitment",
        )
    )


def _is_research_admin_or_centre_contact(
    contact: Contact, role_scope: str, evidence_scope: str
) -> bool:
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    if any(
        term in scoped_text
        for term in (
            "international partnerships",
            "global engagement",
            "study abroad",
            "student exchange",
        )
    ):
        return False
    localpart = contact.email.split("@", 1)[0].lower() if contact.email else ""
    if localpart in {"researchintegrity", "ris"}:
        return True
    return any(
        term in urls
        for term in (
            "/research/research-integrity",
            "/research/centres-and-institutes/",
        )
    )


def _is_research_or_graduate_school_service_mailbox(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
    localpart: str,
) -> bool:
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if any(
        term in scoped_text
        for term in (
            "global engagement",
            "international office",
            "international partnerships",
            "international recruitment",
            "student mobility",
            "study abroad",
        )
    ):
        return False
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if compact in {"gradschool", "graduateschool", "rise"}:
        return True
    return any(
        term in scoped_text
        for term in (
            "postgraduate research enquiries",
            "research enquiries",
            "research environment",
            "research training",
            "researcher development",
        )
    ) and not _has_relevant_mailbox(localpart, all_locale_pack())


def _is_academic_school_service_mailbox(
    contact: Contact, evidence_scope: str, localpart: str
) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if compact not in {
        "csad",
        "cse",
        "csespltse",
        "csm",
        "csshsltse",
    }:
        return False
    scoped_text = f"{evidence_scope} {_contact_haystack(contact)}"
    return any(
        term in scoped_text
        for term in (
            "academic schools",
            "cardiff school of",
            "school of art",
            "school of education",
            "school of management",
            "school of sport",
        )
    )


def _is_schools_liaison_mailbox(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
    localpart: str,
) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if not any(
        term in compact
        for term in (
            "schoolliaison",
            "schooloutreach",
            "schoolpartnership",
            "schoolspartnership",
        )
    ):
        return False
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    return not any(
        term in scoped_text
        for term in (
            "international recruitment",
            "international admissions",
            "regional recruitment",
            "overseas recruitment",
        )
    )


def _is_unapproved_relevant_alternate_domain_contact(
    institution: Institution,
    contact: Contact,
    localpart: str,
    locale_pack: LocalePack,
    *,
    official_recruitment_listing: bool,
) -> bool:
    if official_recruitment_listing or not contact.email or not institution.homepage_url:
        return False
    if _email_domain_matches_homepage(
        contact.email, institution.homepage_url, institution=institution
    ):
        return False
    if not contact.evidence and not contact.source_urls:
        return False
    if not _has_relevant_mailbox(localpart, locale_pack):
        return False
    return not _email_domain_matches_any_source(contact.email, contact)


def _is_roleless_generic_mailbox(
    contact: Contact,
    localpart: str,
    locale_pack: LocalePack,
    *,
    official_recruitment_listing: bool,
) -> bool:
    if official_recruitment_listing:
        return False
    if contact.name or contact.role:
        return False
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if compact not in {"ask", "enquiry", "enquiries", "info", "information"}:
        return False
    return not _has_relevant_mailbox(localpart, locale_pack)


def _is_generic_admissions_or_registration_mailbox(
    localpart: str,
    *,
    official_recruitment_listing: bool,
) -> bool:
    if official_recruitment_listing:
        return False
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if compact in {"internationaladmission", "internationaladmissions"}:
        return False
    if compact.endswith("admissions"):
        return True
    return compact in {
        "admission",
        "admissions",
        "admit",
        "registration",
        "registry",
        "pgadmit",
        "ugadmit",
    }


def _is_generic_external_mailbox(localpart: str) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    return compact in {"contact", "enquiries", "enquiry", "hello", "info", "information"}


def _is_academic_quality_governance_contact(
    contact: Contact,
    localpart: str,
    evidence_scope: str,
) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if not any(
        term in compact for term in ("qualitypolicy", "qualitygovernance", "policygovernance")
    ):
        return False
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    scoped_text = f"{evidence_scope} {_contact_haystack(contact)}"
    return any(
        term in f"{urls} {scoped_text}"
        for term in (
            "academic quality",
            "academic-quality",
            "codes of practice",
            "codes-of-practice",
            "code of practice",
            "quality services",
        )
    )


def _is_immigration_or_visa_contact(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
    localpart: str,
    locale_pack: LocalePack,
) -> bool:
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if not any(term in scoped_text for term in ("immigration", "visa", "visas")):
        return False
    if any(
        term in scoped_text
        for term in (
            "study abroad",
            "student exchange",
            "exchange programme",
            "international partnerships",
            "global engagement",
        )
    ):
        return False
    return not _has_relevant_mailbox(localpart, locale_pack) or localpart in {
        "international",
        "immigration",
        "visa",
        "visas",
    }


def _is_international_student_advice_contact(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
    localpart: str,
) -> bool:
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if (
        "international student" not in scoped_text
        and "international students" not in scoped_text
        and "intstudent" not in compact
    ):
        return False
    if any(
        term in scoped_text
        for term in (
            "international partnerships",
            "study abroad",
            "student exchange",
            "exchange programme",
            "international recruitment",
        )
    ):
        return False
    return any(term in compact for term in ("advice", "support", "welfare"))


def _is_global_village_or_student_ambassador_contact(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
) -> bool:
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if not any(term in urls for term in ("global-village", "student-blog", "student-blog-squad")):
        return False
    if any(
        term in scoped_text
        for term in (
            "international partnerships",
            "international recruitment",
            "student exchange",
            "study abroad",
        )
    ):
        return False
    return any(
        term in scoped_text
        for term in (
            "student ambassador",
            "student blog",
            "experience",
            "q&a",
            "get in touch",
            "global engagement officer",
        )
    )


def _is_international_agent_contact(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
) -> bool:
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    has_agent_hub_path = any(
        term in urls for term in ("/international/agent-hub", "/international/international-agents")
    )
    has_agents_path = "/international/agents" in urls
    if not has_agent_hub_path and not has_agents_path:
        return False
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    localpart = contact.email.split("@", 1)[0].lower() if contact.email else ""
    is_internal_agent_portal_mailbox = "agent" in localpart and any(
        term in scoped_text
        for term in (
            "agent authority form",
            "agents portal",
            "apply to become",
            "existing bcu agent",
            "login details",
        )
    )
    if is_internal_agent_portal_mailbox:
        return True
    if has_agents_path and not has_agent_hub_path:
        return False
    return not any(
        term in scoped_text
        for term in (
            "international partnerships",
            "global engagement",
            "partnerships manager",
        )
    )


def _is_business_school_academic_profile_contact(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
) -> bool:
    if not contact.email:
        return False
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    if "/som/people/" not in urls and "/business-school/people/" not in urls:
        return False
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if any(
        term in scoped_text
        for term in (
            "international partnerships manager",
            "global engagement",
            "international office",
            "partnerships team",
            "study abroad",
        )
    ):
        return False
    return any(
        term in scoped_text for term in ("professor", "associate professor", "reader", "lecturer")
    )


def _is_irrelevant_academic_profile_contact(
    contact: Contact,
    role_scope: str,
    evidence_scope: str,
) -> bool:
    if not contact.email:
        return False
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    if "/academics/" not in urls and "/people/academics" not in urls:
        return False
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    if not any(
        term in scoped_text
        for term in (
            "department of international",
            "international politics",
            "international relations department",
            "international political economy",
            "reader in international",
            "school of policy",
        )
    ):
        return False
    return not any(
        term in scoped_text
        for term in (
            "global engagement office",
            "international office",
            "international partnerships",
            "partnerships team",
            "study abroad",
            "student exchange",
        )
    )


def _is_public_relations_mailbox(localpart: str) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    return compact in {"pr", "publicrelations"} or (len(compact) > 4 and compact.endswith("pr"))


def _is_page_not_found_source(contact: Contact) -> bool:
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    return "page%20not%20found" in urls or "page not found" in urls


def _is_search_result_source_contact(
    contact: Contact, role_scope: str, evidence_scope: str
) -> bool:
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    if "/search?" not in urls and "funnelback" not in urls:
        return False
    scoped_text = f"{role_scope} {evidence_scope} {_contact_haystack(contact)}"
    return not any(
        term in scoped_text
        for term in (
            "international partnerships manager",
            "global engagement office",
            "international office",
            "study abroad",
        )
    )


def _is_short_unscoped_mailbox(
    localpart: str,
    contact: Contact,
    locale_pack: LocalePack,
    *,
    official_recruitment_listing: bool,
) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    if len(compact) > 4 or contact.name or contact.role:
        return False
    if official_recruitment_listing or _has_relevant_mailbox(localpart, locale_pack):
        return False
    if _is_document_source(contact):
        return False
    return not _has_contact_directory_source(contact)


def _is_machine_generated_localpart(localpart: str) -> bool:
    compact = re.sub(r"[^a-z0-9]+", "", localpart.lower())
    return len(compact) >= 24 and bool(re.fullmatch(r"[a-f0-9]+", compact))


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


def _is_official_internal_context(institution: Institution, contact: Contact) -> bool:
    if not contact.email or not institution.homepage_url:
        return False
    if not _email_domain_matches_homepage(
        contact.email, institution.homepage_url, institution=institution
    ):
        return False
    urls = [*contact.source_urls, *(item.source_url for item in contact.evidence)]
    institution_root = site_root(institution.homepage_url)
    if not institution_root or not any(
        _looks_like_official_source_root(site_root(url), institution_root, institution.name)
        for url in urls
    ):
        return False
    return any(_looks_like_internal_relevant_page(url) for url in urls)


def _is_official_external_recruitment_listing(
    institution: Institution,
    contact: Contact,
    *,
    evidence_scope: str,
    broad_scope: str,
) -> bool:
    if not contact.email or not institution.homepage_url:
        return False
    if _email_domain_matches_homepage(
        contact.email, institution.homepage_url, institution=institution
    ):
        return False
    urls = [*contact.source_urls, *(item.source_url for item in contact.evidence)]
    institution_root = site_root(institution.homepage_url)
    if not institution_root or not any(
        _looks_like_official_source_root(site_root(url), institution_root, institution.name)
        for url in urls
    ):
        return False
    if not contact.phone and not any(
        item.evidence_type.value == "mailto" for item in contact.evidence
    ):
        return False
    official_country_page = any(
        _looks_like_country_representative_page(url)
        for url in [*contact.source_urls, *(item.source_url for item in contact.evidence)]
    )
    if official_country_page:
        return True
    haystack = f"{evidence_scope} {broad_scope}"
    if official_country_page and any(
        term in haystack
        for term in (
            "agent",
            "agents",
            "global study",
            "global vision",
            "office",
            "representative",
            "representatives",
            "study abroad advising",
            "tcl global",
        )
    ):
        return True
    return any(
        term in haystack
        for term in (
            "international recruitment office",
            "international recruitment offices",
            "local representatives",
            "local representatives near you",
            "recruitment offices",
            "recruiting students",
            "authorised representative",
            "authorised representatives",
            "authorized representative",
            "authorized representatives",
            "agents are paid by the university",
        )
    )


def _looks_like_official_source_root(
    source_root: str, institution_root: str, institution_name: str
) -> bool:
    if not source_root:
        return False
    if source_root == institution_root:
        return True
    if not (source_root.endswith(".ac.uk") and institution_root.endswith(".ac.uk")):
        return False
    source_label = source_root.removesuffix(".ac.uk").rsplit(".", 1)[-1]
    institution_label = institution_root.removesuffix(".ac.uk").rsplit(".", 1)[-1]
    if source_label == institution_label:
        return True
    if len(source_label) >= 4 and institution_label.startswith(source_label):
        return True
    tokens = {
        token
        for token in re.split(r"[^a-z0-9]+", institution_name.lower())
        if len(token) >= 4 and token not in {"university", "college", "london"}
    }
    return source_label in tokens or institution_label in tokens


def _looks_like_country_representative_page(url: str) -> bool:
    lowered = url.lower()
    return any(
        term in lowered
        for term in (
            "/country-specific-information/",
            "/international-students/your-country/",
            "/international/agents",
            "/local-representatives",
        )
    )


def _looks_like_internal_relevant_page(url: str) -> bool:
    lowered = url.lower()
    return any(
        term in lowered
        for term in (
            "/business-partnerships",
            "/global-engagement",
            "/international-students/doc/international-students-contact-us",
            "/philanthropic-partnerships",
            "/research-and-innovation",
            "/scholarships-bursaries/vc-international",
            "/study-at-lse/global-programmes",
        )
    )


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


def _is_regex_only_source(contact: Contact) -> bool:
    if not contact.evidence:
        return False
    regex_methods = {
        "html_regex",
        "visible_regex",
        "decoded_html_regex",
        "decoded_visible_regex",
    }
    return all(item.extraction_method in regex_methods for item in contact.evidence)


def _has_contact_directory_source(contact: Contact) -> bool:
    urls = " ".join([*contact.source_urls, *(item.source_url for item in contact.evidence)]).lower()
    snippets = " ".join(item.snippet or "" for item in contact.evidence).lower()
    haystack = f"{urls} {snippets}"
    return any(
        term in haystack
        for term in (
            "contact",
            "contacts",
            "coordinator",
            "coordinators",
            "staff",
            "team",
            "charge",
            "directory",
            "people",
            "personale",
        )
    )


def _looks_like_document_url(url: str) -> bool:
    lowered = url.lower().split("?", 1)[0].split("#", 1)[0]
    return lowered.endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"))


def _output_rank_key(
    institution: Institution, contact: Contact
) -> tuple[float, float, float, float, float, float]:
    locale_pack = locale_pack_for_institution(institution)
    role_scope = _role_scope_text(contact)
    localpart = contact.email.split("@", 1)[0].lower() if contact.email else ""
    same_domain = (
        1.0
        if contact.email
        and institution.homepage_url
        and _email_domain_matches_homepage(
            contact.email, institution.homepage_url, institution=institution
        )
        else 0.0
    )
    relevance = 1.0 if _has_role_or_mailbox_relevance(role_scope, localpart, locale_pack) else 0.0
    type_rank = {
        ContactType.PARTNERSHIPS: 5.0,
        ContactType.GLOBAL_ENGAGEMENT: 4.0,
        ContactType.GENERIC_INTERNATIONAL: 3.5,
        ContactType.INTERNATIONAL_ADMISSIONS: 3.0,
        ContactType.GENERIC_ADMISSIONS: 1.0,
    }.get(contact.contact_type, 0.0)
    has_name = 1.0 if contact.name else 0.0
    non_document = 0.0 if _is_document_source(contact) else 1.0
    return (
        same_domain,
        relevance,
        type_rank,
        contact.confidence,
        has_name,
        non_document,
    )
