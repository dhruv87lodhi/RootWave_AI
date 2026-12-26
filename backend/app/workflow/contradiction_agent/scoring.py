"""Simple, self-contained helpers for Contradiction Agent Node 4 & Node 5.

- Node 4 helpers: validate LLM 2 evaluation JSON and remove hallucinated evidence IDs.
- Node 5 helpers: compute transparent R, T, C, S, D scores and sort hypotheses.
"""

from typing import Any, Dict, List, Literal, Set, Tuple
from pydantic import BaseModel, Field, ValidationError


TOP_HYPOTHESES_LIMIT = 3

SCORING_WEIGHTS: Dict[str, float] = {
    "R": 0.15,  # Reference & ID integrity
    "T": 0.20,  # Timeline validity (cause before incident start)
    "C": 0.30,  # Contradiction resistance
    "S": 0.25,  # Supporting strength & verified claims
    "D": 0.10,  # Evidence & task diversity
}


class HypothesisEvaluation(BaseModel):
    hypothesis_id: str = Field(..., min_length=1)
    verdict: Literal["SUPPORTED", "WEAKENED", "CONTRADICTED", "INCONCLUSIVE"]
    claims_verified: List[str] = Field(default_factory=list)
    claims_contradicted: List[str] = Field(default_factory=list)
    contradictions_found: List[str] = Field(default_factory=list)
    supporting_evidence_ids: List[str] = Field(default_factory=list)
    contradicting_evidence_ids: List[str] = Field(default_factory=list)
    strength_score: float = Field(..., ge=0.0, le=1.0)
    contradiction_score: float = Field(..., ge=0.0, le=1.0)
    summary: str = Field(..., min_length=1)


class EvaluationsResponse(BaseModel):
    evaluations: List[HypothesisEvaluation] = Field(..., min_length=1)


def _clamp(value: Any, default: float = 0.0) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def _clean_strings(values: Any) -> List[str]:
    if not isinstance(values, list):
        return []
    return [v.strip() for v in values if isinstance(v, str) and v.strip()]


def parse_evaluations(response_data: Dict[str, Any], expected_ids: List[str]) -> List[Dict[str, Any]]:
    """Validate LLM 2 JSON and ensure every expected hypothesis_id is returned once."""
    if not isinstance(response_data, dict):
        raise ValueError("Groq evaluation response must be a JSON object.")

    raw_items = response_data.get("evaluations")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("LLM evaluation response must contain a non-empty 'evaluations' list.")

    cleaned = []
    for item in raw_items:
        if not isinstance(item, dict):
            raise ValueError("Each evaluation entry must be a JSON object.")
        entry = dict(item)
        entry["hypothesis_id"] = str(entry.get("hypothesis_id") or "").strip()
        entry["verdict"] = str(entry.get("verdict") or "").strip().upper()
        entry["summary"] = str(entry.get("summary") or "").strip()
        for key in (
            "claims_verified",
            "claims_contradicted",
            "contradictions_found",
            "supporting_evidence_ids",
            "contradicting_evidence_ids",
        ):
            entry[key] = _clean_strings(entry.get(key))
        cleaned.append(entry)

    try:
        validated = EvaluationsResponse.model_validate({"evaluations": cleaned})
    except ValidationError as exc:
        raise ValueError(f"LLM evaluation validation error: {exc}") from exc

    expected_set = set(expected_ids)
    by_id: Dict[str, Dict[str, Any]] = {}
    for item in validated.evaluations:
        if item.hypothesis_id in by_id:
            raise ValueError(f"Duplicate hypothesis_id in evaluation response: {item.hypothesis_id}")
        if item.hypothesis_id not in expected_set:
            raise ValueError(f"Unknown hypothesis_id in evaluation response: {item.hypothesis_id}")
        by_id[item.hypothesis_id] = item.model_dump()

    missing = [hid for hid in expected_ids if hid not in by_id]
    if missing:
        raise ValueError(f"Evaluation response is missing hypotheses: {missing}")

    return [by_id[hid] for hid in expected_ids]


