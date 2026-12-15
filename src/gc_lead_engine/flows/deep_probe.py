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


@dataclass
class DeepProbeRunSummary:
    requested_limit: int
    queued_before: int
    claimed: int
    runs_completed: int = 0
    successful_runs: int = 0
    contacts_found: int = 0
    requeued: int = 0
    failed_runs: int = 0
    run_paths: list[StoredRunPaths] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def run_deep_probe_queue(
    *,
    limit: int = 20,
    output_dir: str | Path = ".",
    continue_on_error: bool = True,
) -> DeepProbeRunSummary:
    storage = LocalStorage(output_dir)
    runtime = RuntimeContext(storage=storage, run_settings={"checkpoint": True})
    queued_before = len(storage.load_deep_probe_queue())
    items = storage.claim_deep_probe_items(limit)
    summary = DeepProbeRunSummary(
        requested_limit=limit,
        queued_before=queued_before,
        claimed=len(items),
    )
    policy = AgentPolicy.deep_probe()

    for item in items:
        storage.write_deep_probe_in_progress(item)
        institution = Institution(
            id=item.institution_id,
            name=item.institution_name,
            homepage_url=item.homepage_url,
        )
        try:
            result = run_single_institution(institution, policy, runtime=runtime)
        except Exception as exc:
            summary.failed_runs += 1
            summary.errors.append(f"{item.institution_name}: {exc}")
            result = _failed_deep_probe_result(institution, policy, exc)
            if not continue_on_error:
                paths = storage.persist_run_result(result, website=institution.homepage_url or "")
                summary.run_paths.append(paths)
                raise

        paths = storage.persist_run_result(result, website=institution.homepage_url or "")
        summary.run_paths.append(paths)
        summary.runs_completed += 1
        if result.success:
            summary.successful_runs += 1
        summary.contacts_found += len(result.contacts)
        if result.needs_deep_probe:
            summary.requeued += 1
        storage.clear_deep_probe_in_progress(item)

    return summary


def _failed_deep_probe_result(
    institution: Institution, policy: AgentPolicy, exc: Exception
) -> RunResult:
    now = utc_now()
    run_id = f"deep_probe_failed_{institution.id}_{int(now.timestamp())}"
    return RunResult(
        run_id=run_id,
        mode=policy.mode if policy.mode == RunMode.DEEP_PROBE else RunMode.DEEP_PROBE,
        institution_id=institution.id,
        institution_name=institution.name,
        failures=[
            FailureRecord(
                run_id=run_id,
                institution_id=institution.id,
                node_name="run_deep_probe_queue",
                failure_type=FailureType.UNKNOWN,
                message=str(exc),
                recoverable=True,
            )
        ],
        started_at=now,
        finished_at=now,
        success=False,
        needs_deep_probe=True,
    )
