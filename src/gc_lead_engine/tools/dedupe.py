from __future__ import annotations

from gc_lead_engine.models import Contact, ContactEvidence


def dedupe_contacts(contacts: list[Contact]) -> list[Contact]:
    by_key: dict[str, Contact] = {}
    for contact in contacts:
        key = _dedupe_key(contact)
        existing = by_key.get(key)
        by_key[key] = contact if existing is None else _merge(existing, contact)
    return sorted(by_key.values(), key=lambda item: item.confidence, reverse=True)


def _dedupe_key(contact: Contact) -> str:
    if contact.email:
        return f"email:{contact.email.lower()}"
    return f"name-role:{(contact.name or '').lower()}|{(contact.role or '').lower()}"


def _merge(left: Contact, right: Contact) -> Contact:
    primary, secondary = (left, right) if left.confidence >= right.confidence else (right, left)
    return primary.model_copy(
        update={
            "name": primary.name or secondary.name,
            "role": primary.role or secondary.role,
            "phone": primary.phone or secondary.phone,
            "department": primary.department or secondary.department,
            "confidence": max(primary.confidence, secondary.confidence),
            "score": max(primary.score or 0.0, secondary.score or 0.0) or None,
            "source_urls": _unique_strings([*primary.source_urls, *secondary.source_urls]),
            "evidence": _unique_evidence([*primary.evidence, *secondary.evidence]),
            "cleanup_flags": _unique_strings([*primary.cleanup_flags, *secondary.cleanup_flags]),
            "notes": _unique_strings([*primary.notes, *secondary.notes]),
        }
    )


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
