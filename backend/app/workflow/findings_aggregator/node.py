
import json
import logging
import os

from app.services.groq_client import (
    clean_api_key,
    format_rate_limit_notice,
    is_rate_limit_error,
)
from app.workflow.state import InvestigationState

from .schemas import ConsolidatedRCAReport
from .prompts import aggregator_prompt
from .llm import get_structured_aggregator_llm
from .database import save_report


logger = logging.getLogger(__name__)


REQUIRED_FINDING_FIELDS = [
    "task_id",
    "hypothesis",
    "reasoning",
    "supporting_evidence",
    "contradicting_evidence",
    "evidence_gaps"
]


def collect_findings(findings: list) -> tuple[list, int]:

    unique_findings = {}
    failed_task_ids = set()

    for finding in findings:

        if not isinstance(finding, dict):
            raise ValueError("Finding must be a dictionary")

        task_id = finding.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("Invalid task_id")

        if finding.get("status") == "FAILED":
            failed_task_ids.add(task_id)
            continue

        missing_fields = [
            field
            for field in REQUIRED_FINDING_FIELDS
            if field not in finding
        ]

        if missing_fields:
            raise ValueError(
                f"Task {task_id} has missing "
                f"fields: {missing_fields}"
            )

        for field in (
            "supporting_evidence",
            "contradicting_evidence",
            "evidence_gaps"
        ):
            if not isinstance(finding[field], list):
                raise ValueError(
                    f"{field} must be a list for task {task_id}"
                )

        # Avoid processing duplicate worker results.
        unique_findings[task_id] = finding

    return list(unique_findings.values()), len(failed_task_ids)


def _compact_evidence_refs(
    items: list,
    seen_eids: set[str],
    snippet_chars: int = 120,
) -> list:
    """Keep evidence_id + concise snippet once globally; repeat references as plain IDs."""
    compact = []
    for item in items or []:
        if not isinstance(item, dict):
            compact.append(item)
            continue
        eid = str(item.get("evidence_id") or "")
        if eid and eid in seen_eids:
            compact.append(eid)
            continue
        if eid:
            seen_eids.add(eid)
        entry = {
            "evidence_id": eid,
            "service": item.get("service"),
            "type": item.get("representation_type") or item.get("evidence_type"),
        }
        if snippet_chars > 0:
            content = str(item.get("content") or "")
            if len(content) > snippet_chars:
                content = content[:snippet_chars] + "..."
            entry["content"] = content
        compact.append(entry)
    return compact


def _compact_findings_for_prompt(
    findings: list,
    snippet_chars: int = 120,
    max_reasoning_chars: int = 0,
) -> list:
    """Trim redundant chunk metadata so aggregator prompt stays well within Groq TPM limits."""
    seen_eids: set[str] = set()
    compact = []
    for f in findings:
        reasoning = f.get("reasoning")
        if max_reasoning_chars > 0 and isinstance(reasoning, str) and len(reasoning) > max_reasoning_chars:
            reasoning = reasoning[:max_reasoning_chars] + "..."
        compact.append(
            {
                "task_id": f.get("task_id"),
                "role_name": f.get("role_name"),
                "task_title": f.get("task_title"),
                "hypothesis": f.get("hypothesis"),
                "reasoning": reasoning,
                "confidence": f.get("confidence"),
                "supporting_evidence": _compact_evidence_refs(
                    f.get("supporting_evidence", []), seen_eids, snippet_chars=snippet_chars
                ),
                "contradicting_evidence": _compact_evidence_refs(
                    f.get("contradicting_evidence", []), seen_eids, snippet_chars=snippet_chars
                ),
                "evidence_gaps": f.get("evidence_gaps", []),
            }
        )
    return compact


def _compact_context_for_prompt(
    context_summary: dict,
    max_observations: int | None = None,
) -> dict:
    """Send incident_context and evidence_gaps rather than duplicating full raw overviews."""
    if not isinstance(context_summary, dict):
        return {}
    if "incident_context" in context_summary:
        out = {
            "incident_context": context_summary.get("incident_context", {}),
            "evidence_gaps": context_summary.get("evidence_gaps", []),
        }
        if max_observations is not None and isinstance(context_summary.get("key_observations"), list):
            out["key_observations"] = context_summary["key_observations"][:max_observations]
        return out
    return context_summary


