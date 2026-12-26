import io
import json
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.routes import evidence as evidence_route
from app.db.database import get_db
from app.main import app
from app.services.evidence_normalizer import (
    EVIDENCE_CATEGORIES,
    EVIDENCE_NORMALIZERS,
    normalize_application_log,
    normalize_deployment_log,
    normalize_evidence_by_type,
    normalize_generic,
    normalize_jira_ticket,
    normalize_metric,
    normalize_slack_message,
)


def test_registry_covers_all_categories():
    assert set(EVIDENCE_CATEGORIES) == {
        "ticket",
        "slack_message",
        "application_log",
        "metric",
        "deployment_log",
        "generic",
    }
    assert set(EVIDENCE_NORMALIZERS.keys()) == set(EVIDENCE_CATEGORIES)


def test_normalize_jira_ticket():
    incident_id = uuid4()
    raw = {
        "key": "INC-4401",
        "created_at": "2026-11-18T14:15:25Z",
        "service": "checkout-service",
        "priority": "High",
        "summary": "checkout-service CrashLoopBackOff",
        "source_name": "jira_tickets.json",
    }
    ev = normalize_jira_ticket(raw, incident_id=incident_id)
    assert ev.evidence_type == "ticket"
    assert ev.source_record_id == "INC-4401"
    assert ev.payload["issue_key"] == "INC-4401"
    assert ev.source_name == "jira_tickets.json"
    assert ev.excerpt == "checkout-service CrashLoopBackOff"
    assert ev.event_time == datetime(2026, 11, 18, 14, 15, 25, tzinfo=timezone.utc)


def test_normalize_slack_message_numeric_ts():
    raw = {
        "channel": "#inc-checkout-sev2",
        "thread_ts": "1731939330.000100",
        "user": "rahul.oncall",
        "message": "Switching to production namespace",
        "ts": "1731939330.000100",
        "source_name": "slack_messages.json",
    }
    ev = normalize_slack_message(raw)
    assert ev.evidence_type == "slack_message"
    assert ev.source_record_id == "1731939330.000100"
    assert ev.source_name == "slack_messages.json"
    assert ev.excerpt == "Switching to production namespace"
    assert ev.event_time is not None
    assert ev.event_time.tzinfo == timezone.utc
    assert ev.payload["channel"] == "#inc-checkout-sev2"
    assert ev.payload["user"] == "rahul.oncall"


def test_normalize_application_log_parses_raw_line():
    line = (
        "2026-10-25 11:15:10.450 ERROR [payment-gateway-service,trace_id=8a7c1029e,span_id=12a4] "
        "Outbound HTTPS call failed: SSLError"
    )
    ev = normalize_application_log(
        {"excerpt": line, "source_name": "app_tls_errors.log", "payload": {"raw_line": line}}
    )
    assert ev.evidence_type == "application_log"
    assert ev.event_time == datetime(2026, 10, 25, 11, 15, 10, 450000)
    assert ev.source_record_id == "8a7c1029e"
    assert ev.payload["level"] == "ERROR"
    assert ev.payload["service"] == "payment-gateway-service"
    assert ev.payload["span_id"] == "12a4"


def test_normalize_metric_coerces_value_and_synthesizes_excerpt():
    raw = {
        "timestamp": "2026-11-18T14:13:00Z",
        "service": "api-gateway",
        "metric_name": "http_503_rate",
        "value": "81.6",
        "unit": "percent",
        "source_name": "metrics.csv",
    }
    ev = normalize_metric(raw)
    assert ev.evidence_type == "metric"
    assert ev.payload["metric_name"] == "http_503_rate"
    assert ev.payload["value"] == 81.6
    assert isinstance(ev.payload["value"], float)
    assert ev.excerpt == "http_503_rate=81.6 percent"


def test_normalize_metric_preserves_custom_prometheus_fields():
    raw = {
        "metric_name": "container_memory_working_set_bytes",
        "service": "inventory-sync-service",
        "timestamp": "2026-10-26T10:30:00+05:30",
        "message": "Memory increased by 370MB",
        "active_db_connections": 68,
        "source_name": "prometheus_leak_metrics.json",
    }
    ev = normalize_metric(raw)
    assert ev.evidence_type == "metric"
    assert ev.excerpt == "Memory increased by 370MB"
    assert ev.payload["active_db_connections"] == 68
    assert "value" not in ev.payload


