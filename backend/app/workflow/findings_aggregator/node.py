
import json
import logging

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

        # 3. Prepare incident context.

        incident_context = state.get(
            "context_summary",
            {}
        )

        # 4. Invoke the dedicated Aggregator LLM.

        chain = aggregator_prompt | get_structured_aggregator_llm()

        report = chain.invoke({

            "incident_id": incident_id,

            "incident_context": json.dumps(
                incident_context,
                default=str
            ),

            "total_tasks": len(findings) + failed_count,

            "hypothesis_findings": json.dumps(
                findings,
                default=str
            )
        })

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
            "aggregation_status": "completed"
        }

    except Exception:

        logger.exception(
            "Findings Aggregator execution failed"
        )

        return {
            "aggregation_status": "failed"
        }
