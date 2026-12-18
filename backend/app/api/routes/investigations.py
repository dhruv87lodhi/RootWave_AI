import logging
import threading
import uuid
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.db import repositories
from app.workflow.graph import build_investigation_graph
from app.workflow.checkpointer import _make_psycopg3_dsn, get_checkpointer
from app.workflow.state import RESET_SENTINEL

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/incidents", tags=["Investigations"])

_active_runs_lock = threading.Lock()
_active_runs: Dict[str, str] = {}
_run_errors: Dict[str, str] = {}
_latest_results: Dict[str, Dict[str, Any]] = {}


def _fetch_aggregated_report(db: Session, incident_id_str: str) -> Optional[Dict[str, Any]]:
    """Safely read the latest consolidated RCA report from aggregated_rca_reports."""
    try:
        row = db.execute(
            text("SELECT report FROM aggregated_rca_reports WHERE incident_id = :iid"),
            {"iid": incident_id_str},
        ).fetchone()
        return row[0] if row and isinstance(row[0], dict) else None
    except Exception:
        return None


def _run_background_investigation(
    incident_id_str: str,
    initial_state: Dict[str, Any],
    thread_id: str,
    use_postgres_saver: bool,
) -> None:
    """Execute the LangGraph workflow in a background thread with its own DB connection."""
    conn = None
    try:
        saver = None
        if use_postgres_saver:
            try:
                import psycopg
                from langgraph.checkpoint.postgres import PostgresSaver

                dsn = _make_psycopg3_dsn(settings.DATABASE_URL)
                conn = psycopg.connect(
                    dsn,
                    autocommit=True,
                    connect_timeout=10,
                    keepalives=1,
                    keepalives_idle=30,
                    keepalives_interval=10,
                    keepalives_count=5,
                )
                saver = PostgresSaver(conn)
            except Exception as exc:
                logger.warning("Background checkpointer fallback to in-memory: %s", exc)
                saver = None

        graph = build_investigation_graph(checkpointer=saver)
        final_state = graph.invoke(initial_state, config={"configurable": {"thread_id": thread_id}})
        if isinstance(final_state, dict):
            with _active_runs_lock:
                _latest_results[incident_id_str] = final_state
    except Exception as exc:
        logger.exception("Background investigation failed for %s", incident_id_str)
        with _active_runs_lock:
            _run_errors[incident_id_str] = str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        with _active_runs_lock:
            _active_runs.pop(incident_id_str, None)

# Thread-id convention: one thread per incident UUID so that re-running
# /investigate on the same incident appends to the same checkpoint stream.
def _thread_id(incident_id: UUID) -> str:
    return f"investigation-{incident_id}"


