"""Reusable 5-step Hypothesis Agent LangGraph worker subgraph."""

import logging
from typing import Any, Dict

from langgraph.graph import END, StateGraph

from .nodes import (
    context_receiver,
    evidence_mapper,
    hypothesis_generator,
    post_check,
    task_receiver,
)
from .state import HypothesisAgentState

logger = logging.getLogger(__name__)


def build_hypothesis_agent_subgraph():
    """Build and compile the 5-step Hypothesis Agent worker subgraph."""
    graph = StateGraph(HypothesisAgentState)

    graph.add_node("task_receiver", task_receiver)
    graph.add_node("context_receiver", context_receiver)
    graph.add_node("hypothesis_generator", hypothesis_generator)
    graph.add_node("evidence_mapper", evidence_mapper)
    graph.add_node("post_check", post_check)

    graph.set_entry_point("task_receiver")
    graph.add_edge("task_receiver", "context_receiver")
    graph.add_edge("context_receiver", "hypothesis_generator")
    graph.add_edge("hypothesis_generator", "evidence_mapper")
    graph.add_edge("evidence_mapper", "post_check")
    graph.add_edge("post_check", END)

    return graph.compile()


_HYPOTHESIS_SUBGRAPH = build_hypothesis_agent_subgraph()


def run_hypothesis_agent_task(
    incident_context: Dict[str, Any],
    task: Dict[str, Any],
) -> Dict[str, Any]:
    """Execute one assigned task via the Hypothesis Agent subgraph.

    Always returns `{"hypothesis_findings": [...]}` compatible with the parent
    `InvestigationState` `add` reducer and `merge_findings` status handling.
    """
    safe_incident = incident_context if isinstance(incident_context, dict) else {}
    safe_task = task if isinstance(task, dict) else {}
    role_info = safe_task.get("agent_role")
    task_info = safe_task.get("task")

    task_id = safe_task.get("task_id")
    role_name = (
        role_info.get("role_name")
        if isinstance(role_info, dict)
        else safe_task.get("role_name")
    )
    task_title = (
        task_info.get("title")
        if isinstance(task_info, dict)
        else safe_task.get("task_title")
    )
    incident_id = safe_incident.get("incident_id")

    try:
        result = _HYPOTHESIS_SUBGRAPH.invoke(
            {
                "incident_context": safe_incident,
                "task": safe_task,
            }
        )
    except Exception as exc:
        logger.warning("Hypothesis Agent subgraph failed for task %s: %s", task_id, exc)
        return {
            "hypothesis_findings": [
                {
                    "task_id": task_id,
                    "role_name": role_name,
                    "task_title": task_title,
                    "incident_id": incident_id,
                    "status": "FAILED",
                    "errors": [str(exc)],
                }
            ]
        }

    if result.get("post_check_passed") and result.get("hypothesis_findings"):
        finding = dict(result["hypothesis_findings"][0])
        finding.setdefault("task_id", task_id)
        finding.setdefault("role_name", role_name)
        finding.setdefault("task_title", task_title)
        finding.setdefault("incident_id", incident_id)
        finding["status"] = "COMPLETED"
        return {"hypothesis_findings": [finding]}

    errors = result.get("post_check_errors") or result.get("errors") or [
        "Hypothesis Agent post-check failed."
    ]
    return {
        "hypothesis_findings": [
            {
                "task_id": task_id,
                "role_name": role_name,
                "task_title": task_title,
                "incident_id": incident_id,
                "status": "FAILED",
                "errors": list(errors),
            }
        ]
    }
