from __future__ import annotations

from gc_lead_engine.flows import seed as seed_module
from gc_lead_engine.models import Contact, Institution, RunMode, RunResult, TargetSource
from gc_lead_engine.models.time import utc_now


def test_seed_country_runs_and_persists_institutions(monkeypatch, tmp_path) -> None:
    institutions = [
        Institution(
            id="I1",
            name="Example One",
            country_code="GB",
            homepage_url="https://one.ac.uk",
            source=TargetSource.OPENALEX,
        ),
        Institution(
            id="I2",
            name="Example Two",
            country_code="GB",
            homepage_url="https://two.ac.uk",
            source=TargetSource.OPENALEX,
        ),
    ]

    monkeypatch.setattr(
        seed_module, "load_openalex_country", lambda country, limit=None: institutions
    )

    def fake_run(institution, policy, runtime=None):
        now = utc_now()
        contacts = (
            [
                Contact(
                    institution_id=institution.id,
                    email=f"hello@{institution.id.lower()}.ac.uk",
                    confidence=0.8,
                )
            ]
            if institution.id == "I1"
            else []
        )
        return RunResult(
            run_id=f"run-{institution.id}",
            mode=RunMode.SEED,
            institution_id=institution.id,
            institution_name=institution.name,
            contacts=contacts,
            started_at=now,
            finished_at=now,
            success=bool(contacts),
            needs_deep_probe=not contacts,
        )

    monkeypatch.setattr(seed_module, "run_single_institution", fake_run)

    summary = seed_module.seed_country("gb", limit=2, output_dir=tmp_path)

    assert summary.country == "GB"
    assert summary.institutions_loaded == 2
    assert summary.runs_completed == 2
    assert summary.successful_runs == 1
    assert summary.contacts_found == 1
    assert summary.deep_probe_queued == 1
    assert (tmp_path / ".storage" / "deep_probe_queue.jsonl").exists()
    assert list((tmp_path / "runs").glob("*/run-I1/result.json"))
    assert list((tmp_path / "runs").glob("*/run-I2/result.json"))


def test_seed_country_captures_failed_institution(monkeypatch, tmp_path) -> None:
    institutions = [
        Institution(
            id="I1",
            name="Example One",
            country_code="GB",
            homepage_url="https://one.ac.uk",
            source=TargetSource.OPENALEX,
        )
    ]
    monkeypatch.setattr(
        seed_module, "load_openalex_country", lambda country, limit=None: institutions
    )
    monkeypatch.setattr(
        seed_module,
        "run_single_institution",
        lambda institution, policy, runtime=None: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    summary = seed_module.seed_country("GB", limit=1, output_dir=tmp_path)

    assert summary.failed_runs == 1
    assert summary.runs_completed == 1
    assert summary.deep_probe_queued == 1
    assert "boom" in summary.errors[0]
    assert (tmp_path / ".storage" / "failures.jsonl").exists()
