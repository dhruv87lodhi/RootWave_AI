from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import re
from typing import Any, Callable, Dict, List, Optional, Tuple
from uuid import UUID

from app.schemas.evidence import EvidenceCreate, EvidenceSourceType

EVIDENCE_CATEGORIES: Tuple[str, ...] = (
    "ticket",
    "slack_message",
    "application_log",
    "metric",
    "deployment_log",
    "generic",
)

KNOWN_TOP_LEVEL_FIELDS = {
    "evidence_id",
    "incident_id",
    "evidence_type",
    "source_type",
    "source_name",
    "source_record_id",
    "event_time",
    "ingested_at",
    "excerpt",
    "original_ref",
    "content_hash",
    "reliability_score",
    "payload",
}

TIMESTAMP_CANDIDATE_KEYS = [
    "event_time",
    "timestamp",
    "time",
    "@timestamp",
    "datetime",
    "created_at",
    "occurred_at",
]

EXCERPT_CANDIDATE_KEYS = [
    "excerpt",
    "message",
    "log",
    "summary",
    "description",
    "text",
    "body",
    "content",
    "query",
    "error",
    "event",
]

SOURCE_NAME_CANDIDATE_KEYS = [
    "source_name",
    "source",
    "system",
    "service",
    "service_name",
    "app",
    "application",
]

RECORD_ID_CANDIDATE_KEYS = [
    "source_record_id",
    "id",
    "record_id",
    "issue_key",
    "trace_id",
    "event_id",
    "commit",
    "span_id",
]

REF_CANDIDATE_KEYS = [
    "original_ref",
    "url",
    "link",
    "ref",
    "uri",
    "permalink",
]


def _parse_event_time(raw_val: Any) -> Optional[datetime]:
    if raw_val is None:
        return None
    if isinstance(raw_val, datetime):
        return raw_val

    if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        # Support unix timestamps in seconds or milliseconds
        if raw_val > 1e11:  # Milliseconds
            raw_val = raw_val / 1000.0
        try:
            return datetime.fromtimestamp(raw_val, tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None

    if isinstance(raw_val, str) and raw_val.strip():
        val = raw_val.strip()
        # Support numeric unix timestamp strings (e.g. Slack thread_ts / ts)
        if re.fullmatch(r"\d+(\.\d+)?", val):
            try:
                num = float(val)
                if num > 1e11:
                    num = num / 1000.0
                return datetime.fromtimestamp(num, tz=timezone.utc)
            except (ValueError, OverflowError, OSError):
                return None
        # Handle ISO format including 'Z'
        if val.endswith("Z"):
            val = val[:-1] + "+00:00"
        try:
            return datetime.fromisoformat(val)
        except ValueError:
            # Handle common space-separated log timestamps: "YYYY-MM-DD HH:MM:SS(.mmm)"
            if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", val):
                try:
                    return datetime.fromisoformat(val.replace(" ", "T", 1))
                except ValueError:
                    return None
            return None

    return None


def _ensure_dict(raw_data: Any) -> Dict[str, Any]:
    if not isinstance(raw_data, dict):
        return {"raw_content": str(raw_data)}
    return raw_data


def _build_payload(raw_data: Dict[str, Any]) -> Dict[str, Any]:
    existing_payload = raw_data.get("payload")
    payload: Dict[str, Any] = {}
    if isinstance(existing_payload, dict):
        payload.update(existing_payload)

    for k, v in raw_data.items():
        if k not in KNOWN_TOP_LEVEL_FIELDS:
            payload[k] = v
    return payload


def _extract_first_str(data: Dict[str, Any], keys: List[str]) -> Optional[str]:
    for key in keys:
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _extract_first_id(data: Dict[str, Any], keys: List[str]) -> Optional[str]:
    for key in keys:
        val = data.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def _extract_first_time(data: Dict[str, Any], keys: List[str]) -> Optional[datetime]:
    for key in keys:
        if key in data and data[key] is not None:
            parsed = _parse_event_time(data[key])
            if parsed:
                return parsed
    return None


def _extract_reliability_score(raw_data: Dict[str, Any]) -> Optional[Decimal]:
    raw_score = None
    for key in ("reliability_score", "confidence", "score"):
        if raw_data.get(key) is not None:
            raw_score = raw_data[key]
            break
    if raw_score is None:
        return None
    try:
        score_dec = Decimal(str(raw_score))
        if Decimal("0") <= score_dec <= Decimal("1"):
            return score_dec
    except Exception:
        return None
    return None


def _finalize_evidence(
    raw_data: Dict[str, Any],
    *,
    incident_id: Optional[UUID],
    evidence_type: str,
    payload: Dict[str, Any],
    event_time: Optional[datetime],
    excerpt: Optional[str],
    source_name: Optional[str],
    source_record_id: Optional[str],
    original_ref: Optional[str],
) -> EvidenceCreate:
    source_type = _infer_source_type(raw_data)
    reliability_score = _extract_reliability_score(raw_data)

    if not excerpt and "raw_content" in payload:
        excerpt = str(payload["raw_content"])[:300]

    content_hash = raw_data.get("content_hash")
    if not content_hash or not isinstance(content_hash, str):
        content_hash = compute_content_hash(raw_data)

    return EvidenceCreate(
        incident_id=incident_id,
        evidence_type=evidence_type,
        source_type=source_type,
        source_name=source_name,
        source_record_id=source_record_id,
        event_time=event_time,
        excerpt=excerpt,
        original_ref=original_ref,
        content_hash=content_hash,
        reliability_score=reliability_score,
        payload=payload,
    )


def _infer_evidence_type(data: Dict[str, Any]) -> str:
    # Check if explicit evidence_type provided
    raw_type = data.get("evidence_type")
    if isinstance(raw_type, str) and raw_type.strip():
        return raw_type.strip()

    # Heuristic checks based on fields present in the raw data
    keys = {k.lower() for k in data.keys()}

    if any(k in keys for k in ("level", "loglevel", "log_level", "stack", "stack_trace", "traceback")):
        return "application_log"
    if any(k in keys for k in ("metric", "metrics", "metric_name", "value", "unit", "gauge")):
        return "metric"
    if any(k in keys for k in ("ticket", "issue_key", "jira", "priority", "assignee", "reporter")):
        return "ticket"
    if any(k in keys for k in ("channel", "slack", "sender", "author", "user")):
        return "slack_message"
    if any(k in keys for k in ("deployment", "commit", "deploy", "image_tag", "build_id")):
        return "deployment_log"

    return "generic"


def _infer_source_type(data: Dict[str, Any]) -> EvidenceSourceType:
    raw_src = data.get("source_type")
    if isinstance(raw_src, str):
        upper = raw_src.strip().upper()
        if upper in ("UPLOAD", "INTEGRATION"):
            return upper  # type: ignore

    return "UPLOAD"


def compute_content_hash(data: Dict[str, Any]) -> str:
    """Computes a deterministic SHA-256 hash for raw evidence content."""
    raw_bytes = json.dumps(data, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw_bytes).hexdigest()


_RAW_LOG_PATTERN = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+"
    r"(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\b\s*"
    r"(?:\[(?P<meta>[^\]]+)\])?\s*(?P<msg>.*)$",
    re.IGNORECASE,
)


