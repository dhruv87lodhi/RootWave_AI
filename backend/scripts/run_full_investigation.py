"""Run and inspect the complete end-to-end RootWave AI pipeline on a DB incident.

Stages shown:
1. Context Summary (IncidentSummary)
2. Orchestrator Plan (Tasks & Specialist Roles)
3. Hypothesis Distribution & Findings (3-slot parallel execution)
4. Findings Aggregator Report (fetched from PostgreSQL `aggregated_rca_reports`)
"""

import json
import os
import sys
import time
from pathlib import Path
from uuid import UUID

import psycopg

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env", override=True)

from app.core.config import settings
from app.db import repositories
from app.db.database import SessionLocal
from app.workflow.graph import build_investigation_graph


def _fetch_aggregated_report(incident_id: str):
    db_url = os.getenv("DATABASE_URL") or settings.DATABASE_URL
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT report FROM aggregated_rca_reports WHERE incident_id = %s",
                (incident_id,),
            )
            row = cur.fetchone()
            return row[0] if row else None


def main() -> None:
    with SessionLocal() as db:
        incidents = repositories.list_incidents(db, limit=20)
        if not incidents:
            print("No incidents found in PostgreSQL.")
            return

        if len(sys.argv) > 1:
            target_id = UUID(sys.argv[1])
            chosen = repositories.get_incident(db, target_id)
            if not chosen:
                print(f"Incident {target_id} not found.")
                return
        else:
            print("\n=== Available Incidents ===")
            for idx, inc in enumerate(incidents, start=1):
                print(f"[{idx}] {inc.severity:<7} | {inc.affected_service:<18} | {inc.title}")
                print(f"    ID: {inc.incident_id}")
            choice = input(f"\nSelect incident number (1-{len(incidents)}, default 1): ").strip()
            idx = int(choice) - 1 if choice else 0
            chosen = incidents[idx]

        evs = repositories.list_evidence_for_incident(db, chosen.incident_id, limit=200)

    initial_state = {
        "incident_id": str(chosen.incident_id),
        "incident": {
            "incident_id": str(chosen.incident_id),
            "title": chosen.title,
            "original_text": chosen.original_text,
            "affected_service": chosen.affected_service,
            "severity": chosen.severity,
            "status": chosen.status,
            "started_at": chosen.started_at.isoformat() if chosen.started_at else None,
            "ended_at": chosen.ended_at.isoformat() if chosen.ended_at else None,
        },
        "evidences": [
            {
                "evidence_id": str(e.evidence_id),
                "incident_id": str(e.incident_id),
                "evidence_type": e.evidence_type,
                "source_type": e.source_type,
                "source_name": e.source_name,
                "source_record_id": e.source_record_id,
                "event_time": e.event_time.isoformat() if e.event_time else None,
                "excerpt": e.excerpt,
                "original_ref": e.original_ref,
                "payload": e.payload,
            }
            for e in evs
        ],
        "status": "received",
        "errors": [],
    }

    print(f"\n[*] Running full pipeline on: {chosen.title} ({chosen.incident_id})...")
    t0 = time.time()
    graph = build_investigation_graph()
    result = graph.invoke(initial_state)
    elapsed = round(time.time() - t0, 2)

    print(f"\n================ PIPELINE COMPLETED IN {elapsed}s ================")
    print("Workflow Status      :", result.get("status"))
    print("Orchestration Status :", result.get("orchestration_status"))
    print("Aggregation Status   :", result.get("aggregation_status"))

    cs = result.get("context_summary") or {}
    print("\n--- 1. CONTEXT SUMMARY ---")
    print("Readiness:", cs.get("readiness_verdict"))
    print("Sources  :", len(cs.get("available_evidence", [])), "| Key Observations:", len(cs.get("key_observations", [])))

    plan = result.get("orchestrator_plan") or {}
    tasks = plan.get("tasks", [])
    print(f"\n--- 2. ORCHESTRATOR TASKS ({len(tasks)} generated) ---")
    for t in tasks:
        role = (t.get("agent_role") or {}).get("role_name")
        title = (t.get("task") or {}).get("title")
        print(f"  - {t.get('task_id')} | {role} | {title}")

    findings = result.get("hypothesis_findings") or []
    print(f"\n--- 3. HYPOTHESIS AGENT FINDINGS ({len(findings)} returned) ---")
    for f in findings:
        print(
            f"  - {f.get('task_id')} | status={f.get('status')} | conf={f.get('confidence')} | "
            f"sup={len(f.get('supporting_evidence', []))} | contra={len(f.get('contradicting_evidence', []))}"
        )
        print(f"    Hypothesis: {f.get('hypothesis')}")

    print("\n--- 4. CONSOLIDATED RCA REPORT (from PostgreSQL) ---")
    if result.get("aggregation_status") == "completed":
        report = _fetch_aggregated_report(str(chosen.incident_id))
        if report:
            print(json.dumps(report, indent=2, default=str))
        else:
            print("Aggregation completed, but no row found in aggregated_rca_reports.")
    else:
        print("Aggregation failed in this run (aggregation_status =", result.get("aggregation_status"), ").")


if __name__ == "__main__":
    main()
