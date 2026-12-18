from typing import Annotated, Any, Dict, List, Optional, TypedDict


RESET_SENTINEL: Dict[str, bool] = {"__reset__": True}


def _resettable_list_reducer(
    existing: Optional[List[Any]],
    update: Any,
) -> List[Any]:
    """Append items within a single run, or reset when RESET_SENTINEL leads the update."""
    if update is None:
        return list(existing or [])
    if isinstance(update, list):
        if update and update[0] == RESET_SENTINEL:
            return list(update[1:])
        return list(existing or []) + update
    return list(existing or []) + [update]


class InvestigationState(TypedDict, total=False):
    # Sprint 1 & Context Window
    run_id: Optional[str]
    incident_id: str
    incident: dict
    evidences: list[dict]
    chunks_count: int
    status: str
    errors: list[str]
    completed_at: Optional[str]
    context_summary: Optional[Dict[str, Any]]

    # Orchestrator & Batch Dispatch
    orchestrator_plan: Optional[Dict[str, Any]]
    orchestration_status: Optional[str]
    orchestration_error: Optional[str]
    pending_tasks: List[Dict[str, Any]]
    running_tasks: List[Dict[str, Any]]
    completed_tasks: List[Dict[str, Any]]
    failed_tasks: List[Dict[str, Any]]
    hypothesis_findings: Annotated[List[Dict[str, Any]], _resettable_list_reducer]
    current_batch: int
    remaining_token_budget: int
    aggregation_status: Optional[str]
    aggregation_error: Optional[str]
    api_limit_warnings: Annotated[List[Any], _resettable_list_reducer]
