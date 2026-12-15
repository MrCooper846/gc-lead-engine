from __future__ import annotations

from gc_lead_engine.flows import refresh as refresh_module
from gc_lead_engine.models import Contact, RunMode, RunResult
from gc_lead_engine.models.time import utc_now


def test_refresh_from_csv_runs_and_persists(monkeypatch, tmp_path) -> None:
    input_path = tmp_path / "refresh.csv"
    input_path.write_text(
        "id,name,homepage_url,country_code\n"
        "I1,Example One,https://one.ac.uk,GB\n"
        "I2,Example Two,https://two.ac.uk,GB\n",
        encoding="utf-8",
    )

    def fake_run(institution, policy, runtime=None):
        now = utc_now()
        contacts = (
            [Contact(institution_id=institution.id, email="hello@one.ac.uk", confidence=0.8)]
            if institution.id == "I1"
            else []
        )
        return RunResult(
            run_id=f"refresh-{institution.id}",
            mode=RunMode.REFRESH,
            institution_id=institution.id,
            institution_name=institution.name,
            contacts=contacts,
            started_at=now,
            finished_at=now,
            success=bool(contacts),
            needs_deep_probe=False,
        )

    monkeypatch.setattr(refresh_module, "run_single_institution", fake_run)

    summary = refresh_module.refresh_from_csv(input_path, output_dir=tmp_path)

    assert summary.institutions_loaded == 2
    assert summary.runs_completed == 2
    assert summary.successful_runs == 1
    assert summary.contacts_found == 1
    assert summary.stale_or_empty_runs == 1
    assert not (tmp_path / ".storage" / "deep_probe_queue.jsonl").exists()
    assert list((tmp_path / "runs").glob("*/refresh-I1/result.json"))


def test_refresh_from_csv_captures_failed_institution(monkeypatch, tmp_path) -> None:
    input_path = tmp_path / "refresh.csv"
    input_path.write_text(
        "id,name,homepage_url\nI1,Example One,https://one.ac.uk\n", encoding="utf-8"
    )
    monkeypatch.setattr(
        refresh_module,
        "run_single_institution",
        lambda institution, policy, runtime=None: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    summary = refresh_module.refresh_from_csv(input_path, output_dir=tmp_path)

    assert summary.failed_runs == 1
    assert summary.runs_completed == 1
    assert summary.stale_or_empty_runs == 1
    assert "boom" in summary.errors[0]
    assert not (tmp_path / ".storage" / "deep_probe_queue.jsonl").exists()