@router.post(
    "/{incident_id}/investigate",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Execute LangGraph preparation workflow for incident",
)
def trigger_investigation(
    incident_id: UUID,
    background: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    incident = repositories.get_incident(db, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found",
        )

    incident_id_str = str(incident_id)
    thread_id = _thread_id(incident_id)
    checkpointer = get_checkpointer()

    if incident.status == "OPEN":
        try:
            incident.status = "INVESTIGATING"
            db.commit()
            db.refresh(incident)
        except Exception:
            db.rollback()

    if background:
        with _active_runs_lock:
            existing_run_id = _active_runs.get(incident_id_str)
            if existing_run_id:
                return {
                    "incident_id": incident_id_str,
                    "thread_id": thread_id,
                    "run_id": existing_run_id,
                    "status": "running",
                    "is_running": True,
                    "checkpointer_active": checkpointer is not None,
                }
            run_id = str(uuid.uuid4())
            _active_runs[incident_id_str] = run_id
            _run_errors.pop(incident_id_str, None)
            _latest_results.pop(incident_id_str, None)
    else:
        run_id = str(uuid.uuid4())

    evidences = repositories.list_evidence_for_incident(db, incident_id)

    initial_state = {
        "run_id": run_id,
        "incident_id": str(incident.incident_id),
        "incident": {
            "incident_id": str(incident.incident_id),
            "title": incident.title,
            "original_text": incident.original_text,
            "affected_service": incident.affected_service,
            "severity": incident.severity,
            "status": incident.status,
            "started_at": (
                incident.started_at.isoformat() if incident.started_at else None
            ),
            "ended_at": (
                incident.ended_at.isoformat() if incident.ended_at else None
            ),
        },
        "evidences": [
            {
                "evidence_id": str(ev.evidence_id),
                "incident_id": str(ev.incident_id),
                "evidence_type": ev.evidence_type,
                "source_type": ev.source_type,
                "source_name": ev.source_name,
                "source_record_id": ev.source_record_id,
                "event_time": (
                    ev.event_time.isoformat() if ev.event_time else None
                ),
                "excerpt": ev.excerpt,
                "original_ref": ev.original_ref,
                "reliability_score": (
                    float(ev.reliability_score)
                    if ev.reliability_score is not None
                    else None
                ),
                "payload": ev.payload,
            }
            for ev in evidences
        ],
        "chunks_count": 0,
        "completed_at": None,
        "context_summary": None,
        "orchestrator_plan": None,
        "orchestration_status": None,
        "orchestration_error": None,
        "pending_tasks": [],
        "running_tasks": [],
        "completed_tasks": [],
        "failed_tasks": [],
        "current_batch": 0,
        "aggregation_status": None,
        "aggregation_error": None,
        "hypothesis_findings": [RESET_SENTINEL],
        "api_limit_warnings": [RESET_SENTINEL],
        "status": "received",
        "errors": [],
    }

    if background:
        worker = threading.Thread(
            target=_run_background_investigation,
            args=(incident_id_str, initial_state, thread_id, checkpointer is not None),
            daemon=True,
        )
        worker.start()
        return {
            "incident_id": incident_id_str,
            "thread_id": thread_id,
            "run_id": run_id,
            "status": "running",
            "is_running": True,
            "checkpointer_active": checkpointer is not None,
        }

    graph = build_investigation_graph(checkpointer=checkpointer)
    result = graph.invoke(
        initial_state,
        config={"configurable": {"thread_id": thread_id}},
    )

    if isinstance(result, dict):
        with _active_runs_lock:
            _latest_results[incident_id_str] = result

    # Attach persistence metadata and aggregated report so callers can inspect all stages.
    result["thread_id"] = thread_id
    result["checkpointer_active"] = checkpointer is not None
    result["aggregated_report"] = (
        _fetch_aggregated_report(db, incident_id_str)
        if result.get("aggregation_status") == "completed"
        else None
    )
    return result


@router.get(
    "/{incident_id}/state",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Retrieve current investigation state from PostgreSQL checkpoint",
)
def get_investigation_state(
    incident_id: UUID,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    incident = repositories.get_incident(db, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found",
        )

    thread_id = _thread_id(incident_id)
    incident_id_str = str(incident.incident_id)
    checkpointer = get_checkpointer()
    with _active_runs_lock:
        active_run_id = _active_runs.get(incident_id_str)
        is_running = active_run_id is not None
        run_error = _run_errors.get(incident_id_str)
        cached_state = _latest_results.get(incident_id_str)
    aggregated_report = None if is_running else _fetch_aggregated_report(db, incident_id_str)

    # ------------------------------------------------------------------
    # Attempt to load the latest checkpoint snapshot from PostgreSQL.
    # ------------------------------------------------------------------
    if checkpointer is not None:
        try:
            config = {"configurable": {"thread_id": thread_id}}
            checkpoint_tuple = checkpointer.get_tuple(config)

            if checkpoint_tuple is not None:
                saved_state = checkpoint_tuple.checkpoint.get("channel_values", {})
                metadata = checkpoint_tuple.metadata or {}
                # If a new background run has started and the checkpoint still belongs
                # to a previous run_id, return a clean starting snapshot instead of stale data.
                if is_running and saved_state.get("run_id") != active_run_id:
                    return {
                        "incident_id": incident_id_str,
                        "thread_id": thread_id,
                        "run_id": active_run_id,
                        "status": "received",
                        "orchestration_status": None,
                        "orchestration_error": None,
                        "aggregation_status": None,
                        "aggregation_error": None,
                        "api_limit_warnings": [],
                        "is_running": True,
                        "run_error": run_error,
                        "evidence_count": len(saved_state.get("evidences", [])),
                        "errors": [],
                        "checkpoint_id": None,
                        "step": 0,
                        "source": "active_run_pending",
                        "checkpointer_active": True,
                        "state_snapshot": None,
                        "aggregated_report": None,
                    }

                agg_report_for_state = (
                    _fetch_aggregated_report(db, incident_id_str)
                    if saved_state.get("aggregation_status") == "completed"
                    else None
                )

                return {
                    "incident_id": incident_id_str,
                    "thread_id": thread_id,
                    "run_id": saved_state.get("run_id"),
                    "status": saved_state.get("status", incident.status),
                    "orchestration_status": saved_state.get("orchestration_status"),
                    "orchestration_error": saved_state.get("orchestration_error"),
                    "aggregation_status": saved_state.get("aggregation_status"),
                    "aggregation_error": saved_state.get("aggregation_error"),
                    "api_limit_warnings": saved_state.get("api_limit_warnings", []),
                    "is_running": is_running,
                    "run_error": run_error,
                    "evidence_count": len(saved_state.get("evidences", [])),
                    "errors": saved_state.get("errors", []),
                    "checkpoint_id": checkpoint_tuple.config.get(
                        "configurable", {}
                    ).get("checkpoint_id"),
                    "step": metadata.get("step"),
                    "source": metadata.get("source"),
                    "checkpointer_active": True,
                    "state_snapshot": saved_state,
                    "aggregated_report": agg_report_for_state,
                }
        except Exception as exc:
            # Log but fall through to the lightweight fallback below.
            logger.warning(
                "Could not retrieve checkpoint for thread '%s': %s", thread_id, exc
            )

    # ------------------------------------------------------------------
    # Fallback: in-memory cached state (if checkpointer unavailable) or DB row data.
    # ------------------------------------------------------------------
    if cached_state is not None:
        cached_agg_report = (
            aggregated_report
            if cached_state.get("aggregation_status") == "completed"
            else None
        )
        return {
            "incident_id": incident_id_str,
            "thread_id": thread_id,
            "status": cached_state.get("status", incident.status),
            "orchestration_status": cached_state.get("orchestration_status"),
            "orchestration_error": cached_state.get("orchestration_error"),
            "aggregation_status": cached_state.get("aggregation_status"),
            "aggregation_error": cached_state.get("aggregation_error"),
            "api_limit_warnings": cached_state.get("api_limit_warnings", []),
            "is_running": is_running,
            "run_error": run_error,
            "evidence_count": len(cached_state.get("evidences", [])),
            "errors": cached_state.get("errors", []),
            "checkpoint_id": None,
            "step": None,
            "source": "in_memory_cache",
            "checkpointer_active": checkpointer is not None,
            "state_snapshot": cached_state,
            "aggregated_report": cached_agg_report,
        }

    evidences = repositories.list_evidence_for_incident(db, incident_id)
    return {
        "incident_id": incident_id_str,
        "thread_id": thread_id,
        "status": incident.status,
        "orchestration_status": None,
        "orchestration_error": None,
        "aggregation_status": None,
        "aggregation_error": None,
        "api_limit_warnings": [],
        "is_running": is_running,
        "run_error": run_error,
        "evidence_count": len(evidences),
        "errors": [],
        "checkpoint_id": None,
        "step": None,
        "source": None,
        "checkpointer_active": checkpointer is not None,
        "state_snapshot": None,
        "aggregated_report": aggregated_report,
    }


@router.get(
    "/{incident_id}/orchestration",
    response_model=Dict[str, Any],
    status_code=status.HTTP_200_OK,
    summary="Retrieve or generate Context Summary and Orchestrator Plan for an incident",
)
def get_orchestration_plan(
    incident_id: UUID,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    from app.context_summary import run_context_summary_from_state

    incident = repositories.get_incident(db, incident_id)
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found",
        )

    thread_id = _thread_id(incident_id)
    checkpointer = get_checkpointer()

    if checkpointer is not None:
        try:
            checkpoint_tuple = checkpointer.get_tuple({"configurable": {"thread_id": thread_id}})
            if checkpoint_tuple is not None:
                saved_state = checkpoint_tuple.checkpoint.get("channel_values", {})
                if saved_state.get("context_summary") and saved_state.get("orchestrator_plan"):
                    return {
                        "incident_id": str(incident.incident_id),
                        "thread_id": thread_id,
                        "source": "checkpoint",
                        "context_summary": saved_state["context_summary"],
                        "orchestrator_plan": saved_state["orchestrator_plan"],
                    }
        except Exception:
            pass

    evidences = repositories.list_evidence_for_incident(db, incident_id)
    incident_dict = {
        "incident_id": str(incident.incident_id),
        "title": incident.title,
        "original_text": incident.original_text,
        "affected_service": incident.affected_service,
        "severity": incident.severity,
        "status": incident.status,
        "started_at": incident.started_at.isoformat() if incident.started_at else None,
        "ended_at": incident.ended_at.isoformat() if incident.ended_at else None,
    }
    ev_dicts = [
        {
            "evidence_id": str(ev.evidence_id),
            "incident_id": str(ev.incident_id),
            "evidence_type": ev.evidence_type,
            "source_type": ev.source_type,
            "source_name": ev.source_name,
            "source_record_id": ev.source_record_id,
            "event_time": ev.event_time.isoformat() if ev.event_time else None,
            "excerpt": ev.excerpt,
            "original_ref": ev.original_ref,
            "payload": ev.payload,
        }
        for ev in evidences
    ]

    summary = run_context_summary_from_state(incident=incident_dict, evidences=ev_dicts)
    orchestration_error = None
    try:
        from app.orchestrator import OrchestratorError, generate_orchestrator_plan

        plan = generate_orchestrator_plan(summary)
    except OrchestratorError as exc:
        plan = None
        orchestration_error = str(exc)

    return {
        "incident_id": str(incident.incident_id),
        "thread_id": thread_id,
        "source": "computed",
        "context_summary": summary,
        "orchestrator_plan": plan,
        "orchestration_error": orchestration_error,
    }
