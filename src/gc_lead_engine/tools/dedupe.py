from __future__ import annotations

import re

from gc_lead_engine.models import Contact, ContactEvidence


def dedupe_contacts(contacts: list[Contact]) -> list[Contact]:
    by_key: dict[str, Contact] = {}
    for contact in contacts:
        key = _dedupe_key(contact)
        existing = by_key.get(key)
        by_key[key] = contact if existing is None else _merge(existing, contact)
    return sorted(
        _merge_person_email_matches(list(by_key.values())),
        key=lambda item: item.confidence,
        reverse=True,
    )


def _dedupe_key(contact: Contact) -> str:
    if contact.email:
        return f"email:{contact.email.lower()}"
    return f"name-role:{(contact.name or '').lower()}|{(contact.role or '').lower()}"


def _merge(left: Contact, right: Contact) -> Contact:
    primary, secondary = (left, right) if left.confidence >= right.confidence else (right, left)
    return primary.model_copy(
        update={
            "name": _preferred_name(primary.name, secondary.name),
            "role": primary.role or secondary.role,
            "email": primary.email or secondary.email,
            "phone": primary.phone or secondary.phone,
            "department": primary.department or secondary.department,
            "contact_type": primary.contact_type
            if primary.contact_type.value != "unknown"
            else secondary.contact_type,
            "status": primary.status,
            "confidence": max(primary.confidence, secondary.confidence),
            "score": max(primary.score or 0.0, secondary.score or 0.0) or None,
            "score_reason": primary.score_reason or secondary.score_reason,
            "source_urls": _unique_strings([*primary.source_urls, *secondary.source_urls]),
            "evidence": _unique_evidence([*primary.evidence, *secondary.evidence]),
            "email_source": primary.email_source if primary.email else secondary.email_source,
            "candidate_status": primary.candidate_status
            if primary.email
            else secondary.candidate_status,
            "cleanup_flags": _unique_strings([*primary.cleanup_flags, *secondary.cleanup_flags]),
            "notes": _unique_strings([*primary.notes, *secondary.notes]),
        }
    )


def _preferred_name(primary: str | None, secondary: str | None) -> str | None:
    if _looks_like_person_name(secondary) and _is_placeholder_contact_name(primary):
        return secondary
    return primary or secondary


def _is_placeholder_contact_name(value: str | None) -> bool:
    if not value:
        return False
    text = value.lower()
    return any(
        term in text
        for term in (
            "admissions",
            "department",
            "enquiries",
            "global",
            "international",
            "office",
            "partnerships",
            "service",
            "team",
            "unit",
        )
    )


def _looks_like_person_name(value: str | None) -> bool:
    if not value:
        return False
    text = str(value).strip()
    if _is_placeholder_contact_name(text):
        return False
    return (
        re.fullmatch(
            r"[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?(?:\s+[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?){1,3}", text
        )
        is not None
    )


def _merge_person_email_matches(contacts: list[Contact]) -> list[Contact]:
    email_contacts: list[Contact] = []
    emailless_contacts: list[Contact] = []
    for contact in contacts:
        if contact.email:
            email_contacts.append(contact)
        else:
            emailless_contacts.append(contact)

    by_person: dict[tuple[str, str], int] = {}
    for index, contact in enumerate(email_contacts):
        person_key = _person_key(contact)
        if person_key:
            by_person.setdefault(person_key, index)

    leftovers: list[Contact] = []
    for contact in emailless_contacts:
        person_key = _person_key(contact)
        if not person_key or person_key not in by_person:
            leftovers.append(contact)
            continue
        index = by_person[person_key]
        email_contacts[index] = _merge(email_contacts[index], contact)

    return [*email_contacts, *leftovers]


def _person_key(contact: Contact) -> tuple[str, str] | None:
    name = _normalize_person_text(contact.name)
    if not name:
        return None
    return (contact.institution_id, name)


def _normalize_person_text(value: str | None) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    return text or ""


def _unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        item = str(value or "").strip()
        if item and item not in seen:
            seen.add(item)
            output.append(item)
    return output


def _unique_evidence(values: list[ContactEvidence]) -> list[ContactEvidence]:
    seen: set[tuple[str, str, str, str]] = set()
    output: list[ContactEvidence] = []
    for item in values:
        key = (
            item.source_url,
            item.evidence_type.value,
            item.extraction_method,
            item.snippet or "",
        )
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output