def test_normalize_deployment_log_pr_and_merged_at():
    raw = {
        "pr_number": 842,
        "title": "feat: batch process inventory ledger updates",
        "author": "dev_kevin@company.com",
        "merged_at": "2026-10-26T09:45:00+05:30",
        "commit_hash": "e8a931c4f92",
        "summary": "Loops over 50k records calling engine.connect() without close()",
        "source_name": "github_pr.json",
    }
    ev = normalize_deployment_log(raw)
    assert ev.evidence_type == "deployment_log"
    assert ev.source_record_id == "PR-842"
    assert ev.excerpt == "Loops over 50k records calling engine.connect() without close()"
    assert ev.event_time is not None
    assert ev.payload["commit_hash"] == "e8a931c4f92"


def test_normalize_generic_overrides_heuristic():
    raw = {"level": "ERROR", "message": "Custom blob", "reliability_score": 0}
    ev = normalize_generic(raw)
    assert ev.evidence_type == "generic"
    assert ev.reliability_score == Decimal("0")


def test_normalize_evidence_by_type_fallback_and_validation():
    auto_ev = normalize_evidence_by_type({"level": "WARN", "message": "hi"}, file_type=None)
    assert auto_ev.evidence_type == "application_log"

    explicit_ev = normalize_evidence_by_type(
        {"level": "WARN", "message": "hi"}, file_type="generic"
    )
    assert explicit_ev.evidence_type == "generic"

    with pytest.raises(ValueError, match="Unsupported evidence file type"):
        normalize_evidence_by_type({"message": "hi"}, file_type="unknown_kind")


def test_upload_route_dispatches_per_file_types(monkeypatch):
    incident_id = uuid4()
    captured = []

    def fake_get_db():
        yield object()

    def fake_get_incident(db, iid):
        return SimpleNamespace(incident_id=iid)

    def fake_create_batch(db, iid, items, deduplicate=True):
        captured.extend(items)
        now = datetime.now(timezone.utc)
        created = [
            SimpleNamespace(
                evidence_id=uuid4(),
                incident_id=iid,
                ingested_at=now,
                **item.model_dump(exclude={"incident_id"}),
            )
            for item in items
        ]
        return created, 0

    app.dependency_overrides[get_db] = fake_get_db
    monkeypatch.setattr(evidence_route.repositories, "get_incident", fake_get_incident)
    monkeypatch.setattr(evidence_route.repositories, "create_evidence_batch", fake_create_batch)

    try:
        client = TestClient(app)
        files = [
            ("files", ("file_a.json", io.BytesIO(json.dumps({"key": "BUG-1", "summary": "Oops"}).encode()), "application/json")),
            ("files", ("file_b.json", io.BytesIO(json.dumps({"pr_number": 99, "title": "Hotfix"}).encode()), "application/json")),
            ("files", ("file_c.txt", io.BytesIO(b"2026-10-25 11:15:10.450 ERROR [svc,trace_id=t1] boom\n"), "text/plain")),
        ]
        data = {"evidence_types": ["ticket", "deployment_log", "application_log"]}

        res = client.post(f"/api/incidents/{incident_id}/evidence", files=files, data=data)
        assert res.status_code == 201
        body = res.json()
        assert body["inserted_count"] == 3
        assert [it.evidence_type for it in captured] == [
            "ticket",
            "deployment_log",
            "application_log",
        ]
        assert captured[0].source_record_id == "BUG-1"
        assert captured[1].source_record_id == "PR-99"
        assert captured[2].source_record_id == "t1"

        # Mismatched count -> 400
        res_mismatch = client.post(
            f"/api/incidents/{incident_id}/evidence",
            files=files,
            data={"evidence_types": ["ticket"]},
        )
        assert res_mismatch.status_code == 400

        # Invalid category -> 400
        res_invalid = client.post(
            f"/api/incidents/{incident_id}/evidence",
            files=[files[0]],
            data={"evidence_types": ["not_a_real_type"]},
        )
        assert res_invalid.status_code == 400
    finally:
        app.dependency_overrides.clear()
