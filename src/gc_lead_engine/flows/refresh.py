from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from gc_lead_engine.graph.runner import run_single_institution
from gc_lead_engine.models import (
    AgentPolicy,
    FailureRecord,
    FailureType,
    Institution,
    RunMode,
    RunResult,
)
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.runtime import RuntimeContext
from gc_lead_engine.storage import LocalStorage, StoredRunPaths
from gc_lead_engine.tools.csv_loader import load_institutions_csv


@dataclass
class RefreshRunSummary:
    input_path: Path
    requested_limit: int | None
    institutions_loaded: int
    runs_completed: int = 0
    successful_runs: int = 0
    contacts_found: int = 0
    stale_or_empty_runs: int = 0
    failed_runs: int = 0
    run_paths: list[StoredRunPaths] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def refresh_from_csv(
    input_path: str | Path,
    *,
    limit: int | None = None,
    output_dir: str | Path = ".",
    continue_on_error: bool = True,
) -> RefreshRunSummary:
    csv_path = Path(input_path)
    institutions = load_institutions_csv(csv_path, limit=limit)
    storage = LocalStorage(output_dir)
    runtime = RuntimeContext(storage=storage)
    policy = AgentPolicy.refresh()
    summary = RefreshRunSummary(
        input_path=csv_path,
        requested_limit=limit,
        institutions_loaded=len(institutions),
    )

    for institution in institutions:
        try:
            result = run_single_institution(institution, policy, runtime=runtime)
        except Exception as exc:
            summary.failed_runs += 1
            summary.errors.append(f"{institution.name}: {exc}")
            result = _failed_refresh_result(institution, policy, exc)
            if not continue_on_error:
                paths = storage.persist_run_result(
                    result,
                    website=institution.homepage_url or "",
                    country=institution.country_code or "",
                )
                summary.run_paths.append(paths)
                raise

        paths = storage.persist_run_result(
            result,
            website=institution.homepage_url or "",
            country=institution.country_code or "",
        )
        summary.run_paths.append(paths)
        summary.runs_completed += 1
        if result.success:
            summary.successful_runs += 1
        else:
            summary.stale_or_empty_runs += 1
        summary.contacts_found += len(result.contacts)

    return summary


def _failed_refresh_result(
    institution: Institution, policy: AgentPolicy, exc: Exception
) -> RunResult:
    now = utc_now()
    run_id = f"refresh_failed_{institution.id}_{int(now.timestamp())}"
    return RunResult(
        run_id=run_id,
        mode=policy.mode if policy.mode == RunMode.REFRESH else RunMode.REFRESH,
        institution_id=institution.id,
        institution_name=institution.name,
        failures=[
            FailureRecord(
                run_id=run_id,
                institution_id=institution.id,
                node_name="refresh_from_csv",
                failure_type=FailureType.UNKNOWN,
                message=str(exc),
                recoverable=True,
            )
        ],
        started_at=now,
        finished_at=now,
        success=False,
        needs_deep_probe=False,
    )
