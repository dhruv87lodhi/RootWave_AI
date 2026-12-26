from langgraph.graph import END, StateGraph
from app.workflow.findings_aggregator import findings_aggregator
from app.workflow.nodes import (
    dispatch_tasks,
    generate_context_summary,
    hypothesis_agent_execution,
    mark_ready,
    merge_findings,
    orchestrate_tasks,
    prepare_investigation,
    receive_incident,
    route_batch_to_agents,
    validate_incident,
)
from app.workflow.state import InvestigationState


def build_investigation_graph(checkpointer=None):
    """Build and compile the investigation StateGraph.

    Parameters
    ----------
    checkpointer:
        An optional LangGraph checkpointer (e.g. ``PostgresSaver``) that
        enables persistent state snapshots.  When ``None`` the graph runs
        without persistence (in-memory only).
    """
    graph = StateGraph(InvestigationState)

    graph.add_node("receive_incident", receive_incident)
    graph.add_node("validate_incident", validate_incident)
    graph.add_node("prepare_investigation", prepare_investigation)
    graph.add_node("mark_ready", mark_ready)
    graph.add_node("generate_context_summary", generate_context_summary)
    graph.add_node("orchestrate_tasks", orchestrate_tasks)
    graph.add_node("dispatch_tasks", dispatch_tasks)
    graph.add_node("hypothesis_agent_execution", hypothesis_agent_execution)
    graph.add_node("merge_findings", merge_findings)
    graph.add_node("findings_aggregator", findings_aggregator)

    graph.set_entry_point("receive_incident")

    graph.add_conditional_edges(
        "receive_incident",
        lambda state: "validate_incident" if state.get("status") != "failed" else END,
        {"validate_incident": "validate_incident", END: END},
    )

    graph.add_conditional_edges(
        "validate_incident",
        lambda state: "prepare_investigation" if state.get("status") != "failed" else END,
        {"prepare_investigation": "prepare_investigation", END: END},
    )

    graph.add_conditional_edges(
        "prepare_investigation",
        lambda state: "mark_ready" if state.get("status") != "failed" else END,
        {"mark_ready": "mark_ready", END: END},
    )

    graph.add_conditional_edges(
        "mark_ready",
        lambda state: "generate_context_summary" if state.get("status") != "failed" else END,
        {"generate_context_summary": "generate_context_summary", END: END},
    )

    graph.add_conditional_edges(
        "generate_context_summary",
        lambda state: "orchestrate_tasks" if state.get("status") != "failed" else END,
        {"orchestrate_tasks": "orchestrate_tasks", END: END},
    )

    graph.add_conditional_edges(
        "orchestrate_tasks",
        lambda state: "dispatch_tasks" if state.get("pending_tasks") else END,
        {"dispatch_tasks": "dispatch_tasks", END: END},
    )

    graph.add_conditional_edges(
        "dispatch_tasks",
        route_batch_to_agents,
        ["hypothesis_agent_execution", END],
    )

    graph.add_edge("hypothesis_agent_execution", "merge_findings")

    graph.add_conditional_edges(
        "merge_findings",
        lambda state: "dispatch_tasks" if state.get("pending_tasks") else "findings_aggregator",
        {
            "dispatch_tasks": "dispatch_tasks",
            "findings_aggregator": "findings_aggregator",
        },
    )

    graph.add_edge("findings_aggregator", END)

    return graph.compile(checkpointer=checkpointer)