def _build_budgeted_aggregator_inputs(
    context_summary: dict,
    findings: list,
    max_payload_chars: int = 12500,
) -> tuple[str, str]:
    """Serialize context and findings progressively so total prompt stays below Groq's 8000 TPM cap."""
    tiers = [
        (120, 0, None),
        (60, 600, 5),
        (0, 400, 3),
    ]
    ctx_json = "{}"
    findings_json = "[]"
    for snippet_chars, max_reasoning_chars, max_obs in tiers:
        incident_context = _compact_context_for_prompt(context_summary, max_observations=max_obs)
        compact_findings = _compact_findings_for_prompt(
            findings,
            snippet_chars=snippet_chars,
            max_reasoning_chars=max_reasoning_chars,
        )
        ctx_json = json.dumps(incident_context, separators=(",", ":"), default=str)
        findings_json = json.dumps(compact_findings, separators=(",", ":"), default=str)
        if len(ctx_json) + len(findings_json) <= max_payload_chars:
            return ctx_json, findings_json
    return ctx_json, findings_json


def _invoke_aggregator_with_budget(
    incident_id: str,
    total_tasks: int,
    context_summary: dict,
    findings: list,
) -> ConsolidatedRCAReport:
    """Invoke aggregator LLM with progressive payload budget fitting and 413/429 fallback."""
    ctx_json, findings_json = _build_budgeted_aggregator_inputs(context_summary, findings)

    def _run(llm_client, ctx_str: str, findings_str: str):
        chain = aggregator_prompt | llm_client
        return chain.invoke(
            {
                "incident_id": incident_id,
                "incident_context": ctx_str,
                "total_tasks": total_tasks,
                "hypothesis_findings": findings_str,
            }
        )

    try:
        return _run(get_structured_aggregator_llm(), ctx_json, findings_json)
    except Exception as exc:
        err_str = str(exc)
        if not is_rate_limit_error(err_str):
            raise

        agg_key = clean_api_key(os.getenv("AGGREGATOR_GROQ_API_KEY", ""))
        fallback_key = clean_api_key(os.getenv("GROQ_API_KEY", ""))
        use_fallback_key = bool(fallback_key and fallback_key != agg_key)
        is_payload_too_large = "413" in err_str or "too large" in err_str.lower()

        if not is_payload_too_large and not use_fallback_key:
            raise

        retry_ctx = json.dumps(
            _compact_context_for_prompt(context_summary, max_observations=3),
            separators=(",", ":"),
            default=str,
        )
        retry_findings = json.dumps(
            _compact_findings_for_prompt(
                findings, snippet_chars=0, max_reasoning_chars=320
            ),
            separators=(",", ":"),
            default=str,
        )
        llm_retry = (
            get_structured_aggregator_llm(api_key_override=fallback_key)
            if use_fallback_key
            else get_structured_aggregator_llm()
        )
        return _run(llm_retry, retry_ctx, retry_findings)


def findings_aggregator(
    state: InvestigationState
) -> dict:

    logger.info("Findings Aggregator started")

    try:

        # 1. Receive accumulated Hypothesis Agent findings.

        findings = state.get(
            "hypothesis_findings",
            []
        )

        if not findings:
            raise ValueError(
                "No Hypothesis Agent findings received"
            )

        # 2. Validate and deduplicate findings (separating failed tasks).

        findings, failed_count = collect_findings(findings)

        if not findings:
            raise ValueError("No completed Hypothesis Agent findings available to aggregate")

        incident_id = state.get("incident_id")

        if not incident_id:
            raise ValueError("Missing incident_id")

        # 3 & 4. Prepare budgeted inputs and invoke the dedicated Aggregator LLM.

        report = _invoke_aggregator_with_budget(
            incident_id=incident_id,
            total_tasks=len(findings) + failed_count,
            context_summary=state.get("context_summary", {}),
            findings=findings,
        )

        # 5. Validate structured output.

        report = ConsolidatedRCAReport.model_validate(report)

        report_data = report.model_dump()

        # Preserve authoritative metadata from the graph.

        report_data["incident_id"] = incident_id
        report_data["completed_tasks"] = len(findings)
        report_data["failed_tasks"] = failed_count
        report_data["total_tasks"] = len(findings) + failed_count

        # 6. Store the consolidated report in PostgreSQL.

        save_report(
            incident_id,
            report_data
        )

        logger.info(
            "Findings successfully consolidated for incident %s",
            incident_id
        )

        # 7. No report is added to InvestigationState.

        return {
            "aggregation_status": "completed",
            "aggregation_error": None,
        }

    except Exception as exc:

        logger.exception(
            "Findings Aggregator execution failed"
        )
        err_str = str(exc)
        out = {
            "aggregation_status": "failed",
            "aggregation_error": err_str,
        }
        if is_rate_limit_error(err_str):
            out["api_limit_warnings"] = [
                format_rate_limit_notice("Findings Aggregator", err_str)
            ]
        return out
