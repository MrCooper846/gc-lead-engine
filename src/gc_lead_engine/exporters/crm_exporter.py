from __future__ import annotations

import csv
from pathlib import Path

from gc_lead_engine.models import Contact, RunResult

CRM_FIELDS = [
    "company_name",
    "website",
    "country",
    "contact_name",
    "job_title",
    "email",
    "phone",
    "lead_source",
    "confidence",
    "source_url",
    "notes",
]


def write_crm_csv(
    result: RunResult, output_path: str | Path, website: str = "", country: str = ""
) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CRM_FIELDS)
        writer.writeheader()
        for contact in result.contacts:
            writer.writerow(crm_csv_row(result, contact, website=website, country=country))
    return path


def crm_csv_row(
    result: RunResult, contact: Contact, *, website: str = "", country: str = ""
) -> dict[str, str]:
    notes = []
    if contact.score_reason:
        notes.append(contact.score_reason)
    if contact.cleanup_flags:
        notes.append(f"flags={','.join(contact.cleanup_flags)}")
    return {
        "company_name": result.institution_name,
        "website": website,
        "country": country,
        "contact_name": contact.name or "",
        "job_title": contact.role or "",
        "email": contact.email or "",
        "phone": contact.phone or "",
        "lead_source": "gc-lead-engine",
        "confidence": f"{contact.confidence:.3f}",
        "source_url": contact.best_source_url or "",
        "notes": " | ".join(notes),
    }