def _parse_raw_log_line(line: str) -> Dict[str, Any]:
    """Extract timestamp, level, service, trace/span IDs from common plain-text log lines."""
    match = _RAW_LOG_PATTERN.match(line.strip())
    if not match:
        return {}
    extracted: Dict[str, Any] = {
        "event_time": _parse_event_time(match.group("ts").replace(",", ".")),
        "level": match.group("level").upper(),
    }
    meta = match.group("meta")
    if meta:
        parts = [p.strip() for p in meta.split(",") if p.strip()]
        for part in parts:
            if "=" in part:
                k, v = part.split("=", 1)
                extracted[k.strip().lower()] = v.strip()
            elif "service" not in extracted:
                extracted["service"] = part
    msg = (match.group("msg") or "").strip()
    if msg:
        extracted["message"] = msg
    return extracted


def normalize_jira_ticket(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Normalize Jira ticket / change-request / issue comment records."""
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)

    issue_key = _extract_first_id(
        data, ["issue_key", "key", "ticket_id", "ticket", "source_record_id", "id"]
    )
    if issue_key and "issue_key" not in payload:
        payload["issue_key"] = issue_key

    event_time = _extract_first_time(
        data, ["event_time", "timestamp", "created_at", "updated_at", "created", "updated", "time"]
    )
    excerpt = _extract_first_str(
        data, ["excerpt", "summary", "title", "description", "comment", "message", "body", "text"]
    )
    source_name = _extract_first_str(
        data, ["source_name", "project", "service", "service_name", "component", "source", "system"]
    )
    source_record_id = _extract_first_id(
        data, ["source_record_id", "issue_key", "key", "ticket_id", "ticket", "id", "record_id"]
    )
    original_ref = _extract_first_str(data, REF_CANDIDATE_KEYS)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type="ticket",
        payload=payload,
        event_time=event_time,
        excerpt=excerpt,
        source_name=source_name,
        source_record_id=source_record_id,
        original_ref=original_ref,
    )


def normalize_slack_message(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Normalize Slack incident channel / thread message records."""
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)

    event_time = _extract_first_time(
        data, ["event_time", "timestamp", "ts", "created_at", "time", "datetime"]
    )
    excerpt = _extract_first_str(
        data, ["excerpt", "message", "text", "body", "content", "summary"]
    )
    source_name = _extract_first_str(
        data, ["source_name", "channel", "channel_name", "service", "service_name", "source", "system"]
    )
    source_record_id = _extract_first_id(
        data, ["source_record_id", "message_id", "thread_ts", "ts", "id", "event_id"]
    )
    original_ref = _extract_first_str(data, REF_CANDIDATE_KEYS)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type="slack_message",
        payload=payload,
        event_time=event_time,
        excerpt=excerpt,
        source_name=source_name,
        source_record_id=source_record_id,
        original_ref=original_ref,
    )


