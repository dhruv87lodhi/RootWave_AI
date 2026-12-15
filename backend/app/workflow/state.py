from operator import add
from typing import Annotated, Any, Dict, List, Optional, TypedDict


class InvestigationState(TypedDict, total=False):
    # Sprint 1 & Context Window
    incident_id: str
    incident: dict
    evidences: list[dict]
    chunks_count: int
    status: str
    errors: list[str]
    completed_at: str
    context_summary: Dict[str, Any]

    # Orchestrator & Batch Dispatch
    orchestrator_plan: Optional[Dict[str, Any]]
    orchestration_status: str
    orchestration_error: Optional[str]
    pending_tasks: List[Dict[str, Any]]
    running_tasks: List[Dict[str, Any]]
    completed_tasks: List[Dict[str, Any]]
    failed_tasks: List[Dict[str, Any]]
    hypothesis_findings: Annotated[List[Dict[str, Any]], add]
    current_batch: int
    remaining_token_budget: int
    aggregation_status: str
