"""5-step nodes for the reusable Hypothesis Agent worker subgraph.

1. task_receiver        - Validate incoming task & incident_context, normalize RAG scope.
2. context_receiver     - Query Shared RAG (`search_chunks`) and build retrieved context.
3. hypothesis_generator - Call Groq LLM (`call_groq_json`) to propose a grounded hypothesis.
4. evidence_mapper      - Map supporting/contradicting evidence IDs to chunks & score confidence.
5. post_check           - Validate finding completeness, IDs, and confidence bounds.
"""

import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
from uuid import UUID

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from app.db.database import SessionLocal
from app.services.groq_client import (
    GroqClientError,
    call_groq_json,
    clean_api_key,
    reload_env_if_changed,
)
from app.services.rag_retriever import search_chunks

from .prompts import build_hypothesis_prompt
from .state import HypothesisAgentState

BACKEND_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = BACKEND_DIR / ".env"
load_dotenv(dotenv_path=ENV_FILE, override=True)


def _resolve_hypothesis_api_keys(task_id: str) -> List[str]:
    """Build an ordered list of Groq API keys rotated by task index.

    Supports GROQ_API_KEY1, GROQ_API_KEY2, GROQ_API_KEY3 (plus optional
    HYPOTHESIS_GROQ_API_KEY) so up to 3 parallel Hypothesis Agents each use
    an independent key, with GROQ_API_KEY as fallback.
    """
    reload_env_if_changed()
    dedicated = [
        clean_api_key(os.getenv(name, ""))
        for name in ("GROQ_API_KEY1", "GROQ_API_KEY2", "GROQ_API_KEY3", "HYPOTHESIS_GROQ_API_KEY")
    ]
    pool = []
    for key in dedicated:
        if key and key not in pool:
            pool.append(key)

    if pool:
        match = re.search(r"(\d+)$", task_id or "")
        start_idx = (int(match.group(1)) - 1) % len(pool) if match else 0
        rotated = pool[start_idx:] + pool[:start_idx]
    else:
        rotated = []

    primary = clean_api_key(os.getenv("GROQ_API_KEY", ""))
    if primary and primary not in rotated:
        rotated.append(primary)
    return rotated

_ISO_TS_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?"
)

_TELEMETRY_TO_REP_TYPE: Dict[str, str] = {
    "application_log": "log_cluster",
    "application_logs": "log_cluster",
    "log": "log_cluster",
    "logs": "log_cluster",
    "kubernetes_events": "log_cluster",
    "kubernetes_logs": "log_cluster",
    "log_cluster": "log_cluster",
    "metric": "metric_anomaly",
    "metrics": "metric_anomaly",
    "prometheus": "metric_anomaly",
    "datadog": "metric_anomaly",
    "metric_anomaly": "metric_anomaly",
    "ticket": "jira_summary",
    "tickets": "jira_summary",
    "jira": "jira_summary",
    "jira_summary": "jira_summary",
    "slack": "slack_summary",
    "slack_message": "slack_summary",
    "slack_messages": "slack_summary",
    "slack_summary": "slack_summary",
    "deployment": "deployment_event",
    "deployment_log": "deployment_event",
    "deployment_event": "deployment_event",
    "github_pr": "unprocessed_evidence",
    "advisory": "unprocessed_evidence",
    "unprocessed_evidence": "unprocessed_evidence",
}


def _parse_time_window(time_window: Any) -> Optional[Dict[str, str]]:
    if isinstance(time_window, dict):
        start = time_window.get("from") or time_window.get("start")
        end = time_window.get("to") or time_window.get("end")
        if start or end:
            res: Dict[str, str] = {}
            if start:
                res["from"] = str(start).strip()
            if end:
                res["to"] = str(end).strip()
            return res
        return None

    if not isinstance(time_window, str) or not time_window.strip():
        return None

    matches = _ISO_TS_PATTERN.findall(time_window)
    if len(matches) >= 2:
        return {"from": matches[0], "to": matches[1]}
    if len(matches) == 1:
        return {"from": matches[0]}
    return None


