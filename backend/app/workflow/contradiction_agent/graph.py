"""5-step Contradiction & Hypothesis Ranking LangGraph subgraph (Nodes 1-5)."""

from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph

from .nodes import (
    QUERY_FAILURE_PREFIX,
    STATUS_FAILED,
    evaluate_hypotheses,
    generate_test_questions,
    rank_hypotheses,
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


def _route_after_validation(state: ContradictionAgentState) -> str:
    if state.get("status") == STATUS_FAILED or not state.get("validation_results"):
        return END
    return "evaluate_hypotheses"


def _route_after_evaluation(state: ContradictionAgentState) -> str:
    if state.get("status") == STATUS_FAILED or not state.get("evaluations"):
        return END
    return "rank_hypotheses"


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
    """Build and compile the full 5-node Contradiction Agent subgraph."""
    graph = StateGraph(ContradictionAgentState)

    graph.add_node("generate_test_questions", generate_test_questions)
    graph.add_node("retrieve_counter_evidence", retrieve_counter_evidence)
    graph.add_node("validate_ids_and_timestamps", validate_ids_and_timestamps)
    graph.add_node("evaluate_hypotheses", evaluate_hypotheses)
    graph.add_node("rank_hypotheses", rank_hypotheses)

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
    graph.add_conditional_edges(
        "validate_ids_and_timestamps",
        _route_after_validation,
        {
            "evaluate_hypotheses": "evaluate_hypotheses",
            END: END,
        },
    )
    graph.add_conditional_edges(
        "evaluate_hypotheses",
        _route_after_evaluation,
        {
            "rank_hypotheses": "rank_hypotheses",
            END: END,
        },
    )
    graph.add_edge("rank_hypotheses", END)

    return graph.compile()


def run_contradiction_agent_nodes(
    incident_id: str,
    incident_window: Optional[Dict[str, Optional[str]]] = None,
) -> Dict[str, Any]:
    """Execute all 5 nodes of the Contradiction & Hypothesis Ranking Agent."""
    subgraph = build_contradiction_agent_subgraph()
    initial_state: ContradictionAgentState = {
        "incident_id": incident_id,
        "incident_window": incident_window or {},
        "errors": [],
        "api_limit_warnings": [],
    }
    return subgraph.invoke(initial_state)