def normalize_application_log(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Normalize structured (JSON/JSONL) or plain-text application log records."""
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)

    raw_line = payload.get("raw_line") or data.get("excerpt")
    parsed_line = (
        _parse_raw_log_line(raw_line)
        if isinstance(raw_line, str) and not data.get("level") and not data.get("timestamp")
        else {}
    )
    if parsed_line:
        if "level" in parsed_line and "level" not in payload:
            payload["level"] = parsed_line["level"]
        if "service" in parsed_line and "service" not in payload:
            payload["service"] = parsed_line["service"]
        if "trace_id" in parsed_line and "trace_id" not in payload:
            payload["trace_id"] = parsed_line["trace_id"]
        if "span_id" in parsed_line and "span_id" not in payload:
            payload["span_id"] = parsed_line["span_id"]

    event_time = _extract_first_time(data, TIMESTAMP_CANDIDATE_KEYS) or parsed_line.get("event_time")
    excerpt = _extract_first_str(
        data, ["excerpt", "message", "log", "error", "body", "text", "summary", "event"]
    )
    source_name = _extract_first_str(
        data, ["source_name", "service", "service_name", "app", "application", "source", "system"]
    ) or parsed_line.get("service")
    source_record_id = _extract_first_id(
        data, ["source_record_id", "trace_id", "span_id", "request_id", "event_id", "id", "record_id"]
    ) or parsed_line.get("trace_id") or parsed_line.get("span_id")
    original_ref = _extract_first_str(data, REF_CANDIDATE_KEYS)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type="application_log",
        payload=payload,
        event_time=event_time,
        excerpt=excerpt,
        source_name=source_name,
        source_record_id=source_record_id,
        original_ref=original_ref,
    )


def normalize_metric(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Normalize time-series metric records (CSV / Datadog / Prometheus JSON)."""
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)

    metric_name = _extract_first_str(
        data, ["metric_name", "metric", "name", "series", "kpi"]
    )
    if metric_name and "metric_name" not in payload:
        payload["metric_name"] = metric_name

    # Coerce numeric metric value to float in payload so statistical preprocessing works cleanly
    raw_val = None
    for key in ("value", "val", "avg", "max", "p95", "p99"):
        if data.get(key) is not None and data.get(key) != "":
            raw_val = data[key]
            break
    if raw_val is not None and not isinstance(raw_val, bool):
        try:
            num_val = float(raw_val)
            if math.isfinite(num_val):
                payload["value"] = num_val
        except (TypeError, ValueError):
            pass

    event_time = _extract_first_time(data, TIMESTAMP_CANDIDATE_KEYS)
    excerpt = _extract_first_str(
        data, ["excerpt", "message", "summary", "description", "text"]
    )
    if not excerpt and metric_name:
        if "value" in payload:
            unit = payload.get("unit") or data.get("unit") or ""
            unit_suffix = f" {unit}" if unit else ""
            excerpt = f"{metric_name}={payload['value']}{unit_suffix}"
        else:
            excerpt = metric_name

    source_name = _extract_first_str(
        data, ["source_name", "service", "service_name", "host", "source", "system", "app"]
    )
    source_record_id = _extract_first_id(
        data, ["source_record_id", "metric_id", "series_id", "id", "record_id", "event_id"]
    )
    original_ref = _extract_first_str(data, REF_CANDIDATE_KEYS)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type="metric",
        payload=payload,
        event_time=event_time,
        excerpt=excerpt,
        source_name=source_name,
        source_record_id=source_record_id,
        original_ref=original_ref,
    )


