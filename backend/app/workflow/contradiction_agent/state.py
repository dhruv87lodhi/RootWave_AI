"""State definition for the 5-step Contradiction & Hypothesis Ranking subgraph."""

from typing import Any, Dict, List, Optional, TypedDict


class ContradictionAgentState(TypedDict, total=False):
    """State carried across the 5 nodes of the Contradiction Agent subgraph.

    Nodes 1-3:
    - generate_test_questions: loads `consolidated_hypotheses` from PostgreSQL
      and generates falsification `test_questions`, `search_queries`, and
      `required_claims` per hypothesis.
    - retrieve_counter_evidence: queries Shared RAG using `test_questions` and
      `search_queries`, populating `retrieved_chunks` (keyed by `hypothesis_id`)
      and `retrieved_evidence_ids`.
    - validate_ids_and_timestamps: verifies cited evidence IDs exist and checks
      cause-before-incident timing, populating `validation_results`.

    Nodes 4-5:
    - evaluate_hypotheses: evaluates each hypothesis against retrieved counter-
      evidence and Node 3 validation results via Groq LLM + strict ID grounding,
      populating `evaluations`.
    - rank_hypotheses: applies deterministic Python weighted scoring (R, T, C,
      S, D breakdown) to produce `ranked_hypotheses` and the Top 3 shortlist
      `top_hypotheses`, and sets final `status` ("COMPLETED" | "FAILED").
    """

    # 1. Input from Main Graph
    incident_id: str
    incident_window: Dict[str, Optional[str]]  # {"started_at": ISO, "ended_at": ISO}

    # 2. Node 1: generate_test_questions (DB load + LLM 1)
    hypotheses: List[Dict[str, Any]]
    test_questions: List[Dict[str, Any]]

    # 3. Node 2: retrieve_counter_evidence (Local RAG, keyed by hypothesis_id)
    retrieved_chunks: Dict[str, List[Dict[str, Any]]]
    retrieved_evidence_ids: List[str]

    # 4. Node 3: validate_ids_and_timestamps (Python + DB, keyed by hypothesis_id)
    validation_results: Dict[str, Dict[str, Any]]

    # 5. Node 4: evaluate_hypotheses (LLM 2 + ID grounding)
    evaluations: List[Dict[str, Any]]

    # 6. Node 5: rank_hypotheses (Python weighted scoring -> Top 3)
    ranked_hypotheses: List[Dict[str, Any]]
    top_hypotheses: List[Dict[str, Any]]

    # 7. Subgraph Status & Warnings
    status: str  # "COMPLETED" | "FAILED"
    errors: List[str]
    api_limit_warnings: List[str]
