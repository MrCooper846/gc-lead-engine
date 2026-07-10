from __future__ import annotations

import csv
from pathlib import Path

from gc_lead_engine.models import Contact, ContactEvidence, RunResult

ODOO_STAGING_FIELDS = [
    "batch_name",
    "source_type",
    "target_workflow",
    "institution_name",
    "institution_website",
    "country",
    "contact_name",
    "contact_job_title",
    "contact_email",
    "contact_phone",
    "source_url",
    "source_text",
    "confidence_score",
    "suggested_action",
    "evidence_type",
    "evidence_title",
    "evidence_url",
    "evidence_text",
    "run_id",
    "institution_id",
    "contact_type",
    "score_reason",
]


def write_odoo_staging_csv(
    result: RunResult,
    output_path: str | Path,
    *,
    website: str = "",
    country: str = "",
    batch_name: str | None = None,
) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=ODOO_STAGING_FIELDS)
        writer.writeheader()
        for contact in result.contacts:
            writer.writerow(
                odoo_staging_csv_row(
                    result,
                    contact,
                    website=website,
                    country=country,
                    batch_name=batch_name,
                )
            )
    return path


def odoo_staging_csv_row(
    result: RunResult,
    contact: Contact,
    *,
    website: str = "",
    country: str = "",
    batch_name: str | None = None,
) -> dict[str, str]:
    evidence = _strongest_evidence(contact)
    source_text = _source_text(contact, evidence)
    return {
        "batch_name": batch_name or _default_batch_name(result),
        "source_type": "Fresh Discovery",
        "target_workflow": "Event Outreach",
        "institution_name": result.institution_name,
        "institution_website": website,
        "country": country,
        "contact_name": contact.name or "",
        "contact_job_title": contact.role or "",
        "contact_email": contact.email or "",
        "contact_phone": contact.phone or "",
        "source_url": contact.best_source_url or "",
        "source_text": source_text,
        "confidence_score": f"{contact.confidence:.3f}",
        "suggested_action": "Add Event Prospect",
        "evidence_type": evidence.evidence_type.value if evidence else "",
        "evidence_title": evidence.evidence_type.value if evidence else "",
        "evidence_url": evidence.source_url if evidence else "",
        "evidence_text": (evidence.snippet or "") if evidence else "",
        "run_id": result.run_id,
        "institution_id": result.institution_id,
        "contact_type": contact.contact_type.value,
        "score_reason": contact.score_reason or "",
    }


def _strongest_evidence(contact: Contact) -> ContactEvidence | None:
    if not contact.evidence:
        return None
    return max(contact.evidence, key=lambda item: item.confidence)


def _source_text(contact: Contact, evidence: ContactEvidence | None) -> str:
    parts = []
    if evidence and evidence.snippet:
        parts.append(evidence.snippet)
    if contact.score_reason:
        parts.append(contact.score_reason)
    return " | ".join(parts)


def _default_batch_name(result: RunResult) -> str:
    normalized_name = "".join(
        ch.lower() if ch.isalnum() else "-" for ch in result.institution_name
    )
    institution_slug = "-".join(
        part
        for part in normalized_name.split("-")
        if part
    )
    return f"{result.run_id}-{institution_slug}" if institution_slug else result.run_id
