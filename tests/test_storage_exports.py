from __future__ import annotations

import csv
import json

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


def test_local_storage_writes_run_outputs(tmp_path) -> None:
    result = _sample_result()

    paths = LocalStorage(tmp_path).persist_run_result(
        result,
        website="https://example.ac.uk",
        country="GB",
    )

    assert paths.result_json.exists()
    assert paths.contacts_csv.exists()
    assert paths.rejected_contacts_csv.exists()
    assert paths.crm_csv.exists()
    assert paths.trace_jsonl.exists()
    assert (tmp_path / ".storage" / "runs.jsonl").exists()
    assert (tmp_path / ".storage" / "contacts.jsonl").exists()
    assert (tmp_path / ".storage" / "rejected_contacts.jsonl").exists()

    payload = json.loads(paths.result_json.read_text(encoding="utf-8"))
    assert payload["run_id"] == "run-1"
    assert payload["rejected_contacts"][0]["email"] == "conference@example.ac.uk"

    with paths.contacts_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["email"] == "alex@example.ac.uk"
    assert rows[0]["contact_type"] == ContactType.PARTNERSHIPS.value

    with paths.crm_csv.open(newline="", encoding="utf-8") as handle:
        crm_rows = list(csv.DictReader(handle))
    assert crm_rows[0]["company_name"] == "Example University"
    assert crm_rows[0]["website"] == "https://example.ac.uk"

    with paths.rejected_contacts_csv.open(newline="", encoding="utf-8") as handle:
        rejected_rows = list(csv.DictReader(handle))
    assert rejected_rows[0]["email"] == "conference@example.ac.uk"
    assert rejected_rows[0]["status"] == ContactStatus.REJECTED.value


def test_local_storage_can_disable_aggregate_indexes(tmp_path) -> None:
    result = _sample_result()

    paths = LocalStorage(tmp_path, write_aggregate_indexes=False).persist_run_result(
        result,
        website="https://example.ac.uk",
        country="GB",
    )

    assert paths.result_json.exists()
    assert not (tmp_path / ".storage" / "runs.jsonl").exists()


def test_local_storage_queues_deep_probe_when_needed(tmp_path) -> None:
    now = utc_now()
    result = RunResult(
        run_id="run-empty",
        mode=RunMode.SEED,
        institution_id="inst-1",
        institution_name="Example University",
        started_at=now,
        finished_at=now,
        success=False,
        needs_deep_probe=True,
    )

    LocalStorage(tmp_path).persist_run_result(result, website="https://example.ac.uk")

    queue_path = tmp_path / ".storage" / "deep_probe_queue.jsonl"
    assert queue_path.exists()
    assert "Example University" in queue_path.read_text(encoding="utf-8")


def test_deep_probe_claim_does_not_double_claim_in_process(tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    now = utc_now()
    for index in range(2):
        storage.persist_run_result(
            RunResult(
                run_id=f"run-empty-{index}",
                mode=RunMode.SEED,
                institution_id=f"inst-{index}",
                institution_name=f"Example {index}",
                started_at=now,
                finished_at=now,
                success=False,
                needs_deep_probe=True,
            )
        )

    first = storage.claim_deep_probe_items(1)
    second = storage.claim_deep_probe_items(1)

    assert len(first) == 1
    assert len(second) == 1
    assert first[0].institution_id != second[0].institution_id


def test_aggregate_index_rebuild_is_explicit_future_work(tmp_path) -> None:
    storage = LocalStorage(tmp_path)

    try:
        storage.rebuild_aggregate_indexes()
    except NotImplementedError as exc:
        assert "not implemented" in str(exc)
    else:
        raise AssertionError("expected NotImplementedError")


def test_local_storage_loads_run_result_by_id(tmp_path) -> None:
    result = _sample_result()
    storage = LocalStorage(tmp_path)
    storage.persist_run_result(result, website="https://example.ac.uk")

    loaded = storage.load_run_result("run-1")

    assert loaded == result


def test_local_storage_loads_run_result_from_jsonl_fallback(tmp_path) -> None:
    result = _sample_result()
    storage = LocalStorage(tmp_path)
    paths = storage.persist_run_result(result, website="https://example.ac.uk")
    paths.result_json.unlink()

    loaded = storage.load_run_result("run-1")

    assert loaded.run_id == "run-1"


def test_local_storage_exports_requested_format_to_destination(tmp_path) -> None:
    result = _sample_result()
    storage = LocalStorage(tmp_path)
    storage.persist_run_result(result, website="https://example.ac.uk")
    destination = tmp_path / "exports"

    path = storage.export_run_result("run-1", output_dir=destination, format="crm")

    assert path == destination / "crm_contacts.csv"
    assert path.exists()


def test_local_storage_export_rejects_unknown_format(tmp_path) -> None:
    result = _sample_result()
    storage = LocalStorage(tmp_path)
    storage.persist_run_result(result, website="https://example.ac.uk")

    try:
        storage.export_run_result("run-1", format="xlsx")
    except ValueError as exc:
        assert "csv, json, crm" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def _sample_result() -> RunResult:
    now = utc_now()
    contact = Contact(
        institution_id="inst-1",
        name="Alex Example",
        role="Director of International Partnerships",
        email="alex@example.ac.uk",
        contact_type=ContactType.PARTNERSHIPS,
        status=ContactStatus.QUALIFIED,
        confidence=0.91,
        score_reason="has_email, partnerships",
        evidence=[
            ContactEvidence(
                source_url="https://example.ac.uk/international",
                evidence_type=EvidenceType.MAILTO,
                extraction_method="mailto",
                confidence=0.8,
            )
        ],
    )
    rejected_contact = Contact(
        institution_id="inst-1",
        role="Conference Sales Office",
        email="conference@example.ac.uk",
        status=ContactStatus.REJECTED,
        confidence=0.0,
        score_reason="irrelevant_mailbox",
    )
    return RunResult(
        run_id="run-1",
        mode=RunMode.SINGLE,
        institution_id="inst-1",
        institution_name="Example University",
        contacts=[contact],
        rejected_contacts=[rejected_contact],
        started_at=now,
        finished_at=now,
        success=True,
    )
