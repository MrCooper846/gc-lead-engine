from __future__ import annotations

from gc_lead_engine.graph.builder import build_contact_graph
from gc_lead_engine.graph import nodes, routers
from gc_lead_engine.models import AgentPolicy, ContactGraphState, Institution, RunResult
from gc_lead_engine.runtime import RuntimeContext


def run_single_institution(
    institution: Institution,
    policy: AgentPolicy | None = None,
    runtime: RuntimeContext | None = None,
) -> RunResult:
    return run_single_institution_langgraph(institution, policy, runtime=runtime)


def run_single_institution_deterministic(
    institution: Institution,
    policy: AgentPolicy | None = None,
    runtime: RuntimeContext | None = None,
) -> RunResult:
    _ = runtime
    state: ContactGraphState = {"institution": institution, "policy": policy or AgentPolicy()}
    state.update(nodes.initialise_run(state))
    state.update(nodes.resolve_homepage_node(state))
    state.update(nodes.load_previous_trace_node(state))
    state.update(nodes.discover_candidate_pages_node(state))
    state.update(nodes.rank_page_queue_node(state))

    while True:
        state.update(nodes.fetch_pages_node(state))
        route = routers.route_after_batch(state)
        if route == "extract_contacts":
            state.update(nodes.extract_contacts_node(state))
            state.update(nodes.score_contacts_node(state))
            state.update(nodes.dedupe_contacts_node(state))
            route = routers.route_after_batch(state)
        if route == "finalise_success":
            state.update(nodes.finalise_success_node(state))
            break
        if route == "finalise_empty_or_deep_probe":
            state.update(nodes.finalise_empty_or_deep_probe_node(state))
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
    _ = runtime
    state: ContactGraphState = {"institution": institution, "policy": policy or AgentPolicy()}
    state.update(nodes.initialise_run(state))
    state.update(await _to_thread_node(nodes.resolve_homepage_node, state))
    state.update(nodes.load_previous_trace_node(state))
    state.update(await _to_thread_node(nodes.discover_candidate_pages_node, state))
    state.update(nodes.rank_page_queue_node(state))

    while True:
        state.update(await nodes.afetch_pages_node(state))
        route = routers.route_after_batch(state)
        if route == "extract_contacts":
            state.update(await _to_thread_node(nodes.extract_contacts_node, state))
            state.update(nodes.score_contacts_node(state))
            state.update(nodes.dedupe_contacts_node(state))
            route = routers.route_after_batch(state)
        if route == "finalise_success":
            state.update(nodes.finalise_success_node(state))
            break
        if route == "finalise_empty_or_deep_probe":
            state.update(nodes.finalise_empty_or_deep_probe_node(state))
            break

    result = state.get("result")
    if result is None:
        raise RuntimeError("async graph runner finished without a result")
    return result


async def _to_thread_node(function, state: ContactGraphState) -> ContactGraphState:
    import asyncio

    return await asyncio.to_thread(function, state)