def normalize_deployment_log(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Normalize deployment, release, GitHub PR, and commit event records."""
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)

    event_time = _extract_first_time(
        data,
        [
            "event_time",
            "timestamp",
            "deployed_at",
            "merged_at",
            "committed_at",
            "created_at",
            "updated_at",
            "time",
        ],
    )
    excerpt = _extract_first_str(
        data, ["excerpt", "message", "summary", "title", "description", "diff", "body", "text"]
    )
    source_name = _extract_first_str(
        data, ["source_name", "service", "service_name", "repo", "repository", "source", "system"]
    )

    source_record_id = _extract_first_id(
        data, ["source_record_id", "deployment_id", "build_id", "release_id"]
    )
    if not source_record_id and data.get("pr_number") is not None:
        pr_str = str(data["pr_number"]).strip()
        if pr_str:
            source_record_id = pr_str if pr_str.upper().startswith("PR-") else f"PR-{pr_str}"
    if not source_record_id:
        source_record_id = _extract_first_id(
            data, ["commit_hash", "commit", "sha", "id", "record_id", "event_id"]
        )

    original_ref = _extract_first_str(data, REF_CANDIDATE_KEYS)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type="deployment_log",
        payload=payload,
        event_time=event_time,
        excerpt=excerpt,
        source_name=source_name,
        source_record_id=source_record_id,
        original_ref=original_ref,
    )


def normalize_generic(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Normalize any other unstructured or custom telemetry record as 'generic'."""
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type="generic",
        payload=payload,
        event_time=_extract_first_time(data, TIMESTAMP_CANDIDATE_KEYS),
        excerpt=_extract_first_str(data, EXCERPT_CANDIDATE_KEYS),
        source_name=_extract_first_str(data, SOURCE_NAME_CANDIDATE_KEYS),
        source_record_id=_extract_first_id(data, RECORD_ID_CANDIDATE_KEYS),
        original_ref=_extract_first_str(data, REF_CANDIDATE_KEYS),
    )


EvidenceNormalizerFn = Callable[[Dict[str, Any], Optional[UUID]], EvidenceCreate]

EVIDENCE_NORMALIZERS: Dict[str, EvidenceNormalizerFn] = {
    "ticket": normalize_jira_ticket,
    "slack_message": normalize_slack_message,
    "application_log": normalize_application_log,
    "metric": normalize_metric,
    "deployment_log": normalize_deployment_log,
    "generic": normalize_generic,
}


def normalize_evidence_by_type(
    raw_data: Dict[str, Any],
    file_type: Optional[str] = None,
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """Dispatch normalization by explicit file_type category, or auto-infer when omitted."""
    if not file_type or not str(file_type).strip():
        return normalize_evidence_dict(raw_data, incident_id=incident_id)

    normalized_type = str(file_type).strip().lower()
    normalizer = EVIDENCE_NORMALIZERS.get(normalized_type)
    if normalizer is None:
        allowed = ", ".join(EVIDENCE_CATEGORIES)
        raise ValueError(
            f"Unsupported evidence file type '{file_type}'. Allowed values: {allowed}"
        )
    return normalizer(raw_data, incident_id=incident_id)


def normalize_evidence_dict(
    raw_data: Dict[str, Any],
    incident_id: Optional[UUID] = None,
) -> EvidenceCreate:
    """
    Auto-inferring normalizer (used when no explicit file_type is supplied).
    - Extracts known metadata (event_time, excerpt, source_record_id, etc.) using heuristics.
    - Captures all unexpected/unknown fields into the 'payload' JSONB dictionary.
    - Computes a deterministic content_hash for deduplication.
    - Defaults source_type to 'UPLOAD'.
    """
    data = _ensure_dict(raw_data)
    payload = _build_payload(data)
    evidence_type = _infer_evidence_type(data)

    return _finalize_evidence(
        data,
        incident_id=incident_id,
        evidence_type=evidence_type,
        payload=payload,
        event_time=_extract_first_time(data, TIMESTAMP_CANDIDATE_KEYS),
        excerpt=_extract_first_str(data, EXCERPT_CANDIDATE_KEYS),
        source_name=_extract_first_str(data, SOURCE_NAME_CANDIDATE_KEYS),
        source_record_id=_extract_first_id(data, RECORD_ID_CANDIDATE_KEYS),
        original_ref=_extract_first_str(data, REF_CANDIDATE_KEYS),
    )
