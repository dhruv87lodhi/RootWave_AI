"""Partial Contradiction Agent LangGraph subgraph (Nodes 1 and 2 only).

Nodes 3-5 are owned separately and will be attached downstream of
`retrieve_counter_evidence`.
"""

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph

from .nodes import (
    QUERY_FAILURE_PREFIX,
    STATUS_FAILED,
    generate_test_questions,
    retrieve_counter_evidence,
)
from .state import ContradictionAgentState


def _route_after_test_questions(state: ContradictionAgentState) -> str:
    if state.get("status") == STATUS_FAILED or not state.get("test_questions"):
        return END
    return "retrieve_counter_evidence"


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
    """Build and compile the Contradiction Agent subgraph for Nodes 1 and 2."""
    graph = StateGraph(ContradictionAgentState)

    graph.add_node("generate_test_questions", generate_test_questions)
    graph.add_node("retrieve_counter_evidence", retrieve_counter_evidence)

    graph.set_entry_point("generate_test_questions")
    graph.add_conditional_edges(
        "generate_test_questions",
        _route_after_test_questions,
        {
            "retrieve_counter_evidence": "retrieve_counter_evidence",
            END: END,
        },
    )
    graph.add_edge("retrieve_counter_evidence", END)

    return graph.compile()


def run_contradiction_agent_nodes(
    incident_id: str,
    incident_window: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute Nodes 1 and 2 of the Contradiction Agent for a single incident."""
    subgraph = build_contradiction_agent_subgraph()
    initial_state: ContradictionAgentState = {
        "incident_id": incident_id,
        "incident_window": incident_window,
        "errors": [],
        "api_limit_warnings": [],
    }
    return subgraph.invoke(initial_state)
