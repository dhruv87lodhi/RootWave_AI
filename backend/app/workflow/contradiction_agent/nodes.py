"""Nodes 1-5 for the Contradiction & Hypothesis Ranking Agent.

Node 1: generate_test_questions
    Loads consolidated hypotheses from `aggregated_rca_reports` in PostgreSQL
    and calls Groq (`call_groq_json`) to generate 1-2 falsification test
    questions, retrieval queries, and required claims per hypothesis.

Node 2: retrieve_counter_evidence
    Uses `search_chunks` (Shared RAG) with both `test_questions` and
    `search_queries` (`filters=None`, `top_k=5` per query), deduplicates
    chunks per hypothesis retaining the highest similarity score, and collects
    unique original evidence IDs from `source_evidence_ids`.

Node 3: validate_ids_and_timestamps
    Pure-Python + PostgreSQL check verifying whether cited evidence IDs exist
    and whether supporting cause evidence precedes the incident start time.

Node 4: evaluate_hypotheses
    Calls Groq (`call_groq_json`) to evaluate hypotheses against retrieved
    counter-evidence and Node 3 validation results, followed by strict
    Python ID grounding to strip unverified/hallucinated evidence IDs.

Node 5: rank_hypotheses
    Deterministic Python weighted scoring (R, T, C, S, D breakdown) producing
    `ranked_hypotheses` and the Top 3 shortlist `top_hypotheses`, and setting
    final `status` to `"COMPLETED"` (or `"FAILED"` on critical errors).
"""

from datetime import datetime, timedelta, timezone
import json
import logging
import os
from typing import Any, Dict, List, Literal, Optional, Set, Tuple
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select, text

from app.db.database import SessionLocal
from app.db.models import EvidenceChunk, EvidenceItem, Incident
from app.services.groq_client import (
    GroqClientError,
    call_groq_json,
    clean_api_key,
    format_rate_limit_notice,
    is_rate_limit_error,
    reload_env_if_changed,
)
from app.services.rag_retriever import search_chunks

from .prompts import (
    EVALUATION_SYSTEM_PROMPT,
    TEST_QUESTIONS_SYSTEM_PROMPT,
    build_evaluation_prompt,
    build_test_questions_prompt,
)
from .state import ContradictionAgentState

logger = logging.getLogger(__name__)

STATUS_COMPLETED = "COMPLETED"
STATUS_FAILED = "FAILED"

COUNTER_EVIDENCE_TOP_K = 5
QUERY_FAILURE_PREFIX = "retrieve_counter_evidence: Query failed"
TIMELINE_CLOCK_SKEW_TOLERANCE_SECONDS = 60
TOP_HYPOTHESES_LIMIT = 3
SCORING_WEIGHTS: Dict[str, float] = {
    "R": 0.15,
    "T": 0.20,
    "C": 0.30,
    "S": 0.25,
    "D": 0.10,
}


# ---------------------------------------------------------------------------
# Pydantic Validation Schemas for Node 1
# ---------------------------------------------------------------------------


class HypothesisTestPlan(BaseModel):
    hypothesis_id: str = Field(..., min_length=1)
    test_questions: List[str] = Field(..., min_length=1, max_length=2)
    search_queries: List[str] = Field(default_factory=list)
    required_claims: List[str] = Field(default_factory=list)


class TestQuestionsResponse(BaseModel):
    hypotheses: List[HypothesisTestPlan] = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Shared Helpers
# ---------------------------------------------------------------------------


def _copy_state_lists(state: ContradictionAgentState) -> Tuple[List[str], List[Any]]:
    errors = list(state.get("errors") or [])
    warnings = list(state.get("api_limit_warnings") or [])
    return errors, warnings


def _resolve_contradiction_groq_config() -> Tuple[str, Optional[str]]:
    """Resolve dedicated Contradiction Agent Groq API key and model.

    Strict API key isolation: uses ONLY `CONTRADICTION_GROQ_API_KEY` (no fallback
    to `GROQ_API_KEY`). Model falls back from `CONTRADICTION_GROQ_MODEL` to
    `GROQ_MODEL`.
    """
    reload_env_if_changed()
    api_key = clean_api_key(os.getenv("CONTRADICTION_GROQ_API_KEY", ""))
    model = (
        os.getenv("CONTRADICTION_GROQ_MODEL", "").strip()
        or os.getenv("GROQ_MODEL", "").strip()
        or None
    )
    return api_key, model


def _clean_string_list(values: Any) -> List[str]:
    """Strip strings and remove empties while preserving order."""
    if not isinstance(values, list):
        return []
    cleaned: List[str] = []
    for item in values:
        if isinstance(item, str):
            text_val = item.strip()
            if text_val:
                cleaned.append(text_val)
    return cleaned


