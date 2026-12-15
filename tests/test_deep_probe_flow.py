from __future__ import annotations

from gc_lead_engine.flows import deep_probe as deep_probe_module
from gc_lead_engine.models import Contact, DeepProbeQueueItem, RunMode, RunResult
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.storage import LocalStorage


def test_storage_claims_deep_probe_items_by_priority(tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    storage.write_deep_probe_queue(
        [
            DeepProbeQueueItem(
                institution_id="low", institution_name="Low", reason="x", priority=10
            ),
            DeepProbeQueueItem(
                institution_id="high", institution_name="High", reason="x", priority=90
            ),
        ]
    )

    claimed = storage.claim_deep_probe_items(1)
    remaining = storage.load_deep_probe_queue()

    assert [item.institution_id for item in claimed] == ["high"]
    assert [item.institution_id for item in remaining] == ["low"]


def test_run_deep_probe_queue_processes_and_requeues_empty_results(monkeypatch, tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    storage.write_deep_probe_queue(
        [
            DeepProbeQueueItem(
                institution_id="I1",
                institution_name="Example One",
                homepage_url="https://one.ac.uk",
                reason="no contacts",
            ),
            DeepProbeQueueItem(
                institution_id="I2",
                institution_name="Example Two",
                homepage_url="https://two.ac.uk",
                reason="no contacts",
            ),
        ]
    )

    def fake_run(institution, policy, runtime=None):
        marker = tmp_path / ".storage" / "deep_probe_in_progress" / f"{institution.id}.json"
        assert marker.exists()
        now = utc_now()
        contacts = (
            [Contact(institution_id=institution.id, email="hello@one.ac.uk", confidence=0.8)]
            if institution.id == "I1"
            else []
        )
        return RunResult(
            run_id=f"probe-{institution.id}",
            mode=RunMode.DEEP_PROBE,
            institution_id=institution.id,
            institution_name=institution.name,
            contacts=contacts,
            started_at=now,
            finished_at=now,
            success=bool(contacts),
            needs_deep_probe=not contacts,
        )

    monkeypatch.setattr(deep_probe_module, "run_single_institution", fake_run)

    summary = deep_probe_module.run_deep_probe_queue(limit=2, output_dir=tmp_path)

    assert summary.queued_before == 2
    assert summary.claimed == 2
    assert summary.runs_completed == 2
    assert summary.successful_runs == 1
    assert summary.contacts_found == 1
    assert summary.requeued == 1
    queue = storage.load_deep_probe_queue()
    assert [item.institution_id for item in queue] == ["I2"]
    assert not (tmp_path / ".storage" / "deep_probe_in_progress" / "I1.json").exists()
    assert not (tmp_path / ".storage" / "deep_probe_in_progress" / "I2.json").exists()


def test_run_deep_probe_queue_captures_failed_attempt(monkeypatch, tmp_path) -> None:
    storage = LocalStorage(tmp_path)
    storage.write_deep_probe_queue(
        [
            DeepProbeQueueItem(
                institution_id="I1",
                institution_name="Example One",
                homepage_url="https://one.ac.uk",
                reason="no contacts",
            )
        ]
    )
    monkeypatch.setattr(
        deep_probe_module,
        "run_single_institution",
        lambda institution, policy, runtime=None: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    summary = deep_probe_module.run_deep_probe_queue(limit=1, output_dir=tmp_path)

    assert summary.failed_runs == 1
    assert summary.runs_completed == 1
    assert summary.requeued == 1
    assert "boom" in summary.errors[0]
    assert storage.load_deep_probe_queue()[0].institution_id == "I1"
