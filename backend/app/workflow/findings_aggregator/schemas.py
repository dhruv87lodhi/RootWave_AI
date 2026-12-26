
from typing import Any, List

from pydantic import BaseModel, Field


class ConsolidatedHypothesis(BaseModel):
    hypothesis_id: str
    hypothesis: str
    reasoning: str

    supporting_evidence: List[Any] = Field(
        default_factory=list
    )

    contradicting_evidence: List[Any] = Field(
        default_factory=list
    )

    evidence_gaps: List[str] = Field(
        default_factory=list
    )

    source_task_ids: List[str] = Field(
        default_factory=list
    )


class CausalRelationship(BaseModel):
    cause: str
    event: str
    impact: str

    supporting_task_ids: List[str] = Field(
        default_factory=list
    )


class ConsolidatedRCAReport(BaseModel):
    incident_id: str

    investigation_summary: str

    consolidated_hypotheses: List[ConsolidatedHypothesis] = Field(
        default_factory=list
    )

    causal_relationships: List[CausalRelationship] = Field(
        default_factory=list
    )

    common_findings: List[str] = Field(
        default_factory=list
    )

    conflicting_findings: List[str] = Field(
        default_factory=list
    )

    common_evidence_gaps: List[str] = Field(
        default_factory=list
    )

    unresolved_questions: List[str] = Field(
        default_factory=list
    )

    total_tasks: int

    completed_tasks: int

    failed_tasks: int

    evidence_references: List[str] = Field(
        default_factory=list
    )
