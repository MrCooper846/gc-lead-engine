from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from gc_lead_engine.graph.runner import arun_single_institution, run_single_institution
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
from gc_lead_engine.tools.openalex import load_openalex_country


@dataclass
class SeedRunSummary:
    country: str
    requested_limit: int | None
    institutions_loaded: int
    runs_completed: int = 0
    successful_runs: int = 0
    contacts_found: int = 0
    deep_probe_queued: int = 0
    failed_runs: int = 0
    run_paths: list[StoredRunPaths] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def seed_country(
    country_code: str,
    *,
    limit: int | None = None,
    output_dir: str | Path = ".",
    continue_on_error: bool = True,
    max_concurrent_institutions: int | None = None,
) -> SeedRunSummary:
    if max_concurrent_institutions and max_concurrent_institutions > 1:
        return asyncio.run(
            aseed_country(
                country_code,
                limit=limit,
                output_dir=output_dir,
                continue_on_error=continue_on_error,
                max_concurrent_institutions=max_concurrent_institutions,
            )
        )

    country = country_code.strip().upper()
    institutions = load_openalex_country(country, limit=limit)
    storage = LocalStorage(output_dir)
    runtime = RuntimeContext(storage=storage)
    policy = AgentPolicy.seed()
    summary = SeedRunSummary(
        country=country,
        requested_limit=limit,
        institutions_loaded=len(institutions),
    )

    for institution in institutions:
        try:
            result = run_single_institution(institution, policy, runtime=runtime)
        except Exception as exc:
            summary.failed_runs += 1
            summary.errors.append(f"{institution.name}: {exc}")
            result = _failed_seed_result(institution, policy, exc)
            if not continue_on_error:
                paths = storage.persist_run_result(
                    result,
                    website=institution.homepage_url or "",
                    country=institution.country_code or country,
                )
                summary.run_paths.append(paths)
                raise

        paths = storage.persist_run_result(
            result,
            website=institution.homepage_url or "",
            country=institution.country_code or country,
        )
        summary.run_paths.append(paths)
        summary.runs_completed += 1
        if result.success:
            summary.successful_runs += 1
        summary.contacts_found += len(result.contacts)
        if result.needs_deep_probe:
            summary.deep_probe_queued += 1

    return summary


async def aseed_country(
    country_code: str,
    *,
    limit: int | None = None,
    output_dir: str | Path = ".",
    continue_on_error: bool = True,
    max_concurrent_institutions: int = 5,
) -> SeedRunSummary:
    country = country_code.strip().upper()
    institutions = await _run_in_worker(load_openalex_country, country, limit)
    storage = LocalStorage(output_dir)
    runtime = RuntimeContext(storage=storage)
    policy = AgentPolicy.seed().model_copy(
        update={"max_concurrent_institutions": max_concurrent_institutions}
    )
    summary = SeedRunSummary(
        country=country,
        requested_limit=limit,
        institutions_loaded=len(institutions),
    )
    semaphore = asyncio.Semaphore(max_concurrent_institutions)

    async def run_one(institution: Institution) -> tuple[Institution, RunResult, Exception | None]:
        async with semaphore:
            try:
                result = await arun_single_institution(institution, policy, runtime=runtime)
                return institution, result, None
            except Exception as exc:
                logging.getLogger(__name__).exception("Institution seed run failed")
                return institution, _failed_seed_result(institution, policy, exc), exc

    tasks = [asyncio.create_task(run_one(institution)) for institution in institutions]
    for completed in asyncio.as_completed(tasks):
        institution, result, exc = await completed
        if exc is not None:
            summary.failed_runs += 1
            summary.errors.append(f"{institution.name}: {exc}")

        paths = await _run_in_worker(
            storage.persist_run_result,
            result,
            website=institution.homepage_url or "",
            country=institution.country_code or country,
        )
        summary.run_paths.append(paths)
        summary.runs_completed += 1
        if result.success:
            summary.successful_runs += 1
        summary.contacts_found += len(result.contacts)
        if result.needs_deep_probe:
            summary.deep_probe_queued += 1

        if exc is not None and not continue_on_error:
            for task in tasks:
                if not task.done():
                    task.cancel()
            raise exc

    return summary


async def _run_in_worker(function, *args, **kwargs):
    """Run blocking seed work without relying on the loop's default executor shutdown."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gc-lead-seed")
    future = executor.submit(partial(function, *args, **kwargs))
    try:
        while not future.done():
            await asyncio.sleep(0.01)
        return future.result()
    except asyncio.CancelledError:
        future.cancel()
        raise
    finally:
        executor.shutdown(wait=True, cancel_futures=True)


def _failed_seed_result(institution: Institution, policy: AgentPolicy, exc: Exception) -> RunResult:
    now = utc_now()
    run_id = f"seed_failed_{institution.id}_{int(now.timestamp())}"
    return RunResult(
        run_id=run_id,
        mode=policy.mode if policy.mode == RunMode.SEED else RunMode.SEED,
        institution_id=institution.id,
        institution_name=institution.name,
        failures=[
            FailureRecord(
                run_id=run_id,
                institution_id=institution.id,
                node_name="seed_country",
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