def _fetch_aggregated_report(incident_id: str) -> Optional[Dict[str, Any]]:
    """Fetch `aggregated_rca_reports.report` for `incident_id` via SessionLocal."""
    db = SessionLocal()
    try:
        row = db.execute(
            text("SELECT report FROM aggregated_rca_reports WHERE incident_id = :iid"),
            {"iid": incident_id},
        ).fetchone()
    finally:
        db.close()

    if not row or row[0] is None:
        return None

    raw_report = row[0]
    if isinstance(raw_report, str):
        parsed = json.loads(raw_report)
        if not isinstance(parsed, dict):
            raise ValueError("Aggregated report JSON must be an object.")
        return parsed

    if not isinstance(raw_report, dict):
        raise ValueError("Aggregated report must be a JSON object.")

    return raw_report


def _normalize_hypotheses(raw_hypotheses: Any) -> List[Dict[str, Any]]:
    """Validate and normalize `consolidated_hypotheses` from the aggregated report."""
    if not isinstance(raw_hypotheses, list):
        return []

    normalized: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_hypotheses, start=1):
        if not isinstance(item, dict):
            raise ValueError(
                f"Consolidated hypothesis at index {idx - 1} must be a dictionary."
            )
        hypothesis_id = str(item.get("hypothesis_id") or "").strip()
        if not hypothesis_id:
            raise ValueError(
                f"Consolidated hypothesis at index {idx - 1} is missing hypothesis_id."
            )
        hypothesis_text = str(item.get("hypothesis") or "").strip()
        if not hypothesis_text:
            raise ValueError(
                f"Consolidated hypothesis '{hypothesis_id}' is missing hypothesis text."
            )

        entry = dict(item)
        entry["hypothesis_id"] = hypothesis_id
        entry["hypothesis"] = hypothesis_text
        normalized.append(entry)

    return normalized


