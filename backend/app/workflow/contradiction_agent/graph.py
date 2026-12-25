"""Partial Contradiction Agent LangGraph subgraph (Nodes 1, 2, and 3).

Nodes 4-5 are owned separately and will be attached downstream of
`validate_ids_and_timestamps`.
"""

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph

from .nodes import (
    QUERY_FAILURE_PREFIX,
    STATUS_FAILED,
    generate_test_questions,
    retrieve_counter_evidence,
    validate_ids_and_timestamps,
)
from .state import ContradictionAgentState


def _route_after_test_questions(state: ContradictionAgentState) -> str:
    if state.get("status") == STATUS_FAILED or not state.get("test_questions"):
        return END
    return "retrieve_counter_evidence"


def _route_after_retrieve_evidence(state: ContradictionAgentState) -> str:
    if state.get("status") == STATUS_FAILED:
        return END
    return "validate_ids_and_timestamps"


def _classify_retrieval_outcome(state: ContradictionAgentState) -> str:
    """Distinguish 'success', 'partial', and 'failed' without changing state schema.

    Uses only existing `ContradictionAgentState` fields (`status`, `errors`) so
    downstream routing does not require uncoordinated status values or extra fields.
    """
    if state.get("status") == STATUS_FAILED:
        return "failed"
    errors = state.get("errors") or []
    if any(str(err).startswith(QUERY_FAILURE_PREFIX) for err in errors):
        return "partial"
    return "success"


def build_contradiction_agent_subgraph():
    """Build and compile the Contradiction Agent subgraph for Nodes 1, 2, and 3."""
    graph = StateGraph(ContradictionAgentState)

    graph.add_node("generate_test_questions", generate_test_questions)
    graph.add_node("retrieve_counter_evidence", retrieve_counter_evidence)
    graph.add_node("validate_ids_and_timestamps", validate_ids_and_timestamps)

    graph.set_entry_point("generate_test_questions")
    graph.add_conditional_edges(
        "generate_test_questions",
        _route_after_test_questions,
        {
            "retrieve_counter_evidence": "retrieve_counter_evidence",
            END: END,
        },
    )
    graph.add_conditional_edges(
        "retrieve_counter_evidence",
        _route_after_retrieve_evidence,
        {
            "validate_ids_and_timestamps": "validate_ids_and_timestamps",
            END: END,
        },
    )
    graph.add_edge("validate_ids_and_timestamps", END)

    return graph.compile()


def run_contradiction_agent_nodes(
    incident_id: str,
    incident_window: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute Nodes 1, 2, and 3 of the Contradiction Agent for a single incident."""
    subgraph = build_contradiction_agent_subgraph()
    initial_state: ContradictionAgentState = {
        "incident_id": incident_id,
        "incident_window": incident_window,
        "errors": [],
        "api_limit_warnings": [],
    }
    return subgraph.invoke(initial_state)
