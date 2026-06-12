from __future__ import annotations

import csv
from pathlib import Path

from gc_lead_engine.models import Contact, RunResult

CONTACT_FIELDS = [
    "run_id",
    "institution_id",
    "institution_name",
    "name",
    "role",
    "email",
    "phone",
    "department",
    "contact_type",
    "confidence",
    "status",
    "source_urls",
    "evidence_types",
    "best_source_url",
    "observed_at",
]


def write_contacts_csv(result: RunResult, output_path: str | Path) -> Path:
    return _write_contact_list_csv(result, result.contacts, output_path)


def write_rejected_contacts_csv(result: RunResult, output_path: str | Path) -> Path:
    return _write_contact_list_csv(result, result.rejected_contacts, output_path)


def _write_contact_list_csv(
    result: RunResult,
    contacts: list[Contact],
    output_path: str | Path,
) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CONTACT_FIELDS)
        writer.writeheader()
        for contact in contacts:
            writer.writerow(contact_csv_row(result, contact))
    return path


def contact_csv_row(result: RunResult, contact: Contact) -> dict[str, str]:
    return {
        "run_id": result.run_id,
        "institution_id": result.institution_id,
        "institution_name": result.institution_name,
        "name": contact.name or "",
        "role": contact.role or "",
        "email": contact.email or "",
        "phone": contact.phone or "",
        "department": contact.department or "",
        "contact_type": contact.contact_type.value,
        "confidence": f"{contact.confidence:.3f}",
        "status": contact.status.value,
        "source_urls": ";".join(contact.source_urls),
        "evidence_types": ";".join(item.evidence_type.value for item in contact.evidence),
        "best_source_url": contact.best_source_url or "",
        "observed_at": contact.observed_at.isoformat(),
    }
