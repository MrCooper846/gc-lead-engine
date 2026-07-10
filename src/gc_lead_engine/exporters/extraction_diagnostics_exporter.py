from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from gc_lead_engine.models import Contact, ContactEvidence, RunResult, TraceEvent

EXTRACTION_DIAGNOSTIC_FIELDS = [
    "run_id",
    "institution_id",
    "institution_name",
    "contact_bucket",
    "contact_status",
    "contact_name",
    "name_diagnostic_flags",
    "contact_role",
    "role_length",
    "role_word_count",
    "role_diagnostic_flags",
    "contact_email",
    "contact_phone",
    "contact_type",
    "confidence_score",
    "score_reason",
    "candidate_status",
    "email_source",
    "cleanup_flags",
    "best_source_url",
    "source_urls",
    "evidence_index",
    "evidence_type",
    "evidence_method",
    "evidence_url",
    "evidence_confidence",
    "evidence_snippet",
    "trace_person_blocks_found",
    "trace_named_contacts_created",
    "trace_named_contacts_with_email",
    "trace_named_contacts_without_email",
    "trace_extraction_method_counts",
]


def write_extraction_diagnostics_csv(result: RunResult, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    extraction_stats = _extraction_trace_stats(result.trace)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXTRACTION_DIAGNOSTIC_FIELDS)
        writer.writeheader()
        for bucket, contacts in (
            ("approved", result.contacts),
            ("rejected", result.rejected_contacts),
        ):
            for contact in contacts:
                evidence_items = contact.evidence or [None]
                for index, evidence in enumerate(evidence_items):
                    writer.writerow(
                        extraction_diagnostic_row(
                            result,
                            contact,
                            bucket=bucket,
                            evidence=evidence,
                            evidence_index=index,
                            extraction_stats=extraction_stats,
                        )
                    )
    return path


def extraction_diagnostic_row(
    result: RunResult,
    contact: Contact,
    *,
    bucket: str,
    evidence: ContactEvidence | None,
    evidence_index: int,
    extraction_stats: dict[str, str],
) -> dict[str, str]:
    role = contact.role or ""
    return {
        "run_id": result.run_id,
        "institution_id": result.institution_id,
        "institution_name": result.institution_name,
        "contact_bucket": bucket,
        "contact_status": contact.status.value,
        "contact_name": contact.name or "",
        "name_diagnostic_flags": ";".join(_name_diagnostic_flags(contact.name or "")),
        "contact_role": role,
        "role_length": str(len(role)),
        "role_word_count": str(_word_count(role)),
        "role_diagnostic_flags": ";".join(_role_diagnostic_flags(role)),
        "contact_email": contact.email or "",
        "contact_phone": contact.phone or "",
        "contact_type": contact.contact_type.value,
        "confidence_score": f"{contact.confidence:.3f}",
        "score_reason": contact.score_reason or "",
        "candidate_status": contact.candidate_status,
        "email_source": contact.email_source,
        "cleanup_flags": ";".join(contact.cleanup_flags),
        "best_source_url": contact.best_source_url or "",
        "source_urls": ";".join(contact.source_urls),
        "evidence_index": str(evidence_index),
        "evidence_type": evidence.evidence_type.value if evidence else "",
        "evidence_method": evidence.extraction_method if evidence else "",
        "evidence_url": evidence.source_url if evidence else "",
        "evidence_confidence": f"{evidence.confidence:.3f}" if evidence else "",
        "evidence_snippet": evidence.snippet or "" if evidence else "",
        **extraction_stats,
    }


def _role_diagnostic_flags(role: str) -> list[str]:
    flags: list[str] = []
    if not role.strip():
        return ["blank_role"]
    if len(role) > 80:
        flags.append("long_role")
    if len(role) > 140:
        flags.append("page_chunk_role")
    if _word_count(role) > 14:
        flags.append("many_word_role")
    if re.search(r"https?://|www\.", role, flags=re.IGNORECASE):
        flags.append("contains_url")
    if re.search(r"@", role):
        flags.append("contains_email")
    if re.search(r"<[^>]+>|&[a-z]+;", role, flags=re.IGNORECASE):
        flags.append("contains_markup")
    page_text_terms = (
        r"\b(?:academic course|address|complete|fees|following the|further questions|"
        r"engaged by|floor|for all queries|highway|hunter street|instagram|more|"
        r"notice|공지|모집|지원|menu|home|office document|office no|requirements|"
        r"scholarship|there are various ways|undergraduate courses|with full details)\b"
    )
    if re.search(page_text_terms, role, flags=re.IGNORECASE):
        flags.append("looks_like_page_text")
    return flags or ["ok"]


def _name_diagnostic_flags(name: str) -> list[str]:
    name = name.strip()
    if not name:
        return ["blank_name"]
    if re.search(
        r"(?i)^(?:contact us|contact information|key reminders|more info|read more|"
        r"related links|student life|view more|who to contact)$",
        name,
    ):
        return ["page_heading_name"]
    if re.search(r"(?i)\b(?:office|department|program|programme|service|services|team)\b", name):
        return ["non_person_name"]
    return ["ok"]


def _word_count(value: str) -> int:
    return len([part for part in re.split(r"\s+", value.strip()) if part])


def _extraction_trace_stats(trace: list[TraceEvent]) -> dict[str, str]:
    defaults = {
        "trace_person_blocks_found": "",
        "trace_named_contacts_created": "",
        "trace_named_contacts_with_email": "",
        "trace_named_contacts_without_email": "",
        "trace_extraction_method_counts": "",
    }
    extraction_events = [event for event in trace if event.node_name == "extract_contacts"]
    if not extraction_events:
        return defaults
    data = extraction_events[-1].data
    return {
        "trace_person_blocks_found": str(data.get("person_blocks_found", "")),
        "trace_named_contacts_created": str(data.get("named_contacts_created", "")),
        "trace_named_contacts_with_email": str(data.get("named_contacts_with_email", "")),
        "trace_named_contacts_without_email": str(data.get("named_contacts_without_email", "")),
        "trace_extraction_method_counts": json.dumps(
            data.get("extraction_method_counts", {}),
            sort_keys=True,
        ),
    }
