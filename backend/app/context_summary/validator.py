"""Layer 3: Context Summary Validator & Guardrails.

Enforces deterministic metadata from Layer 1, repairs invalid `evidence_id`
references from Layer 2, injects worker constraints, and validates strictly
against `IncidentSummary`.
"""

from typing import Any, Dict, List, Set

from .schemas import IncidentSummary, InvestigationConstraints


def _sanitize_available_evidence(
    preprocessed: Dict[str, Any],
    llm_output: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Ensures every Layer 1 source is preserved in `available_evidence` with a summary."""
    llm_by_id = {
        entry.get("evidence_id"): entry
        for entry in llm_output.get("available_evidence", [])
        if isinstance(entry, dict) and entry.get("evidence_id")
    }

    sanitized: List[Dict[str, Any]] = []
    for inv in preprocessed.get("evidence_inventory", []):
        eid = inv["evidence_id"]
        llm_entry = llm_by_id.get(eid, {})
        summary = (
            llm_entry.get("summary")
            or f"Telemetry source '{inv['source_name']}' ({inv['type']}) for '{inv['service']}'."
        )
        sanitized.append({
            "evidence_id": eid,
            "source_name": inv["source_name"],
            "type": inv["type"],
            "service": inv["service"],
            "summary": str(summary),
        })
    return sanitized


def _sanitize_observations(
    raw_observations: Any,
    valid_eids: Set[str],
    default_eid: str,
) -> List[Dict[str, str]]:
    """Ensures every observation has text, a timestamp, and a valid `evidence_id`."""
    sanitized: List[Dict[str, str]] = []
    for obs in raw_observations or []:
        if not isinstance(obs, dict):
            continue
        text = str(obs.get("observation") or "").strip()
        if not text:
            continue
        eid = obs.get("evidence_id")
        sanitized.append({
            "timestamp": str(obs.get("timestamp") or "Unknown"),
            "observation": text,
            "evidence_id": eid if eid in valid_eids else default_eid,
        })
    return sanitized


def _sanitize_readiness_verdict(raw_verdict: Any, has_sources: bool = True) -> Dict[str, Any]:
    """Normalizes readiness status and guarantees BLOCKED never dispatches workers."""
    verdict = raw_verdict if isinstance(raw_verdict, dict) else {}
    status = str(verdict.get("status", "READY")).upper()
    if status not in ("READY", "PARTIALLY_READY", "BLOCKED"):
        status = "PARTIALLY_READY"

    can_dispatch = bool(verdict.get("can_dispatch_workers", status != "BLOCKED"))
    if status == "BLOCKED":
        can_dispatch = False
    elif status == "PARTIALLY_READY" and has_sources:
        # PARTIALLY_READY incidents still contain usable signals to dispatch workers.
        can_dispatch = True

    return {
        "status": status,
        "can_dispatch_workers": can_dispatch,
        "quality_warnings": [str(w) for w in verdict.get("quality_warnings", [])],
    }


def validate_and_enforce_guardrails(
    preprocessed: Dict[str, Any],
    llm_output: Dict[str, Any],
) -> Dict[str, Any]:
    """Assembles and validates the final IncidentSummary dictionary."""
    available_evidence = _sanitize_available_evidence(preprocessed, llm_output)
    valid_eids = {item["evidence_id"] for item in available_evidence}
    default_eid = available_evidence[0]["evidence_id"] if available_evidence else "EVID-001"

    final_dict = {
        "incident_context": {
            "incident_id": preprocessed["incident_id"],
            "title": preprocessed["title"],
            "severity": preprocessed["severity"],
            "affected_service": preprocessed["affected_service"],
            "reported_window": preprocessed["reported_window"],
            "clock_skew_notes": preprocessed["clock_skew_notes"],
        },
        "readiness_verdict": _sanitize_readiness_verdict(
            llm_output.get("readiness_verdict"),
            has_sources=bool(available_evidence),
        ),
        "evidence_overview": {
            "total_sources_available": preprocessed["total_sources"],
            "services_covered": preprocessed["services_covered"],
            "telemetry_types": preprocessed["telemetry_types"],
        },
        "available_evidence": available_evidence,
        "key_observations": _sanitize_observations(
            llm_output.get("key_observations"), valid_eids, default_eid
        ),
        "evidence_gaps": [str(g) for g in llm_output.get("evidence_gaps", [])],
        "investigation_constraints": InvestigationConstraints().model_dump(),
    }

    return IncidentSummary(**final_dict).model_dump()
