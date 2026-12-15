from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from gc_lead_engine import __version__
from gc_lead_engine.flows import refresh_from_csv, run_deep_probe_queue, seed_country
from gc_lead_engine.graph.runner import run_single_institution
from gc_lead_engine.models import AgentPolicy, Institution
from gc_lead_engine.storage import LocalStorage

app = typer.Typer(
    name="gc-lead",
    help="Traceable contact intelligence workflows for Gulf Conferences.",
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_version_callback, is_eager=True, help="Show the package version."
        ),
    ] = False,
) -> None:
    """Run contact discovery, refresh, deep-probe, and export workflows."""


@app.command()
def single(
    name: Annotated[str, typer.Option(help="Institution name.")],
    homepage: Annotated[str, typer.Option(help="Institution homepage URL.")],
    output_dir: Annotated[
        Path, typer.Option(help="Directory for .storage and run outputs.")
    ] = Path("."),
) -> None:
    """Run one institution through the contact graph."""
    institution = Institution(
        id=_slugify(name),
        name=name,
        homepage_url=homepage,
    )
    result = run_single_institution(institution, AgentPolicy())
    paths = LocalStorage(output_dir).persist_run_result(
        result,
        website=homepage,
        country=institution.country_code or "",
    )
    typer.echo(f"run_id={result.run_id}")
    typer.echo(f"success={str(result.success).lower()}")
    typer.echo(f"contacts={len(result.contacts)}")
    typer.echo(f"result={paths.result_json}")
    typer.echo(f"contacts_csv={paths.contacts_csv}")


@app.command()
def seed(
    country: Annotated[str, typer.Option(help="ISO country code for OpenAlex seeding.")],
    limit: Annotated[int | None, typer.Option(min=1, help="Maximum institutions to load.")] = None,
    output_dir: Annotated[
        Path, typer.Option(help="Directory for .storage and run outputs.")
    ] = Path("."),
    concurrency: Annotated[
        int, typer.Option(min=1, help="Institutions to process concurrently.")
    ] = 1,
) -> None:
    """Seed institutions from a target source."""
    if concurrency > 1:
        summary = seed_country(
            country,
            limit=limit,
            output_dir=output_dir,
            max_concurrent_institutions=concurrency,
        )
    else:
        summary = seed_country(country, limit=limit, output_dir=output_dir)
    typer.echo(f"country={summary.country}")
    typer.echo(f"institutions_loaded={summary.institutions_loaded}")
    typer.echo(f"runs_completed={summary.runs_completed}")
    typer.echo(f"successful_runs={summary.successful_runs}")
    typer.echo(f"contacts_found={summary.contacts_found}")
    typer.echo(f"deep_probe_queued={summary.deep_probe_queued}")
    typer.echo(f"failed_runs={summary.failed_runs}")
    if summary.run_paths:
        typer.echo(f"runs_dir={summary.run_paths[0].run_dir.parent}")


@app.command("deep-probe")
def deep_probe(
    limit: Annotated[int, typer.Option(min=1, help="Maximum queued institutions to process.")] = 20,
    output_dir: Annotated[
        Path, typer.Option(help="Directory containing .storage and runs.")
    ] = Path("."),
) -> None:
    """Retry institutions that need slower/deeper discovery."""
    summary = run_deep_probe_queue(limit=limit, output_dir=output_dir)
    typer.echo(f"queued_before={summary.queued_before}")
    typer.echo(f"claimed={summary.claimed}")
    typer.echo(f"runs_completed={summary.runs_completed}")
    typer.echo(f"successful_runs={summary.successful_runs}")
    typer.echo(f"contacts_found={summary.contacts_found}")
    typer.echo(f"requeued={summary.requeued}")
    typer.echo(f"failed_runs={summary.failed_runs}")
    if summary.run_paths:
        typer.echo(f"runs_dir={summary.run_paths[0].run_dir.parent}")


@app.command()
def refresh(
    input_path: Annotated[
        Path, typer.Option("--input", help="CSV/list of institutions to refresh.")
    ],
    limit: Annotated[
        int | None, typer.Option(min=1, help="Maximum institutions to refresh.")
    ] = None,
    output_dir: Annotated[
        Path, typer.Option(help="Directory containing .storage and runs.")
    ] = Path("."),
) -> None:
    """Refresh previously discovered contacts."""
    summary = refresh_from_csv(input_path, limit=limit, output_dir=output_dir)
    typer.echo(f"input={summary.input_path}")
    typer.echo(f"institutions_loaded={summary.institutions_loaded}")
    typer.echo(f"runs_completed={summary.runs_completed}")
    typer.echo(f"successful_runs={summary.successful_runs}")
    typer.echo(f"contacts_found={summary.contacts_found}")
    typer.echo(f"stale_or_empty_runs={summary.stale_or_empty_runs}")
    typer.echo(f"failed_runs={summary.failed_runs}")
    if summary.run_paths:
        typer.echo(f"runs_dir={summary.run_paths[0].run_dir.parent}")


@app.command()
def export(
    run_id: Annotated[str, typer.Option(help="Run ID to export.")],
    format: Annotated[
        str,
        typer.Option(
            help="Export format: csv, json, crm, odoo-staging, or extraction-diagnostics."
        ),
    ] = "csv",
    output_dir: Annotated[
        Path, typer.Option(help="Directory containing .storage and runs.")
    ] = Path("."),
    destination: Annotated[
        Path | None, typer.Option(help="Optional destination directory for export file.")
    ] = None,
) -> None:
    """Export stored run results."""
    try:
        path = LocalStorage(output_dir).export_run_result(
            run_id,
            output_dir=destination,
            format=format,
        )
    except FileNotFoundError as exc:
        raise typer.BadParameter(str(exc), param_hint="--run-id") from exc
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--format") from exc
    typer.echo(f"exported={path}")


def _slugify(value: str) -> str:
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in value.strip())
    return "-".join(part for part in slug.split("-") if part) or "manual-institution"