def ground_evaluation_ids(
    entry: Dict[str, Any],
    state: Dict[str, Any],
) -> Dict[str, Any]:
    """Keep only real evidence IDs from Nodes 2 & 3; record dropped ungrounded IDs."""
    hid = entry["hypothesis_id"]

    # Collect all known real evidence IDs from Node 2 (RAG) and Node 3 (DB).
    allowed: Set[str] = {
        str(eid).strip()
        for eid in (state.get("retrieved_evidence_ids") or [])
        if str(eid).strip()
    }
    for chunks in (state.get("retrieved_chunks") or {}).values():
        for ch in chunks or []:
            if isinstance(ch, dict):
                allowed.update(str(eid).strip() for eid in (ch.get("source_evidence_ids") or []) if str(eid).strip())

    val = (state.get("validation_results") or {}).get(hid) or {}
    allowed.update(str(eid).strip() for eid in (val.get("valid_ids") or []) if str(eid).strip())

    def split_ids(raw_ids: List[str]) -> Tuple[List[str], List[str]]:
        kept, dropped = [], []
        for raw in raw_ids:
            eid = str(raw).strip()
            if not eid:
                continue
            bucket = kept if eid in allowed else dropped
            if eid not in bucket:
                bucket.append(eid)
        return kept, dropped

    supp_kept, supp_drop = split_ids(entry["supporting_evidence_ids"])
    contra_kept, contra_drop = split_ids(entry["contradicting_evidence_ids"])
    dropped = list(dict.fromkeys(supp_drop + contra_drop))

    return {
        **entry,
        "supporting_evidence_ids": supp_kept,
        "contradicting_evidence_ids": contra_kept,
        "dropped_ungrounded_ids": dropped,
        "id_grounded": len(dropped) == 0,
        "validation_summary": {
            "id_valid": val.get("id_valid"),
            "timestamp_valid": val.get("timestamp_valid"),
            "missing_ids": val.get("missing_ids") or [],
            "timeline_issues": val.get("timeline_issues") or [],
        },
    }


def score_hypothesis(
    ev: Dict[str, Any],
    val: Dict[str, Any],
    chunks: List[Dict[str, Any]],
) -> Tuple[float, Dict[str, float]]:
    """Compute a simple weighted score from 5 checks: R, T, C, S, D (each 0.0 to 1.0)."""
    # 1. R (Reference check): 1.0 if all IDs are real, 0.5 if some were invalid/dropped, 0.0 if none valid
    has_missing = bool(val.get("missing_ids"))
    has_dropped = bool(ev.get("dropped_ungrounded_ids"))
    if not has_missing and not has_dropped:
        r = 1.0
    elif val.get("valid_ids") or ev.get("supporting_evidence_ids"):
        r = 0.5
    else:
        r = 0.0

    # 2. T (Timeline check): 0.0 if cause happened after incident started, 1.0 if valid, 0.7 if unknown
    if val.get("timestamp_valid") is False:
        t = 0.0
    elif val.get("earliest_supporting_time"):
        t = 1.0
    else:
        t = 0.7

    # 3. C (No contradiction): 1.0 minus contradiction_score (capped at 0.25 if verdict is CONTRADICTED)
    c = 1.0 - _clamp(ev.get("contradiction_score"), 0.5)
    if str(ev.get("verdict") or "").upper() == "CONTRADICTED":
        c = min(c, 0.25)

    # 4. S (Support strength): LLM strength score directly in [0.0, 1.0]
    s = _clamp(ev.get("strength_score"), 0.0)

    # 5. D (Evidence diversity): 3+ unique supporting evidence sources = 1.0
    sources = {str(eid).strip() for eid in (ev.get("supporting_evidence_ids") or []) if str(eid).strip()}
    for ch in chunks:
        if isinstance(ch, dict):
            sources.update(str(eid).strip() for eid in (ch.get("source_evidence_ids") or []) if str(eid).strip())
    d = min(1.0, len(sources) / 3.0)

    breakdown = {k: round(_clamp(v), 4) for k, v in (("R", r), ("T", t), ("C", c), ("S", s), ("D", d))}
    total = round(sum(SCORING_WEIGHTS[k] * breakdown[k] for k in SCORING_WEIGHTS), 4)
    return total, breakdown
