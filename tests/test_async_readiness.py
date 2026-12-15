from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from gc_lead_engine.flows import seed as seed_module
from gc_lead_engine.graph import nodes
from gc_lead_engine.models import (
    AgentPolicy,
    CandidatePage,
    ContactGraphState,
    FetchedPage,
    Institution,
    RunMode,
    RunResult,
    TargetSource,
)
from gc_lead_engine.models.time import utc_now
from gc_lead_engine.runtime import RuntimeContext


def test_policy_exposes_concurrency_and_timeout_fields() -> None:
    policy = AgentPolicy(
        max_concurrent_institutions=3,
        max_concurrent_fetches=7,
        max_concurrent_fetches_per_domain=2,
        max_concurrent_playwright_pages=2,
        max_concurrent_llm_calls=4,
        http_timeout_seconds=12.5,
        homepage_timeout_seconds=3.0,
        llm_timeout_seconds=45.0,
        playwright_timeout_seconds=20.0,
        per_domain_delay_seconds=0.25,
    )

    dumped = policy.model_dump()

    assert dumped["max_concurrent_institutions"] == 3
    assert dumped["max_concurrent_fetches"] == 7
    assert dumped["http_timeout_seconds"] == 12.5
    assert dumped["per_domain_delay_seconds"] == 0.25


def test_policy_rejects_invalid_concurrency_and_timeout_values() -> None:
    with pytest.raises(ValidationError):
        AgentPolicy(max_concurrent_fetches=0)

    with pytest.raises(ValidationError):
        AgentPolicy(http_timeout_seconds=0)

    with pytest.raises(ValidationError):
        AgentPolicy(per_domain_delay_seconds=-0.1)


def test_runtime_context_is_live_resource_container_not_graph_state() -> None:
    context = RuntimeContext(storage=object(), logger=None)

    assert context.storage is not None
    assert context.domain_limiters == {}
    assert "runtime" not in ContactGraphState.__annotations__


def test_async_fetch_pages_node_fetches_batch_concurrently(monkeypatch) -> None:
    active = 0
    max_active = 0
    guard = __import__("threading").Lock()

    def fake_fetch(candidate, policy, timeout=20.0):
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        __import__("time").sleep(0.05)
        with guard:
            active -= 1
        return FetchedPage(
            institution_id=candidate.institution_id,
            url=candidate.url,
            final_url=candidate.url,
            success=True,
            text=f"International office {candidate.url}",
        )

    monkeypatch.setattr(nodes, "fetch_page", fake_fetch)
    state = nodes.initialise_run(
        {
            "institution": Institution(
                id="inst-1", name="Example", homepage_url="https://example.ac.uk"
            ),
            "policy": AgentPolicy(max_concurrent_fetches=3, max_pages=3),
            "page_queue": [
                CandidatePage(
                    institution_id="inst-1", url=f"https://example.ac.uk/{index}", source="test"
                )
                for index in range(3)
            ],
        }
    )

    state.update(asyncio.run(nodes.afetch_pages_node(state)))

    assert len(state["pages_to_extract"]) == 3
    assert max_active == 3
    assert state["trace"][-1].data["async"] is True


def test_seed_country_can_process_institutions_concurrently(monkeypatch, tmp_path) -> None:
    institutions = [
        Institution(
            id=f"I{index}",
            name=f"Example {index}",
            country_code="GB",
            homepage_url=f"https://{index}.ac.uk",
            source=TargetSource.OPENALEX,
        )
        for index in range(3)
    ]
    active = 0
    max_active = 0
    lock = asyncio.Lock()

    monkeypatch.setattr(
        seed_module, "load_openalex_country", lambda country, limit=None: institutions
    )

    async def fake_run(institution, policy, runtime=None):
        nonlocal active, max_active
        async with lock:
            active += 1
            max_active = max(max_active, active)
        await asyncio.sleep(0.05)
        async with lock:
            active -= 1
        now = utc_now()
        return RunResult(
            run_id=f"run-{institution.id}",
            mode=RunMode.SEED,
            institution_id=institution.id,
            institution_name=institution.name,
            started_at=now,
            finished_at=now,
            success=False,
            needs_deep_probe=True,
        )

    monkeypatch.setattr(seed_module, "arun_single_institution", fake_run)

    summary = seed_module.seed_country(
        "GB",
        limit=3,
        output_dir=tmp_path,
        max_concurrent_institutions=3,
    )

    assert summary.runs_completed == 3
    assert summary.deep_probe_queued == 3
    assert max_active == 3