def _map_telemetry_types(telemetry_types: Any) -> List[str]:
    if not isinstance(telemetry_types, list):
        return []
    mapped: List[str] = []
    seen = set()
    for raw in telemetry_types:
        key = str(raw or "").strip().lower()
        if not key:
            continue
        rep = _TELEMETRY_TO_REP_TYPE.get(key)
        if rep and rep not in seen:
            seen.add(rep)
            mapped.append(rep)
    return mapped


# ---------------------------------------------------------------------------
# NODE 1: TASK RECEIVER
# ---------------------------------------------------------------------------


def task_receiver(state: HypothesisAgentState) -> Dict[str, Any]:
    """Receive and validate task and incident context from the dispatcher."""
    task = state.get("task")
    if not isinstance(task, dict):
        raise ValueError("Task is missing or invalid.")

    agent_role = task.get("agent_role")
    task_details = task.get("task")
    raw_scope = task.get("investigation_scope")
    investigation_scope = {} if raw_scope is None else raw_scope

    if not isinstance(agent_role, dict):
        raise ValueError("Agent role is missing or invalid.")

    if not isinstance(task_details, dict):
        raise ValueError("Task details are missing or invalid.")

    if not isinstance(investigation_scope, dict):
        raise ValueError("Investigation scope is invalid.")

    task_id = task.get("task_id")
    role_name = agent_role.get("role_name")
    task_title = task_details.get("title")

    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("Task ID is missing or invalid.")

    if not isinstance(role_name, str) or not role_name.strip():
        raise ValueError("Role name is missing or invalid.")

    if not isinstance(task_title, str) or not task_title.strip():
        raise ValueError("Task title is missing or invalid.")

    incident_context = state.get("incident_context")
    if incident_context is not None and not isinstance(incident_context, dict):
        raise ValueError("Incident context must be a dictionary.")

    incident_id = (
        (incident_context or {}).get("incident_id")
        or state.get("incident_id")
        or ""
    )
    if not isinstance(incident_id, str) or not incident_id.strip():
        raise ValueError("Incident ID is missing or invalid.")

    services = [
        str(s).strip()
        for s in (investigation_scope.get("services") or [])
        if str(s).strip()
    ]
    focus_areas = [
        str(f).strip()
        for f in (investigation_scope.get("focus_areas") or [])
        if str(f).strip()
    ]
    telemetry_types = [
        str(t).strip()
        for t in (investigation_scope.get("telemetry_types") or [])
        if str(t).strip()
    ]

    rag_filters: Dict[str, Any] = {
        "services": services,
        "telemetry_types": telemetry_types,
        "representation_types": _map_telemetry_types(telemetry_types),
        "time_window": str(investigation_scope.get("time_window") or "").strip(),
        "time_range": _parse_time_window(investigation_scope.get("time_window")),
        "focus_areas": focus_areas,
    }

    return {
        "incident_id": incident_id.strip(),
        "task_id": task_id.strip(),
        "role_name": role_name.strip(),
        "task_title": task_title.strip(),
        "rag_filters": rag_filters,
    }


# ---------------------------------------------------------------------------
# NODE 2: CONTEXT RECEIVER (Shared RAG Retrieval)
# ---------------------------------------------------------------------------


def _build_rag_queries(
    task: Dict[str, Any],
    incident_context: Dict[str, Any],
    rag_filters: Dict[str, Any],
) -> List[str]:
    task_details = task.get("task") or {}
    focus_areas = rag_filters.get("focus_areas") or []

    candidates = [
        str(task_details.get("investigation_question") or "").strip(),
        str(task_details.get("objective") or "").strip(),
        " ".join(
            part
            for part in [
                str(task_details.get("title") or "").strip(),
                " ".join(str(f).strip() for f in focus_areas if str(f).strip()),
            ]
            if part
        ).strip(),
        str(incident_context.get("title") or "").strip(),
    ]

    queries: List[str] = []
    seen = set()
    for q in candidates:
        if q and q not in seen:
            seen.add(q)
            queries.append(q)
    return queries


