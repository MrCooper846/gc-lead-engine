from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from gc_lead_engine.graph import nodes, routers
from gc_lead_engine.graph.builder import build_contact_graph
from gc_lead_engine.models import AgentPolicy, ContactGraphState, Institution, RunResult
from gc_lead_engine.runtime import RuntimeContext


def run_single_institution(
    institution: Institution,
    policy: AgentPolicy | None = None,
    runtime: RuntimeContext | None = None,
) -> RunResult:
    if runtime and runtime.run_settings.get("checkpoint"):
        return run_single_institution_deterministic(institution, policy, runtime=runtime)
    return run_single_institution_langgraph(institution, policy, runtime=runtime)


def run_single_institution_deterministic(
    institution: Institution,
    policy: AgentPolicy | None = None,
    runtime: RuntimeContext | None = None,
) -> RunResult:
    state: ContactGraphState = {"institution": institution, "policy": policy or AgentPolicy()}
    checkpoint_sequence = 0

    def apply_node(node_name: str, function) -> None:
        nonlocal checkpoint_sequence
        state.update(function(state))
        checkpoint_sequence += 1
        _write_checkpoint(runtime, state, node_name, checkpoint_sequence)

    apply_node("initialise_run", nodes.initialise_run)
    _load_previous_trace_from_runtime(runtime, state)
    apply_node("resolve_homepage", nodes.resolve_homepage_node)
    apply_node("load_previous_trace", nodes.load_previous_trace_node)
    apply_node("discover_candidate_pages", nodes.discover_candidate_pages_node)
    apply_node("rank_page_queue", nodes.rank_page_queue_node)

    while True:
        apply_node("fetch_pages", nodes.fetch_pages_node)
        route = routers.route_after_batch(state)
        if route == "extract_contacts":
            apply_node("extract_contacts", nodes.extract_contacts_node)
            apply_node("score_contacts", nodes.score_contacts_node)
            apply_node("dedupe_contacts", nodes.dedupe_contacts_node)
            route = routers.route_after_batch(state)
        if route == "agentic_probe":
            apply_node("agentic_probe", nodes.agentic_probe_node)
            route = routers.route_after_agentic_probe(state)
            if route == "score_contacts":
                apply_node("score_contacts", nodes.score_contacts_node)
                apply_node("dedupe_contacts", nodes.dedupe_contacts_node)
                route = routers.route_after_batch(state)
        if route == "finalise_success":
            apply_node("finalise_success", nodes.finalise_success_node)
            break
        if route == "finalise_empty_or_deep_probe":
            apply_node("finalise_empty_or_deep_probe", nodes.finalise_empty_or_deep_probe_node)
            break

    result = state.get("result")
    if result is None:
        raise RuntimeError("graph runner finished without a result")
    return result


def run_single_institution_langgraph(
    institution: Institution,
    policy: AgentPolicy | None = None,
    runtime: RuntimeContext | None = None,
) -> RunResult:
    _ = runtime
    graph = build_contact_graph()
    final_state = graph.invoke({"institution": institution, "policy": policy or AgentPolicy()})
    result = final_state.get("result")
    if result is None:
        raise RuntimeError("compiled graph finished without a result")
    return result


async def arun_single_institution(
    institution: Institution,
    policy: AgentPolicy | None = None,
    runtime: RuntimeContext | None = None,
) -> RunResult:
    state: ContactGraphState = {"institution": institution, "policy": policy or AgentPolicy()}
    checkpoint_sequence = 0

    def checkpoint(node_name: str) -> None:
        nonlocal checkpoint_sequence
        checkpoint_sequence += 1
        _write_checkpoint(runtime, state, node_name, checkpoint_sequence)

    state.update(nodes.initialise_run(state))
    _load_previous_trace_from_runtime(runtime, state)
    checkpoint("initialise_run")
    state.update(await _to_thread_node(nodes.resolve_homepage_node, state))
    checkpoint("resolve_homepage")
    state.update(nodes.load_previous_trace_node(state))
    checkpoint("load_previous_trace")
    state.update(await _to_thread_node(nodes.discover_candidate_pages_node, state))
    checkpoint("discover_candidate_pages")
    state.update(nodes.rank_page_queue_node(state))
    checkpoint("rank_page_queue")

    while True:
        state.update(await nodes.afetch_pages_node(state))
        checkpoint("fetch_pages")
        route = routers.route_after_batch(state)
        if route == "extract_contacts":
            state.update(await _to_thread_node(nodes.extract_contacts_node, state))
            checkpoint("extract_contacts")
            state.update(nodes.score_contacts_node(state))
            checkpoint("score_contacts")
            state.update(nodes.dedupe_contacts_node(state))
            checkpoint("dedupe_contacts")
            route = routers.route_after_batch(state)
        if route == "agentic_probe":
            state.update(await _to_thread_node(nodes.agentic_probe_node, state))
            checkpoint("agentic_probe")
            route = routers.route_after_agentic_probe(state)
            if route == "score_contacts":
                state.update(nodes.score_contacts_node(state))
                checkpoint("score_contacts")
                state.update(nodes.dedupe_contacts_node(state))
                checkpoint("dedupe_contacts")
                route = routers.route_after_batch(state)
        if route == "finalise_success":
            state.update(nodes.finalise_success_node(state))
            checkpoint("finalise_success")
            break
        if route == "finalise_empty_or_deep_probe":
            state.update(nodes.finalise_empty_or_deep_probe_node(state))
            checkpoint("finalise_empty_or_deep_probe")
            break

    result = state.get("result")
    if result is None:
        raise RuntimeError("async graph runner finished without a result")
    return result


async def _to_thread_node(function, state: ContactGraphState) -> ContactGraphState:
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gc-lead-node")
    future = executor.submit(function, state)
    try:
        while not future.done():
            await asyncio.sleep(0.01)
        return future.result()
    except asyncio.CancelledError:
        future.cancel()
        raise
    finally:
        executor.shutdown(wait=True, cancel_futures=True)


def _write_checkpoint(
    runtime: RuntimeContext | None,
    state: ContactGraphState,
    node_name: str,
    sequence: int,
) -> None:
    if not runtime or not runtime.run_settings.get("checkpoint"):
        return
    storage = runtime.storage
    if storage is None or not hasattr(storage, "write_run_checkpoint"):
        return
    storage.write_run_checkpoint(state, node_name=node_name, sequence=sequence)


def _load_previous_trace_from_runtime(
    runtime: RuntimeContext | None, state: ContactGraphState
) -> None:
    policy = state.get("policy") or AgentPolicy()
    if not policy.use_previous_traces:
        return
    storage = runtime.storage if runtime else None
    if storage is None or not hasattr(storage, "load_previous_trace"):
        return
    institution = state.get("institution")
    if institution is None:
        return
    state["previous_trace"] = storage.load_previous_trace(institution.id)
