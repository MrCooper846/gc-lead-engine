from __future__ import annotations

import csv

from gc_lead_engine.exporters.odoo_staging_exporter import (
    ODOO_STAGING_FIELDS,
    write_odoo_staging_csv,
)
from gc_lead_engine.models import (
    Contact,
    ContactEvidence,
    ContactStatus,
    ContactType,
    EvidenceType,
    RunMode,
    RunResult,
)
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.storage import LocalStorage


def test_odoo_staging_exporter_writes_headers(tmp_path) -> None:
    result = _sample_result()
    path = write_odoo_staging_csv(result, tmp_path / "odoo_staging_contacts.csv")

    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ODOO_STAGING_FIELDS


def test_odoo_staging_exporter_writes_one_row_per_approved_contact(tmp_path) -> None:
    result = _sample_result()
    result.contacts.append(
        Contact(
            institution_id="inst-1",
            name="Blair Example",
            email="blair@example.ac.uk",
            status=ContactStatus.QUALIFIED,
            confidence=0.82,
        )
    )
    result.rejected_contacts.append(
        Contact(
            institution_id="inst-1",
            email="conference@example.ac.uk",
            status=ContactStatus.REJECTED,
            confidence=0.0,
        )
    )

    path = write_odoo_staging_csv(result, tmp_path / "odoo_staging_contacts.csv")

    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert {row["contact_email"] for row in rows} == {"alex@example.ac.uk", "blair@example.ac.uk"}


def test_odoo_staging_exporter_preserves_traceable_contact_fields(tmp_path) -> None:
    result = _sample_result()

    path = write_odoo_staging_csv(
        result,
        tmp_path / "odoo_staging_contacts.csv",
        website="https://example.ac.uk",
        country="GB",
    )

    with path.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["institution_name"] == "Example University"
    assert row["institution_website"] == "https://example.ac.uk"
    assert row["country"] == "GB"
    assert row["contact_name"] == "Alex Example"
    assert row["contact_email"] == "alex@example.ac.uk"
    assert row["confidence_score"] == "0.910"
    assert row["source_url"] == "https://example.ac.uk/international"
    assert row["contact_type"] == ContactType.PARTNERSHIPS.value
    assert row["score_reason"] == "has_email, partnerships"
    assert row["run_id"] == "run-1"
    assert row["evidence_type"] == EvidenceType.MAILTO.value
    assert row["evidence_url"] == "https://example.ac.uk/international"
    assert row["evidence_text"] == "International partnerships profile"
    assert "has_email, partnerships" in row["source_text"]


def test_local_storage_exports_odoo_staging_format(tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    storage.persist_run_result(_sample_result(), website="https://example.ac.uk", country="GB")
    destination = tmp_path / "exports"

    path = storage.export_run_result("run-1", output_dir=destination, format="odoo-staging")

    assert path == destination / "odoo_staging_contacts.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["institution_name"] == "Example University"
    assert row["contact_name"] == "Alex Example"
    assert row["contact_email"] == "alex@example.ac.uk"
    assert row["run_id"] == "run-1"


def _sample_result() -> RunResult:
    now = utc_now()
    return RunResult(
        run_id="run-1",
        mode=RunMode.SINGLE,
        institution_id="inst-1",
        institution_name="Example University",
        contacts=[
            Contact(
                institution_id="inst-1",
                name="Alex Example",
                role="Director of International Partnerships",
                email="alex@example.ac.uk",
                phone="+44 20 0000 0000",
                contact_type=ContactType.PARTNERSHIPS,
                status=ContactStatus.QUALIFIED,
                confidence=0.91,
                score_reason="has_email, partnerships",
                evidence=[
                    ContactEvidence(
                        source_url="https://example.ac.uk/international",
                        evidence_type=EvidenceType.MAILTO,
                        snippet="International partnerships profile",
                        extraction_method="mailto",
                        confidence=0.8,
                    )
                ],
            )
        ],
        started_at=now,
        finished_at=now,
        success=True,
    )
