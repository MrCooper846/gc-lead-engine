from __future__ import annotations

import pytest
from rich.text import Text
from typer.testing import CliRunner

from gc_lead_engine import cli
from gc_lead_engine.cli import app
from gc_lead_engine.models import Contact, RunMode, RunResult
from gc_lead_engine.models.time import utc_now


def test_cli_help() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "single" in result.output
    assert "seed" in result.output
    assert "deep-probe" in result.output


def test_cli_version() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert "0.1.0" in result.output


def test_cli_single_persists_run(monkeypatch, tmp_path) -> None:
    now = utc_now()

    def fake_run_single_institution(institution, policy):
        return RunResult(
            run_id="run-cli",
            mode=RunMode.SINGLE,
            institution_id=institution.id,
            institution_name=institution.name,
            contacts=[
                Contact(institution_id=institution.id, email="hello@example.ac.uk", confidence=0.8)
            ],
            started_at=now,
            finished_at=now,
            success=True,
        )

    monkeypatch.setattr(cli, "run_single_institution", fake_run_single_institution)

    result = CliRunner().invoke(
        app,
        [
            "single",
            "--name",
            "Example University",
            "--homepage",
            "https://example.ac.uk",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    assert "run_id=run-cli" in result.output
    assert "contacts=1" in result.output
    assert (tmp_path / ".storage" / "runs.jsonl").exists()
    assert list((tmp_path / "runs").glob("*/run-cli/result.json"))
    assert list((tmp_path / "runs").glob("*/run-cli/rejected_contacts.csv"))


def test_cli_seed_prints_summary(monkeypatch, tmp_path) -> None:
    class FakeSummary:
        country = "GB"
        institutions_loaded = 2
        runs_completed = 2
        successful_runs = 1
        contacts_found = 3
        deep_probe_queued = 1
        failed_runs = 0
        run_paths = ()

    monkeypatch.setattr(
        cli, "seed_country", lambda country, limit=None, output_dir=".": FakeSummary()
    )

    result = CliRunner().invoke(
        app,
        [
            "seed",
            "--country",
            "GB",
            "--limit",
            "2",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    assert "country=GB" in result.output
    assert "institutions_loaded=2" in result.output
    assert "contacts_found=3" in result.output


def test_cli_export_writes_requested_file(tmp_path) -> None:
    now = utc_now()
    stored = RunResult(
        run_id="run-export",
        mode=RunMode.SINGLE,
        institution_id="inst-1",
        institution_name="Example University",
        contacts=[Contact(institution_id="inst-1", email="hello@example.ac.uk", confidence=0.8)],
        started_at=now,
        finished_at=now,
        success=True,
    )
    cli.LocalStorage(tmp_path).persist_run_result(stored)
    destination = tmp_path / "exports"

    result = CliRunner().invoke(
        app,
        [
            "export",
            "--run-id",
            "run-export",
            "--format",
            "json",
            "--output-dir",
            str(tmp_path),
            "--destination",
            str(destination),
        ],
    )

    assert result.exit_code == 0
    assert "exported=" in result.output
    assert (destination / "result.json").exists()


def test_cli_export_writes_odoo_staging_file(tmp_path) -> None:
    now = utc_now()
    stored = RunResult(
        run_id="run-odoo-export",
        mode=RunMode.SINGLE,
        institution_id="inst-1",
        institution_name="Example University",
        contacts=[Contact(institution_id="inst-1", email="hello@example.ac.uk", confidence=0.8)],
        started_at=now,
        finished_at=now,
        success=True,
    )
    cli.LocalStorage(tmp_path).persist_run_result(stored)
    destination = tmp_path / "exports"

    result = CliRunner().invoke(
        app,
        [
            "export",
            "--run-id",
            "run-odoo-export",
            "--format",
            "odoo-staging",
            "--output-dir",
            str(tmp_path),
            "--destination",
            str(destination),
        ],
    )

    assert result.exit_code == 0
    assert "exported=" in result.output
    assert (destination / "odoo_staging_contacts.csv").exists()


def test_cli_export_reports_missing_run(tmp_path) -> None:
    result = CliRunner().invoke(
        app,
        [
            "export",
            "--run-id",
            "missing",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code != 0
    assert "Run result not found" in result.output


def test_cli_deep_probe_prints_summary(monkeypatch, tmp_path) -> None:
    class FakeSummary:
        queued_before = 4
        claimed = 2
        runs_completed = 2
        successful_runs = 1
        contacts_found = 5
        requeued = 1
        failed_runs = 0
        run_paths = ()

    monkeypatch.setattr(
        cli,
        "run_deep_probe_queue",
        lambda limit=20, output_dir=".": FakeSummary(),
    )

    result = CliRunner().invoke(
        app,
        [
            "deep-probe",
            "--limit",
            "2",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    assert "queued_before=4" in result.output
    assert "claimed=2" in result.output
    assert "contacts_found=5" in result.output


def test_cli_refresh_prints_summary(monkeypatch, tmp_path) -> None:
    input_path = tmp_path / "refresh.csv"
    input_path.write_text("name,homepage\nExample,https://example.ac.uk\n", encoding="utf-8")

    class FakeSummary:
        institutions_loaded = 1
        runs_completed = 1
        successful_runs = 1
        contacts_found = 2
        stale_or_empty_runs = 0
        failed_runs = 0
        run_paths = ()

        def __init__(self, path):
            self.input_path = path

    monkeypatch.setattr(
        cli,
        "refresh_from_csv",
        lambda input_path, limit=None, output_dir=".": FakeSummary(input_path),
    )

    result = CliRunner().invoke(
        app,
        [
            "refresh",
            "--input",
            str(input_path),
            "--limit",
            "1",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 0
    assert "institutions_loaded=1" in result.output
    assert "contacts_found=2" in result.output
    assert "stale_or_empty_runs=0" in result.output


@pytest.mark.parametrize("command", ["single", "seed", "deep-probe", "refresh", "export"])
@pytest.mark.parametrize("color", [False, True])
def test_subcommand_help(command, color, monkeypatch) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1" if color else "0")
    result = CliRunner().invoke(app, [command, "--help"], color=color)
    assert result.exit_code == 0, result.output
    assert "--output-dir" in Text.from_ansi(result.output).plain
