"""State definition for the Contradiction Agent LangGraph workflow."""

from typing import Any, Dict, List, Optional, TypedDict


class ContradictionAgentState(TypedDict, total=False):
    """Shared state across Contradiction Agent nodes.

    Nodes 1-3 (implemented here):
    - generate_test_questions: reads `incident_id` (and optional `incident_window`),
      loads `consolidated_hypotheses` from PostgreSQL, populates `hypotheses` and
      `test_questions`.
    - retrieve_counter_evidence: queries Shared RAG using `test_questions` and
      `search_queries`, populates `retrieved_chunks` (keyed by `hypothesis_id`)
      and `retrieved_evidence_ids` (unique original IDs from `source_evidence_ids`).
    - validate_ids_and_timestamps: verifies referenced evidence IDs exist and
      checks that supporting cause evidence precedes incident start time, populating
      `validation_results` (keyed by `hypothesis_id`).

    Shared fields reserved for Nodes 4-5:
    - `evaluations`, `ranked_hypotheses`, `top_hypotheses`.

    Status contract:
    - `status` is strictly `"COMPLETED"` (set only after the full Contradiction
      Agent workflow finishes) or `"FAILED"` (set on critical failure).
    - Nodes 1-3 must NOT set `"COMPLETED"` or introduce custom status strings.
    """

    # Inputs
    incident_id: str
    incident_window: Optional[Dict[str, Any]]

    # Node 1 outputs (generate_test_questions)
    hypotheses: List[Dict[str, Any]]
    test_questions: List[Dict[str, Any]]

    # Node 2 outputs (retrieve_counter_evidence)
    retrieved_chunks: Dict[str, List[Dict[str, Any]]]
    retrieved_evidence_ids: List[str]

    # Node 3 outputs (validate_ids_and_timestamps, keyed by hypothesis_id)
    validation_results: Dict[str, Dict[str, Any]]

    # Shared fields for downstream nodes (Nodes 4-5)
    evaluations: List[Dict[str, Any]]
    ranked_hypotheses: List[Dict[str, Any]]
    top_hypotheses: List[Dict[str, Any]]

    # Execution tracking
    status: str
    errors: List[str]
    api_limit_warnings: List[Any]