def _validate_test_questions_response(
    response_data: Dict[str, Any],
    expected_ids: List[str],
) -> List[Dict[str, Any]]:
    """Validate Groq JSON payload, ensuring exact hypothesis ID coverage and structure."""
    if not isinstance(response_data, dict):
        raise ValueError("Groq response must be a JSON object.")

    cleaned_payload = dict(response_data)
    cleaned_payload.pop("_usage", None)

    raw_items = cleaned_payload.get("hypotheses")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("LLM response must contain a non-empty 'hypotheses' list.")

    # Pre-clean string lists before Pydantic validation so whitespace-only items fail cleanly.
    sanitized_items: List[Dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            raise ValueError("Each item in 'hypotheses' must be a JSON object.")
        sanitized_items.append(
            {
                "hypothesis_id": str(item.get("hypothesis_id") or "").strip(),
                "test_questions": _clean_string_list(item.get("test_questions")),
                "search_queries": _clean_string_list(item.get("search_queries")),
                "required_claims": _clean_string_list(item.get("required_claims")),
            }
        )

    try:
        validated = TestQuestionsResponse.model_validate({"hypotheses": sanitized_items})
    except ValidationError as exc:
        raise ValueError(f"Invalid test questions response structure: {exc}") from exc

    expected_set = set(expected_ids)
    by_id: Dict[str, Dict[str, Any]] = {}
    duplicates: List[str] = []
    unknown: List[str] = []

    for plan in validated.hypotheses:
        hid = plan.hypothesis_id
        if hid in by_id:
            duplicates.append(hid)
            continue
        if hid not in expected_set:
            unknown.append(hid)
            continue
        by_id[hid] = plan.model_dump()

    if duplicates:
        raise ValueError(f"Duplicate hypothesis_id values in LLM response: {duplicates}")
    if unknown:
        raise ValueError(f"Unknown hypothesis_id values in LLM response: {unknown}")

    missing = [hid for hid in expected_ids if hid not in by_id]
    if missing:
        raise ValueError(
            f"LLM response is missing test questions for hypotheses: {missing}"
        )

    # Preserve original hypothesis ordering.
    return [by_id[hid] for hid in expected_ids]


# ---------------------------------------------------------------------------
# NODE 1: GENERATE TEST QUESTIONS
# ---------------------------------------------------------------------------


def generate_test_questions(state: ContradictionAgentState) -> Dict[str, Any]:
    """Node 1: Load consolidated hypotheses and generate falsification test plans."""
    errors, warnings = _copy_state_lists(state)

    incident_id = str(state.get("incident_id") or "").strip()
    if not incident_id:
        errors.append("generate_test_questions: Missing or empty incident_id.")
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    # 1. Load aggregated RCA report from PostgreSQL.
    try:
        report = _fetch_aggregated_report(incident_id)
    except Exception as exc:
        logger.exception(
            "Failed to load aggregated RCA report for incident %s", incident_id
        )
        errors.append(
            f"generate_test_questions: Database error loading report for '{incident_id}': {exc}"
        )
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    if report is None:
        errors.append(
            f"generate_test_questions: No aggregated RCA report found for incident '{incident_id}'."
        )
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    # 2. Extract and validate consolidated hypotheses.
    try:
        hypotheses = _normalize_hypotheses(report.get("consolidated_hypotheses"))
    except ValueError as exc:
        errors.append(f"generate_test_questions: Invalid consolidated_hypotheses: {exc}")
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    if not hypotheses:
        errors.append(
            f"generate_test_questions: Report for incident '{incident_id}' contains no consolidated_hypotheses."
        )
        return {
            "hypotheses": [],
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    expected_ids = [h["hypothesis_id"] for h in hypotheses]

    # Check for duplicate hypothesis IDs in the source report.
    if len(set(expected_ids)) != len(expected_ids):
        errors.append(
            "generate_test_questions: Source report contains duplicate hypothesis_id values."
        )
        return {
            "hypotheses": hypotheses,
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    # 3. Resolve dedicated Groq API key (no fallback to GROQ_API_KEY; model may fall back to GROQ_MODEL).
    api_key, model_override = _resolve_contradiction_groq_config()
    if not api_key:
        errors.append(
            "generate_test_questions: CONTRADICTION_GROQ_API_KEY is not configured "
            "(fallback to GROQ_API_KEY is disabled)."
        )
        return {
            "hypotheses": hypotheses,
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    # 4. Call Groq LLM to generate test questions, search queries, and required claims.
    user_prompt = build_test_questions_prompt(
        incident_id=incident_id,
        hypotheses=hypotheses,
        incident_window=state.get("incident_window"),
    )

    try:
        response_data = call_groq_json(
            system_prompt=TEST_QUESTIONS_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.1,
            model_override=model_override,
            api_key_override=api_key,
        )
    except GroqClientError as exc:
        err_str = str(exc)
        errors.append(f"generate_test_questions: Groq LLM call failed: {err_str}")
        if is_rate_limit_error(err_str):
            warnings.append(
                format_rate_limit_notice(
                    "Contradiction Agent - generate_test_questions", err_str
                )
            )
        return {
            "hypotheses": hypotheses,
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }
    except Exception as exc:
        err_str = str(exc)
        errors.append(
            f"generate_test_questions: Unexpected error calling Groq LLM: {err_str}"
        )
        if is_rate_limit_error(err_str):
            warnings.append(
                format_rate_limit_notice(
                    "Contradiction Agent - generate_test_questions", err_str
                )
            )
        return {
            "hypotheses": hypotheses,
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    # 5. Validate response structure and hypothesis ID coverage.
    try:
        test_questions = _validate_test_questions_response(response_data, expected_ids)
    except ValueError as exc:
        errors.append(f"generate_test_questions: {exc}")
        return {
            "hypotheses": hypotheses,
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    return {
        "hypotheses": hypotheses,
        "test_questions": test_questions,
        "errors": errors,
        "api_limit_warnings": warnings,
    }


# ---------------------------------------------------------------------------
# NODE 2: RETRIEVE COUNTER-EVIDENCE
# ---------------------------------------------------------------------------


def _build_queries_for_hypothesis(plan: Dict[str, Any]) -> List[str]:
    """Collect deduplicated queries from both `test_questions` and `search_queries`."""
    raw_queries = _clean_string_list(plan.get("test_questions")) + _clean_string_list(
        plan.get("search_queries")
    )
    queries: List[str] = []
    seen = set()
    for query in raw_queries:
        if query not in seen:
            seen.add(query)
            queries.append(query)
    return queries


def _collect_original_evidence_ids(
    retrieved_chunks: Dict[str, List[Dict[str, Any]]],
) -> List[str]:
    """Extract unique original evidence IDs from `source_evidence_ids` (never chunk_id)."""
    evidence_ids: List[str] = []
    seen = set()
    for chunks in retrieved_chunks.values():
        for chunk in chunks:
            source_ids = chunk.get("source_evidence_ids")
            if not isinstance(source_ids, list):
                continue
            for ev_id in source_ids:
                ev_str = str(ev_id).strip()
                if ev_str and ev_str not in seen:
                    seen.add(ev_str)
                    evidence_ids.append(ev_str)
    return evidence_ids


def retrieve_counter_evidence(state: ContradictionAgentState) -> Dict[str, Any]:
    """Node 2: Retrieve relevant evidence chunks per hypothesis from Shared RAG."""
    errors, warnings = _copy_state_lists(state)

    incident_id_raw = str(state.get("incident_id") or "").strip()
    if not incident_id_raw:
        errors.append("retrieve_counter_evidence: Missing or empty incident_id.")
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    try:
        incident_uuid = UUID(incident_id_raw)
    except ValueError as exc:
        errors.append(
            f"retrieve_counter_evidence: Invalid incident_id UUID '{incident_id_raw}': {exc}"
        )
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    test_plans = state.get("test_questions")
    if not isinstance(test_plans, list) or not test_plans:
        errors.append(
            "retrieve_counter_evidence: Missing or empty test_questions in state."
        )
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    retrieved_chunks: Dict[str, List[Dict[str, Any]]] = {}
    total_queries = 0
    failed_queries = 0

    try:
        db = SessionLocal()
    except Exception as exc:
        logger.exception("Failed to open database session for counter-evidence retrieval")
        errors.append(
            f"retrieve_counter_evidence: Failed to open database session: {exc}"
        )
        return {
            "status": STATUS_FAILED,
            "errors": errors,
            "api_limit_warnings": warnings,
        }

    try:
        for plan in test_plans:
            if not isinstance(plan, dict):
                errors.append(
                    "retrieve_counter_evidence: Encountered non-dict entry in test_questions."
                )
                continue

            hypothesis_id = str(plan.get("hypothesis_id") or "").strip()
            if not hypothesis_id:
                errors.append(
                    "retrieve_counter_evidence: Encountered test_questions entry missing hypothesis_id."
                )
                continue

            queries = _build_queries_for_hypothesis(plan)
            chunks_by_id: Dict[str, Dict[str, Any]] = {}

            for query in queries:
                total_queries += 1
                try:
                    hits = search_chunks(
                        db=db,
                        incident_id=incident_uuid,
                        query=query,
                        filters=None,
                        top_k=COUNTER_EVIDENCE_TOP_K,
                    )
                except Exception as exc:
                    failed_queries += 1
                    logger.warning(
                        "RAG query failed for hypothesis %s (query=%r): %s",
                        hypothesis_id,
                        query,
                        exc,
                    )
                    errors.append(
                        f"{QUERY_FAILURE_PREFIX} for hypothesis "
                        f"'{hypothesis_id}' ('{query}'): {exc}"
                    )
                    continue

                if not isinstance(hits, list):
                    continue

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    chunk_id = str(hit.get("chunk_id") or "").strip()
                    if not chunk_id:
                        continue
                    candidate = dict(hit)
                    existing = chunks_by_id.get(chunk_id)
                    if existing is None or float(
                        candidate.get("similarity_score", 0.0)
                    ) > float(existing.get("similarity_score", 0.0)):
                        chunks_by_id[chunk_id] = candidate

            ranked_chunks = sorted(
                chunks_by_id.values(),
                key=lambda c: float(c.get("similarity_score", 0.0)),
                reverse=True,
            )
            retrieved_chunks[hypothesis_id] = ranked_chunks
    finally:
        db.close()

    retrieved_evidence_ids = _collect_original_evidence_ids(retrieved_chunks)

    result: Dict[str, Any] = {
        "retrieved_chunks": retrieved_chunks,
        "retrieved_evidence_ids": retrieved_evidence_ids,
        "errors": errors,
        "api_limit_warnings": warnings,
    }

    if total_queries > 0 and failed_queries == total_queries:
        result["status"] = STATUS_FAILED
    elif not retrieved_chunks:
        errors.append(
            "retrieve_counter_evidence: No valid hypotheses could be processed."
        )
        result["status"] = STATUS_FAILED

    # On full or partial success, intentionally omit `status` so Node 2 neither
    # sets an uncoordinated status string nor falsely marks the workflow COMPLETED.
    return result


# ---------------------------------------------------------------------------
# NODE 3: VALIDATE IDS AND TIMESTAMPS (PURE PYTHON + DB)
# ---------------------------------------------------------------------------


def _parse_utc_datetime(val: Any) -> Optional[datetime]:
    """Parse an ISO-8601 string or datetime into a UTC-aware datetime."""
    if isinstance(val, datetime):
        return val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str):
        clean_val = val.strip()
        if not clean_val:
            return None
        if clean_val.endswith("Z"):
            clean_val = clean_val[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(clean_val)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _extract_evidence_ids(items: Any) -> List[str]:
    """Extract unique evidence ID strings from either string IDs or dicts."""
    if not isinstance(items, list):
        return []
    extracted: List[str] = []
    seen: Set[str] = set()
    for item in items:
        eid: Optional[str] = None
        if isinstance(item, str):
            eid = item.strip() or None
        elif isinstance(item, dict):
            for key in ("evidence_id", "id", "chunk_id"):
                val = item.get(key)
                if isinstance(val, str) and val.strip():
                    eid = val.strip()
                    break
        if eid and eid not in seen:
            seen.add(eid)
            extracted.append(eid)
    return extracted


def _collect_chunk_time_bounds(
    retrieved_chunks: Any,
) -> Dict[str, Tuple[Optional[datetime], Optional[datetime]]]:
    """Map source_evidence_ids from Node 2 chunks to their (from, to) timestamps."""
    bounds: Dict[str, Tuple[Optional[datetime], Optional[datetime]]] = {}
    if not isinstance(retrieved_chunks, dict):
        return bounds

    for chunks in retrieved_chunks.values():
        if not isinstance(chunks, list):
            continue
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            tr = chunk.get("time_range")
            t_from = _parse_utc_datetime(tr.get("from") or tr.get("start")) if isinstance(tr, dict) else None
            t_to = _parse_utc_datetime(tr.get("to") or tr.get("end")) if isinstance(tr, dict) else None
            if t_from is None and t_to is None:
                continue
            for eid in chunk.get("source_evidence_ids") or []:
                ev_str = str(eid).strip()
                if ev_str and ev_str not in bounds:
                    bounds[ev_str] = (t_from, t_to)
    return bounds


def _load_db_evidence_and_window(
    incident_id: str,
    incident_window: Optional[Dict[str, Any]],
) -> Tuple[Set[str], Dict[str, Tuple[Optional[datetime], Optional[datetime]]], Optional[datetime], Optional[datetime]]:
    """Fetch valid evidence IDs, evidence timestamps, and incident window from PostgreSQL."""
    db_ids: Set[str] = set()
    db_bounds: Dict[str, Tuple[Optional[datetime], Optional[datetime]]] = {}

    win_start = _parse_utc_datetime(
        (incident_window or {}).get("started_at") or (incident_window or {}).get("from")
    ) if isinstance(incident_window, dict) else None
    win_end = _parse_utc_datetime(
        (incident_window or {}).get("ended_at") or (incident_window or {}).get("to")
    ) if isinstance(incident_window, dict) else None

    try:
        incident_uuid = UUID(incident_id)
    except ValueError:
        return db_ids, db_bounds, win_start, win_end

    try:
        db = SessionLocal()
    except Exception as exc:
        logger.warning("Node 3 could not open DB session for %s: %s", incident_id, exc)
        return db_ids, db_bounds, win_start, win_end

    try:
        inc_row = db.execute(
            select(Incident).where(Incident.incident_id == incident_uuid)
        ).scalar_one_or_none()
        if inc_row is not None:
            if win_start is None:
                win_start = _parse_utc_datetime(getattr(inc_row, "started_at", None))
            if win_end is None:
                win_end = _parse_utc_datetime(getattr(inc_row, "ended_at", None))

        item_rows = db.execute(
            select(EvidenceItem.evidence_id, EvidenceItem.event_time).where(
                EvidenceItem.incident_id == incident_uuid
            )
        ).all()
        if isinstance(item_rows, list):
            for ev_uuid, event_time in item_rows:
                ev_str = str(ev_uuid).strip()
                if not ev_str:
                    continue
                db_ids.add(ev_str)
                dt = _parse_utc_datetime(event_time)
                if dt is not None:
                    db_bounds[ev_str] = (dt, dt)

        chunk_rows = db.execute(
            select(
                EvidenceChunk.source_evidence_ids,
                EvidenceChunk.time_range_start,
                EvidenceChunk.time_range_end,
            ).where(EvidenceChunk.incident_id == incident_uuid)
        ).all()
        if isinstance(chunk_rows, list):
            for src_ids, t_start_raw, t_end_raw in chunk_rows:
                if not isinstance(src_ids, list):
                    continue
                t_start = _parse_utc_datetime(t_start_raw)
                t_end = _parse_utc_datetime(t_end_raw)
                for sid in src_ids:
                    s_str = str(sid).strip()
                    if not s_str:
                        continue
                    db_ids.add(s_str)
                    if (t_start is not None or t_end is not None) and s_str not in db_bounds:
                        db_bounds[s_str] = (t_start, t_end)
    except Exception as exc:
        logger.warning("Node 3 DB lookup failed for incident %s: %s", incident_id, exc)
    finally:
        db.close()

    return db_ids, db_bounds, win_start, win_end


def validate_ids_and_timestamps(state: ContradictionAgentState) -> Dict[str, Any]:
    """Node 3: Verify cited evidence IDs exist and check cause-before-incident timing."""
    errors, warnings = _copy_state_lists(state)

    incident_id = str(state.get("incident_id") or "").strip()
    if not incident_id:
        errors.append("validate_ids_and_timestamps: Missing or empty incident_id.")
        return {"status": STATUS_FAILED, "errors": errors, "api_limit_warnings": warnings}

    hypotheses = state.get("hypotheses")
    if not isinstance(hypotheses, list) or not hypotheses:
        errors.append("validate_ids_and_timestamps: Missing or empty hypotheses in state.")
        return {"status": STATUS_FAILED, "errors": errors, "api_limit_warnings": warnings}

    retrieved_chunks = state.get("retrieved_chunks") or {}
    retrieved_ids = {
        str(eid).strip()
        for eid in (state.get("retrieved_evidence_ids") or [])
        if str(eid).strip()
    }

    chunk_bounds = _collect_chunk_time_bounds(retrieved_chunks)
    db_ids, db_bounds, inc_start, inc_end = _load_db_evidence_and_window(
        incident_id=incident_id,
        incident_window=state.get("incident_window"),
    )

    known_ids = db_ids | retrieved_ids
    time_bounds = {**chunk_bounds, **db_bounds}

    validation_results: Dict[str, Dict[str, Any]] = {}

    for hyp in hypotheses:
        if not isinstance(hyp, dict):
            continue
        hid = str(hyp.get("hypothesis_id") or "").strip()
        if not hid:
            continue

        supp_ids = _extract_evidence_ids(hyp.get("supporting_evidence"))
        contra_ids = _extract_evidence_ids(hyp.get("contradicting_evidence"))

        referenced_ids: List[str] = []
        for eid in supp_ids + contra_ids:
            if eid not in referenced_ids:
                referenced_ids.append(eid)

        valid_ids = [eid for eid in referenced_ids if eid in known_ids]
        missing_ids = [eid for eid in referenced_ids if eid not in known_ids]

        supp_times: List[datetime] = []
        for eid in supp_ids:
            pair = time_bounds.get(eid)
            if not pair:
                continue
            ts = pair[0] or pair[1]
            if ts is not None:
                supp_times.append(ts)

        earliest_supp = min(supp_times) if supp_times else None
        latest_supp = max(supp_times) if supp_times else None
        timeline_issues: List[str] = []

        tolerance = timedelta(seconds=TIMELINE_CLOCK_SKEW_TOLERANCE_SECONDS)
        if earliest_supp is not None and inc_start is not None and earliest_supp > (inc_start + tolerance):
            timeline_issues.append(
                f"Earliest supporting evidence ({earliest_supp.isoformat()}) occurred after "
                f"incident started_at ({inc_start.isoformat()})."
            )
        if earliest_supp is not None and inc_end is not None and earliest_supp > (inc_end + tolerance):
            timeline_issues.append(
                f"Supporting evidence ({earliest_supp.isoformat()}) occurred after "
                f"incident ended_at ({inc_end.isoformat()})."
            )

        validation_results[hid] = {
            "hypothesis_id": hid,
            "referenced_ids": referenced_ids,
            "valid_ids": valid_ids,
            "missing_ids": missing_ids,
            "id_valid": len(missing_ids) == 0,
            "timeline_issues": timeline_issues,
            "timestamp_valid": len(timeline_issues) == 0,
            "has_timeline_issue": len(timeline_issues) > 0,
            "earliest_supporting_time": earliest_supp.isoformat() if earliest_supp else None,
            "latest_supporting_time": latest_supp.isoformat() if latest_supp else None,
            "incident_started_at": inc_start.isoformat() if inc_start else None,
            "incident_ended_at": inc_end.isoformat() if inc_end else None,
        }

    return {
        "validation_results": validation_results,
        "errors": errors,
        "api_limit_warnings": warnings,
    }


# ---------------------------------------------------------------------------
# NODE 4: EVALUATE HYPOTHESES (LLM 2 + ID GROUNDING)
# ---------------------------------------------------------------------------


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


def _fail(errors: List[str], warnings: List[Any], msg: Optional[str] = None) -> Dict[str, Any]:
    """Append an optional error message and return a standard FAILED state update."""
    if msg:
        errors.append(msg)
    return {"status": STATUS_FAILED, "errors": errors, "api_limit_warnings": warnings}


def _clamp_unit(value: Any, default: float = 0.0) -> float:
    """Convert to float and clamp into [0.0, 1.0]."""
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def _allowed_evidence_ids(state: ContradictionAgentState, hypothesis_id: str) -> Set[str]:
    """Collect real evidence IDs from Node 2 chunks and Node 3 DB validation."""
    allowed = {str(x).strip() for x in (state.get("retrieved_evidence_ids") or []) if str(x).strip()}
    for chunk_list in (state.get("retrieved_chunks") or {}).values():
        for chunk in chunk_list or []:
            if isinstance(chunk, dict):
                allowed.update(str(x).strip() for x in (chunk.get("source_evidence_ids") or []) if str(x).strip())
    val = (state.get("validation_results") or {}).get(hypothesis_id) or {}
    allowed.update(str(x).strip() for x in (val.get("valid_ids") or []) if str(x).strip())
    return allowed


def _ground_ids(raw_ids: List[str], allowed_ids: Set[str]) -> Tuple[List[str], List[str]]:
    """Split IDs into deduplicated (grounded_kept, ungrounded_dropped)."""
    kept, dropped = [], []
    for raw in raw_ids:
        eid = str(raw).strip()
        if not eid:
            continue
        target = kept if eid in allowed_ids else dropped
        if eid not in target:
            target.append(eid)
    return kept, dropped


def _parse_evaluations(response_data: Dict[str, Any], expected_ids: List[str]) -> List[Dict[str, Any]]:
    """Validate LLM 2 JSON and ensure every expected hypothesis_id appears once."""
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
        for field in ("claims_verified", "claims_contradicted", "contradictions_found",
                      "supporting_evidence_ids", "contradicting_evidence_ids"):
            entry[field] = _clean_string_list(entry.get(field))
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


def evaluate_hypotheses(state: ContradictionAgentState) -> Dict[str, Any]:
    """Node 4: Evaluate hypotheses with Groq LLM 2 and strip ungrounded evidence IDs."""
    errors, warnings = _copy_state_lists(state)
    if state.get("status") == STATUS_FAILED:
        return _fail(errors, warnings)

    incident_id = str(state.get("incident_id") or "").strip()
    hypotheses = state.get("hypotheses")
    if not incident_id:
        return _fail(errors, warnings, "evaluate_hypotheses: Missing or empty incident_id.")
    if not isinstance(hypotheses, list) or not hypotheses:
        return _fail(errors, warnings, "evaluate_hypotheses: Missing or empty hypotheses in state.")

    expected_ids = [str(h.get("hypothesis_id") or "").strip() for h in hypotheses if isinstance(h, dict)]
    if not all(expected_ids) or len(expected_ids) != len(hypotheses):
        return _fail(errors, warnings, "evaluate_hypotheses: Hypotheses contain missing hypothesis_id values.")

    api_key, model_override = _resolve_contradiction_groq_config()
    if not api_key:
        return _fail(
            errors, warnings,
            "evaluate_hypotheses: CONTRADICTION_GROQ_API_KEY is not configured (fallback to GROQ_API_KEY is disabled).",
        )

    validation_results = state.get("validation_results") or {}
    prompt = build_evaluation_prompt(
        incident_id=incident_id,
        hypotheses=hypotheses,
        test_questions=state.get("test_questions") or [],
        retrieved_chunks=state.get("retrieved_chunks") or {},
        validation_results=validation_results,
        incident_window=state.get("incident_window"),
    )

    try:
        response_data = call_groq_json(
            system_prompt=EVALUATION_SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.1,
            model_override=model_override,
            api_key_override=api_key,
        )
        raw_evals = _parse_evaluations(response_data, expected_ids)
    except Exception as exc:
        err_str = str(exc)
        if is_rate_limit_error(err_str):
            warnings.append(format_rate_limit_notice("Contradiction Agent - evaluate_hypotheses", err_str))
        return _fail(errors, warnings, f"evaluate_hypotheses: {err_str}")

    # Ground every cited evidence ID against real IDs from Nodes 2 & 3.
    evaluations: List[Dict[str, Any]] = []
    for entry in raw_evals:
        hid = entry["hypothesis_id"]
        allowed = _allowed_evidence_ids(state, hid)
        supp_kept, supp_drop = _ground_ids(entry["supporting_evidence_ids"], allowed)
        contra_kept, contra_drop = _ground_ids(entry["contradicting_evidence_ids"], allowed)
        dropped = list(dict.fromkeys(supp_drop + contra_drop))
        val = validation_results.get(hid) or {}

        evaluations.append({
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
        })

    return {"evaluations": evaluations, "errors": errors, "api_limit_warnings": warnings}


# ---------------------------------------------------------------------------
# NODE 5: RANK HYPOTHESES (PURE PYTHON WEIGHTED SCORING -> TOP 3)
# ---------------------------------------------------------------------------


def _score_hypothesis(
    hyp: Dict[str, Any],
    ev: Dict[str, Any],
    val: Dict[str, Any],
    chunks: List[Dict[str, Any]],
) -> Tuple[float, Dict[str, float]]:
    """Compute weighted score and R, T, C, S, D breakdown (all in [0.0, 1.0])."""
    # R: Reference & ID grounding integrity
    ref_ids, valid_ids = val.get("referenced_ids") or [], val.get("valid_ids") or []
    has_grounded = bool(ev.get("supporting_evidence_ids") or ev.get("contradicting_evidence_ids"))
    r = (len(valid_ids) / len(ref_ids)) if ref_ids else (1.0 if has_grounded else 0.4)
    if ev.get("dropped_ungrounded_ids"):
        r *= 0.75

    # T: Temporal validity (cause must precede incident start)
    if val.get("timestamp_valid") is False or (val.get("timeline_issues") or []):
        t = 0.0
    elif val.get("earliest_supporting_time"):
        t = 1.0
    else:
        t = 0.7

    # C: Contradiction resistance (1 - contradiction_score, capped if contradicted/weakened)
    c = 1.0 - _clamp_unit(ev.get("contradiction_score"), 0.5)
    verdict = str(ev.get("verdict") or "").upper()
    if verdict == "CONTRADICTED":
        c = min(c, 0.25)
    elif verdict == "WEAKENED":
        c = min(c, 0.65)

    # S: Supporting strength & claim verification ratio
    strength = _clamp_unit(ev.get("strength_score"), 0.0)
    verified, contra_claims = len(ev.get("claims_verified") or []), len(ev.get("claims_contradicted") or [])
    s = (0.7 * strength + 0.3 * (verified / (verified + contra_claims))) if (verified + contra_claims) else strength

    # D: Corroboration diversity (unique evidence sources + top chunk similarity + task count)
    sources = {str(eid).strip() for eid in (ev.get("supporting_evidence_ids") or []) if str(eid).strip()}
    top_sim = 0.0
    for ch in chunks:
        if isinstance(ch, dict):
            top_sim = max(top_sim, _clamp_unit(ch.get("similarity_score"), 0.0))
            sources.update(str(eid).strip() for eid in (ch.get("source_evidence_ids") or []) if str(eid).strip())
    tasks = {str(tid).strip() for tid in (hyp.get("source_task_ids") or []) if str(tid).strip()}
    d = 0.5 * min(1.0, len(sources) / 3.0) + 0.3 * top_sim + 0.2 * min(1.0, len(tasks) / 2.0)

    breakdown = {k: round(_clamp_unit(v), 4) for k, v in (("R", r), ("T", t), ("C", c), ("S", s), ("D", d))}
    total = round(sum(SCORING_WEIGHTS[k] * breakdown[k] for k in SCORING_WEIGHTS), 4)
    return total, breakdown


def rank_hypotheses(state: ContradictionAgentState) -> Dict[str, Any]:
    """Node 5: Score hypotheses (R, T, C, S, D), sort, pick Top 3, and mark COMPLETED."""
    errors, warnings = _copy_state_lists(state)
    if state.get("status") == STATUS_FAILED:
        return _fail(errors, warnings)

    hypotheses, evaluations = state.get("hypotheses"), state.get("evaluations")
    if not isinstance(hypotheses, list) or not hypotheses:
        return _fail(errors, warnings, "rank_hypotheses: Missing or empty hypotheses in state.")
    if not isinstance(evaluations, list) or not evaluations:
        return _fail(errors, warnings, "rank_hypotheses: Missing or empty evaluations in state.")

    eval_by_id = {
        str(e.get("hypothesis_id") or "").strip(): e
        for e in evaluations if isinstance(e, dict) and str(e.get("hypothesis_id") or "").strip()
    }
    val_map = state.get("validation_results") or {}
    chunk_map = state.get("retrieved_chunks") or {}

    scored = []
    for idx, hyp in enumerate(hypotheses):
        if not isinstance(hyp, dict):
            continue
        hid = str(hyp.get("hypothesis_id") or "").strip()
        if not hid:
            continue
        ev = eval_by_id.get(hid)
        if ev is None:
            return _fail(errors, warnings, f"rank_hypotheses: Missing evaluation entry for hypothesis '{hid}'.")

        val = val_map.get(hid) or {} if isinstance(val_map, dict) else {}
        chunks = chunk_map.get(hid) or [] if isinstance(chunk_map, dict) else []
        score, bd = _score_hypothesis(hyp, ev, val, chunks)

        record = {
            "hypothesis_id": hid,
            "hypothesis": hyp.get("hypothesis"),
            "reasoning": hyp.get("reasoning"),
            "verdict": ev.get("verdict"),
            "score": score,
            "score_breakdown": bd,
            "weights": dict(SCORING_WEIGHTS),
            "summary": ev.get("summary"),
            "claims_verified": ev.get("claims_verified") or [],
            "claims_contradicted": ev.get("claims_contradicted") or [],
            "contradictions_found": ev.get("contradictions_found") or [],
            "supporting_evidence_ids": ev.get("supporting_evidence_ids") or [],
            "contradicting_evidence_ids": ev.get("contradicting_evidence_ids") or [],
            "dropped_ungrounded_ids": ev.get("dropped_ungrounded_ids") or [],
            "id_grounded": ev.get("id_grounded", True),
            "validation_summary": ev.get("validation_summary") or {
                "id_valid": val.get("id_valid"),
                "timestamp_valid": val.get("timestamp_valid"),
                "missing_ids": val.get("missing_ids") or [],
                "timeline_issues": val.get("timeline_issues") or [],
            },
        }
        scored.append(((score, bd["C"], bd["S"], bd["T"], bd["R"], bd["D"], -idx), record))

    if not scored:
        return _fail(errors, warnings, "rank_hypotheses: No valid hypotheses available to rank.")

    scored.sort(key=lambda item: item[0], reverse=True)
    ranked = [{**item, "rank": rank_num} for rank_num, (_, item) in enumerate(scored, start=1)]

    return {
        "ranked_hypotheses": ranked,
        "top_hypotheses": ranked[:TOP_HYPOTHESES_LIMIT],
        "status": STATUS_COMPLETED,
        "errors": errors,
        "api_limit_warnings": warnings,
    }
