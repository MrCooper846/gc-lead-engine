from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from gc_lead_engine.graph import nodes, routers
from gc_lead_engine.models import ContactGraphState


def build_contact_graph():
    graph = StateGraph(ContactGraphState)

    graph.add_node("initialise_run", nodes.initialise_run)
    graph.add_node("resolve_homepage", nodes.resolve_homepage_node)
    graph.add_node("load_previous_trace", nodes.load_previous_trace_node)
    graph.add_node("discover_candidate_pages", nodes.discover_candidate_pages_node)
    graph.add_node("rank_page_queue", nodes.rank_page_queue_node)
    graph.add_node("fetch_pages", nodes.fetch_pages_node)
    graph.add_node("extract_contacts", nodes.extract_contacts_node)
    graph.add_node("score_contacts", nodes.score_contacts_node)
    graph.add_node("dedupe_contacts", nodes.dedupe_contacts_node)
    graph.add_node("agentic_probe", nodes.agentic_probe_node)
    graph.add_node("finalise_success", nodes.finalise_success_node)
    graph.add_node("finalise_empty_or_deep_probe", nodes.finalise_empty_or_deep_probe_node)

    graph.add_edge(START, "initialise_run")
    graph.add_edge("initialise_run", "resolve_homepage")
    graph.add_edge("resolve_homepage", "load_previous_trace")
    graph.add_edge("load_previous_trace", "discover_candidate_pages")
    graph.add_edge("discover_candidate_pages", "rank_page_queue")
    graph.add_edge("rank_page_queue", "fetch_pages")
    graph.add_conditional_edges(
        "fetch_pages",
        routers.route_after_batch,
        {
            "extract_contacts": "extract_contacts",
            "fetch_pages": "fetch_pages",
            "agentic_probe": "agentic_probe",
            "finalise_success": "finalise_success",
            "finalise_empty_or_deep_probe": "finalise_empty_or_deep_probe",
        },
    )
    graph.add_edge("extract_contacts", "score_contacts")
    graph.add_edge("score_contacts", "dedupe_contacts")
    graph.add_conditional_edges(
        "dedupe_contacts",
        routers.route_after_batch,
        {
            "finalise_success": "finalise_success",
            "fetch_pages": "fetch_pages",
            "agentic_probe": "agentic_probe",
            "finalise_empty_or_deep_probe": "finalise_empty_or_deep_probe",
        },
    )
    graph.add_conditional_edges(
        "agentic_probe",
        routers.route_after_agentic_probe,
        {
            "score_contacts": "score_contacts",
            "fetch_pages": "fetch_pages",
            "finalise_success": "finalise_success",
            "finalise_empty_or_deep_probe": "finalise_empty_or_deep_probe",
        },
    )
    graph.add_edge("finalise_success", END)
    graph.add_edge("finalise_empty_or_deep_probe", END)

    return graph.compile()
