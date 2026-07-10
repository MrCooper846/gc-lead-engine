from __future__ import annotations

import csv

from gc_lead_engine.exporters.extraction_diagnostics_exporter import (
    EXTRACTION_DIAGNOSTIC_FIELDS,
    write_extraction_diagnostics_csv,
)
from gc_lead_engine.models import (
    Contact,
    ContactEvidence,
    ContactStatus,
    ContactType,
    EvidenceType,
    RunMode,
    RunResult,
    TraceEvent,
)
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.storage import LocalStorage


def test_extraction_diagnostics_exporter_writes_headers_and_contact_rows(tmp_path) -> None:
    result = _sample_result()

    path = write_extraction_diagnostics_csv(result, tmp_path / "extraction_diagnostics.csv")

    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    assert reader.fieldnames == EXTRACTION_DIAGNOSTIC_FIELDS
    assert len(rows) == 2
    assert rows[0]["contact_bucket"] == "approved"
    assert rows[1]["contact_bucket"] == "rejected"


def test_extraction_diagnostics_exporter_flags_noisy_roles_and_preserves_evidence(tmp_path) -> None:
    result = _sample_result()

    path = write_extraction_diagnostics_csv(result, tmp_path / "extraction_diagnostics.csv")

    with path.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["institution_name"] == "Example University"
    assert row["contact_email"] == "alex@example.ac.kr"
    assert row["name_diagnostic_flags"] == "blank_name"
    assert row["contact_type"] == ContactType.GLOBAL_ENGAGEMENT.value
    assert row["evidence_method"] == "email_context_window"
    assert row["evidence_snippet"] == "Office of International Affairs alex@example.ac.kr"
    assert "long_role" in row["role_diagnostic_flags"]
    assert "looks_like_page_text" in row["role_diagnostic_flags"]
    assert row["trace_person_blocks_found"] == "3"
    assert row["trace_extraction_method_counts"] == '{"email_context_window": 2, "html_card": 1}'


def test_local_storage_exports_extraction_diagnostics_format(tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    storage.persist_run_result(_sample_result())
    destination = tmp_path / "exports"

    path = storage.export_run_result(
        "run-1",
        output_dir=destination,
        format="extraction-diagnostics",
    )

    assert path == destination / "extraction_diagnostics.csv"
    assert path.exists()


def test_extraction_diagnostics_exporter_flags_page_heading_names(tmp_path) -> None:
    result = _sample_result()
    result.contacts[0].name = "Contact Us"

    path = write_extraction_diagnostics_csv(result, tmp_path / "extraction_diagnostics.csv")

    with path.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["name_diagnostic_flags"] == "page_heading_name"


def _sample_result() -> RunResult:
    now = utc_now()
    noisy_role = (
        "Programs Incoming Programs Admission Student Life Notice Global Supporters "
        "Student Support Office of International Affairs"
    )
    return RunResult(
        run_id="run-1",
        mode=RunMode.SEED,
        institution_id="inst-1",
        institution_name="Example University",
        contacts=[
            Contact(
                institution_id="inst-1",
                role=noisy_role,
                email="alex@example.ac.kr",
                contact_type=ContactType.GLOBAL_ENGAGEMENT,
                status=ContactStatus.QUALIFIED,
                confidence=0.91,
                score_reason="has_email, global_engagement, domain_match",
                evidence=[
                    ContactEvidence(
                        source_url="https://example.ac.kr/oia",
                        evidence_type=EvidenceType.DIRECT_EMAIL,
                        extraction_method="email_context_window",
                        snippet="Office of International Affairs alex@example.ac.kr",
                        confidence=0.74,
                    )
                ],
            )
        ],
        rejected_contacts=[
            Contact(
                institution_id="inst-1",
                email="webmaster@example.ac.kr",
                status=ContactStatus.REJECTED,
                confidence=0.0,
                score_reason="irrelevant_mailbox",
            )
        ],
        trace=[
            TraceEvent(
                run_id="run-1",
                institution_id="inst-1",
                node_name="extract_contacts",
                message="Extracted 2 raw contacts from 1 pages.",
                data={
                    "person_blocks_found": 3,
                    "named_contacts_created": 1,
                    "named_contacts_with_email": 1,
                    "named_contacts_without_email": 0,
                    "extraction_method_counts": {
                        "email_context_window": 2,
                        "html_card": 1,
                    },
                },
            )
        ],
        started_at=now,
        finished_at=now,
        success=True,
    )