def _build_search_filters(rag_filters: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    filters: Dict[str, Any] = {}
    if rag_filters.get("services"):
        filters["services"] = rag_filters["services"]
    if rag_filters.get("representation_types"):
        filters["representation_types"] = rag_filters["representation_types"]
    if isinstance(rag_filters.get("time_range"), dict) and rag_filters["time_range"]:
        filters["time_range"] = rag_filters["time_range"]
    return filters or None


def context_receiver(state: HypothesisAgentState) -> Dict[str, Any]:
    """Retrieve relevant evidence chunks from Shared RAG and build worker context."""
    task = state.get("task")
    incident_context = state.get("incident_context") or {}
    rag_filters = state.get("rag_filters") or {}

    if not isinstance(task, dict):
        raise ValueError("Task must be a dictionary.")
    if not isinstance(incident_context, dict):
        raise ValueError("Incident context must be a dictionary.")

    incident_id_raw = str(
        state.get("incident_id") or incident_context.get("incident_id") or ""
    ).strip()
    if not incident_id_raw:
        raise ValueError("Incident ID is required for RAG retrieval.")

    try:
        incident_uuid = UUID(incident_id_raw)
    except ValueError as exc:
        raise ValueError(f"Invalid incident_id UUID: '{incident_id_raw}'") from exc

    rag_queries = _build_rag_queries(task, incident_context, rag_filters)
    if not rag_queries:
        raise ValueError("No RAG queries could be constructed from the assigned task.")

    search_filters = _build_search_filters(rag_filters)
    chunks_by_id: Dict[str, Dict[str, Any]] = {}

    db = SessionLocal()
    try:
        for query in rag_queries[:4]:
            hits = search_chunks(
                db=db,
                incident_id=incident_uuid,
                query=query,
                filters=search_filters,
                top_k=8,
            )
            for hit in hits:
                cid = str(hit.get("chunk_id") or "")
                existing = chunks_by_id.get(cid)
                if not existing or float(hit.get("similarity_score", 0.0)) > float(
                    existing.get("similarity_score", 0.0)
                ):
                    chunks_by_id[cid] = hit

        # Fallback to unfiltered semantic search if strict scope filters matched nothing.
        if not chunks_by_id and search_filters is not None:
            for query in rag_queries[:3]:
                hits = search_chunks(
                    db=db,
                    incident_id=incident_uuid,
                    query=query,
                    filters=None,
                    top_k=8,
                )
                for hit in hits:
                    cid = str(hit.get("chunk_id") or "")
                    existing = chunks_by_id.get(cid)
                    if not existing or float(hit.get("similarity_score", 0.0)) > float(
                        existing.get("similarity_score", 0.0)
                    ):
                        chunks_by_id[cid] = hit
    finally:
        db.close()

    if not chunks_by_id:
        raise ValueError(
            f"No retrieved evidence chunks available for incident '{incident_id_raw}'."
        )

    ranked_chunks = sorted(
        chunks_by_id.values(),
        key=lambda c: float(c.get("similarity_score", 0.0)),
        reverse=True,
    )[:12]

    retrieved_evidence_ids: List[str] = []
    seen_evidence_ids = set()
    for chunk in ranked_chunks:
        source_ids = chunk.get("source_evidence_ids") or []
        if not source_ids and chunk.get("chunk_id"):
            source_ids = [str(chunk["chunk_id"])]
            chunk["source_evidence_ids"] = source_ids

        for ev_id in source_ids:
            ev_str = str(ev_id).strip()
            if ev_str and ev_str not in seen_evidence_ids:
                seen_evidence_ids.add(ev_str)
                retrieved_evidence_ids.append(ev_str)

    return {
        "rag_queries": rag_queries,
        "retrieved_chunks": ranked_chunks,
        "retrieved_evidence_ids": retrieved_evidence_ids,
    }


# ---------------------------------------------------------------------------
# NODE 3: HYPOTHESIS GENERATOR
# ---------------------------------------------------------------------------


def _edit_distance_is_one(a: str, b: str) -> bool:
    """Return True iff strings a and b differ by exactly one insert/delete/replace."""
    la, lb = len(a), len(b)
    if abs(la - lb) > 1 or a == b:
        return False
    if la == lb:
        return sum(1 for ca, cb in zip(a, b) if ca != cb) == 1
    shorter, longer = (a, b) if la < lb else (b, a)
    i = j = diffs = 0
    while i < len(shorter) and j < len(longer):
        if shorter[i] != longer[j]:
            diffs += 1
            if diffs > 1:
                return False
            j += 1
        else:
            i += 1
            j += 1
    return True


def _reconcile_evidence_id(raw_id: str, available_ids: List[str]) -> Optional[str]:
    """Match exact IDs, or uniquely recover a >=24-char UUID with a 1-char LLM copy slip."""
    candidate = str(raw_id or "").strip()
    if not candidate:
        return None
    if candidate in available_ids:
        return candidate

    lower_map = {eid.lower(): eid for eid in available_ids}
    if candidate.lower() in lower_map:
        return lower_map[candidate.lower()]

    # Only attempt fuzzy/prefix recovery on UUID-length strings so short fake IDs still fail.
    if len(candidate) < 24:
        return None

    cand_lower = candidate.lower()
    prefix_matches = [eid for eid in available_ids if eid.lower().startswith(cand_lower)]
    if len(prefix_matches) == 1:
        return prefix_matches[0]

    if len(candidate) >= 32:
        near_matches = [
            eid for eid in available_ids if _edit_distance_is_one(cand_lower, eid.lower())
        ]
        if len(near_matches) == 1:
            return near_matches[0]

    return None


def _reconcile_evidence_list(
    raw_ids: List[str], available_ids: List[str]
) -> tuple[List[str], List[str]]:
    """Resolve evidence IDs against available_ids, returning (resolved, unresolved)."""
    resolved: List[str] = []
    unresolved: List[str] = []
    seen = set()
    for raw_id in raw_ids:
        matched = _reconcile_evidence_id(raw_id, available_ids)
        if matched is None:
            unresolved.append(raw_id)
        elif matched not in seen:
            seen.add(matched)
            resolved.append(matched)
    return resolved, unresolved


class HypothesisOutput(BaseModel):
    task_id: str = Field(..., min_length=1)
    hypothesis: str = Field(..., min_length=1)
    reasoning: str = Field(..., min_length=1)
    supporting_evidence: List[str] = Field(default_factory=list)
    contradicting_evidence: List[str] = Field(default_factory=list)
    evidence_gaps: List[str] = Field(default_factory=list)


def hypothesis_generator(state: HypothesisAgentState) -> Dict[str, Any]:
    """Generate a single evidence-grounded root cause hypothesis via Groq LLM."""
    task = state.get("task")
    incident_context = state.get("incident_context")
    retrieved_chunks = state.get("retrieved_chunks", [])
    retrieved_evidence_ids = state.get("retrieved_evidence_ids", [])
    task_id = state.get("task_id")

    if not isinstance(task, dict):
        raise ValueError("Task must be a dictionary.")

    if not isinstance(incident_context, dict):
        raise ValueError("Incident context must be a dictionary.")

    if not isinstance(retrieved_chunks, list):
        raise ValueError("Retrieved chunks must be a list.")

    if not isinstance(retrieved_evidence_ids, list):
        raise ValueError("Retrieved evidence IDs must be a list.")

    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError("Valid task_id is required.")

    if not retrieved_chunks:
        raise ValueError("No retrieved evidence chunks available.")

    if not all(
        isinstance(evidence_id, str) and evidence_id.strip()
        for evidence_id in retrieved_evidence_ids
    ):
        raise ValueError("Retrieved evidence IDs must contain valid strings.")

    model_override = (
        os.getenv("HYPOTHESIS_GROQ_MODEL", "").strip()
        or os.getenv("GROQ_MODEL", "").strip()
        or None
    )

    prompt = build_hypothesis_prompt(
        task=task,
        incident_context=incident_context,
        retrieved_chunks=retrieved_chunks,
        retrieved_evidence_ids=retrieved_evidence_ids,
        task_id=task_id,
    )

    system_prompt = (
        "You are an expert SRE performing evidence-based root cause analysis. "
        "Return valid JSON only. Copy task_id exactly from EXPECTED TASK ID. "
        "Never substitute incident_id for task_id."
    )

    candidate_keys = _resolve_hypothesis_api_keys(task_id)
    response_data = None
    last_exc: Optional[GroqClientError] = None

    if candidate_keys:
        for idx, api_key in enumerate(candidate_keys):
            try:
                response_data = call_groq_json(
                    system_prompt=system_prompt,
                    user_prompt=prompt,
                    temperature=0.0,
                    model_override=model_override,
                    api_key_override=api_key,
                )
                break
            except GroqClientError as exc:
                last_exc = exc
                err_str = str(exc)
                # Retry on next key in pool if this key hit rate limits (429) or auth failure (401)
                if ("429" in err_str or "401" in err_str) and idx < len(candidate_keys) - 1:
                    continue
                raise ValueError(f"Hypothesis LLM call failed: {exc}") from exc
    else:
        try:
            response_data = call_groq_json(
                system_prompt=system_prompt,
                user_prompt=prompt,
                temperature=0.0,
                model_override=model_override,
            )
        except GroqClientError as exc:
            raise ValueError(f"Hypothesis LLM call failed: {exc}") from exc

    if response_data is None:
        raise ValueError(f"Hypothesis LLM call failed: {last_exc}")

    cleaned_response = dict(response_data)
    cleaned_response.pop("_usage", None)
    result = HypothesisOutput.model_validate(cleaned_response)

    if result.task_id != task_id:
        raise ValueError(
            f"Task ID mismatch. Expected {task_id}, received {result.task_id}."
        )

    resolved_supporting, bad_supporting = _reconcile_evidence_list(
        result.supporting_evidence, retrieved_evidence_ids
    )
    resolved_contradicting, bad_contradicting = _reconcile_evidence_list(
        result.contradicting_evidence, retrieved_evidence_ids
    )

    invalid_ids = set(bad_supporting) | set(bad_contradicting)
    if invalid_ids:
        raise ValueError(f"LLM generated invalid evidence IDs: {invalid_ids}")

    result.supporting_evidence = resolved_supporting
    result.contradicting_evidence = resolved_contradicting

    overlapping_ids = set(resolved_supporting) & set(resolved_contradicting)
    if overlapping_ids:
        raise ValueError(
            f"Evidence IDs cannot be both supporting and contradicting: {overlapping_ids}"
        )

    return {
        "candidate_hypotheses": [result.model_dump()],
    }


# ---------------------------------------------------------------------------
# NODE 4: EVIDENCE MAPPER
# ---------------------------------------------------------------------------


def evidence_mapper(state: HypothesisAgentState) -> Dict[str, Any]:
    """Map evidence IDs to retrieved chunk payloads and score preliminary confidence."""
    candidate_hypotheses = state.get("candidate_hypotheses", [])
    retrieved_chunks = state.get("retrieved_chunks", [])
    retrieved_evidence_ids = state.get("retrieved_evidence_ids", [])

    if not isinstance(candidate_hypotheses, list) or not candidate_hypotheses:
        raise ValueError("No candidate hypotheses available.")

    if not isinstance(retrieved_chunks, list) or not retrieved_chunks:
        raise ValueError("No retrieved evidence chunks available.")

    if not isinstance(retrieved_evidence_ids, list):
        raise ValueError("Retrieved evidence IDs must be a list.")

    hypothesis = candidate_hypotheses[0]
    if not isinstance(hypothesis, dict):
        raise ValueError("Invalid hypothesis structure.")

    supporting_ids = hypothesis.get("supporting_evidence") or []
    contradicting_ids = hypothesis.get("contradicting_evidence") or []
    evidence_gaps = hypothesis.get("evidence_gaps") or []

    evidence_lookup: Dict[str, List[Dict[str, Any]]] = {}
    for chunk in retrieved_chunks:
        if not isinstance(chunk, dict):
            raise ValueError("Invalid retrieved evidence chunk.")

        source_ids = chunk.get("source_evidence_ids", [])
        if not isinstance(source_ids, list):
            raise ValueError("Source evidence IDs must be a list.")

        for evidence_id in source_ids:
            evidence_lookup.setdefault(evidence_id, []).append(
                {
                    "evidence_id": evidence_id,
                    "chunk_id": chunk.get("chunk_id"),
                    "content": chunk.get("content"),
                    "representation_type": chunk.get("representation_type"),
                    "evidence_type": chunk.get("evidence_type"),
                    "service": chunk.get("service"),
                    "time_range": chunk.get("time_range"),
                    "similarity_score": chunk.get("similarity_score"),
                    "metadata": chunk.get("metadata", {}),
                }
            )

    supporting_evidence: List[Dict[str, Any]] = []
    for evidence_id in supporting_ids:
        matched_chunks = evidence_lookup.get(evidence_id, [])
        if not matched_chunks:
            raise ValueError(f"Supporting evidence not found: {evidence_id}")
        supporting_evidence.extend(matched_chunks)

    contradicting_evidence: List[Dict[str, Any]] = []
    for evidence_id in contradicting_ids:
        matched_chunks = evidence_lookup.get(evidence_id, [])
        if not matched_chunks:
            raise ValueError(f"Contradicting evidence not found: {evidence_id}")
        contradicting_evidence.extend(matched_chunks)

    supporting_count = len(supporting_ids)
    contradicting_count = len(contradicting_ids)
    confidence = round(
        (supporting_count + 1) / (supporting_count + contradicting_count + 2),
        2,
    )

    hypothesis_text = hypothesis.get("hypothesis")
    mapped_finding: Dict[str, Any] = {
        "task_id": hypothesis.get("task_id"),
        "finding": hypothesis_text,
        "hypothesis": hypothesis_text,
        "reasoning": hypothesis.get("reasoning"),
        "supporting_evidence": supporting_evidence,
        "contradicting_evidence": contradicting_evidence,
        "evidence_gaps": evidence_gaps,
        "confidence": confidence,
    }

    if state.get("role_name"):
        mapped_finding["role_name"] = state.get("role_name")
    if state.get("task_title"):
        mapped_finding["task_title"] = state.get("task_title")
    if state.get("incident_id"):
        mapped_finding["incident_id"] = state.get("incident_id")

    return {"mapped_finding": mapped_finding}


# ---------------------------------------------------------------------------
# NODE 5: POST-CHECK & EXECUTION STATUS
# ---------------------------------------------------------------------------


def post_check(state: HypothesisAgentState) -> Dict[str, Any]:
    """Validate mapped finding fields, evidence references, and confidence bounds."""
    mapped_finding = state.get("mapped_finding", {})
    retrieved_evidence_ids = state.get("retrieved_evidence_ids", [])
    task_id = state.get("task_id")

    errors: List[str] = []

    if not isinstance(mapped_finding, dict) or not mapped_finding:
        errors.append("Mapped finding is missing or invalid.")
    else:
        if not mapped_finding.get("task_id"):
            errors.append("Task ID is missing.")

        if not str(mapped_finding.get("finding") or "").strip():
            errors.append("Finding is missing.")

        if mapped_finding.get("task_id") != task_id:
            errors.append("Task ID mismatch.")

        supporting = mapped_finding.get("supporting_evidence", [])
        contradicting = mapped_finding.get("contradicting_evidence", [])
        evidence_gaps = mapped_finding.get("evidence_gaps", [])

        if not isinstance(supporting, list):
            errors.append("Supporting evidence must be a list.")
            supporting = []

        if not isinstance(contradicting, list):
            errors.append("Contradicting evidence must be a list.")
            contradicting = []

        if not isinstance(evidence_gaps, list):
            errors.append("Evidence gaps must be a list.")

        supporting_ids = {
            item.get("evidence_id")
            for item in supporting
            if isinstance(item, dict)
        }
        contradicting_ids = {
            item.get("evidence_id")
            for item in contradicting
            if isinstance(item, dict)
        }

        if supporting_ids & contradicting_ids:
            errors.append("Same evidence cannot be both supporting and contradicting.")

        valid_evidence_ids = set(retrieved_evidence_ids)
        for evidence_id in supporting_ids | contradicting_ids:
            if evidence_id not in valid_evidence_ids:
                errors.append(f"Invalid evidence reference: {evidence_id}")

        confidence = mapped_finding.get("confidence")
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            errors.append("Confidence must be a numeric value.")
        elif not 0 <= confidence <= 1:
            errors.append("Confidence must be between 0 and 1.")

    post_check_passed = len(errors) == 0
    status = "completed" if post_check_passed else "failed"
    hypothesis_findings = [mapped_finding] if post_check_passed else []

    return {
        "post_check_passed": post_check_passed,
        "post_check_errors": errors,
        "status": status,
        "errors": errors,
        "hypothesis_findings": hypothesis_findings,
    }
