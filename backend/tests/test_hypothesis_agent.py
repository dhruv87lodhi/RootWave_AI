
from unittest.mock import MagicMock, patch
import uuid

import pytest

from app.workflow.hypothesis_agent import (
    build_hypothesis_agent_subgraph,
    run_hypothesis_agent_task,
)
from app.workflow.hypothesis_agent.nodes import (
    context_receiver,
    evidence_mapper,
    hypothesis_generator,
    post_check,
    task_receiver,
)
from app.workflow.nodes import hypothesis_agent_execution, merge_findings
def test_evidence_mapper_with_supporting_evidence():

    state = {
        "task_id": "TASK-101",

        "candidate_hypotheses": [
            {
                "task_id": "TASK-101",
                "hypothesis": "Database connection pool exhausted",
                "reasoning": "Logs show repeated connection timeout errors.",
                "supporting_evidence": ["EV-101"],
                "contradicting_evidence": [],
                "evidence_gaps": []
            }
        ],

        "retrieved_evidence_ids": ["EV-101"],

        "retrieved_chunks": [
            {
                "chunk_id": "CHUNK-1",
                "source_evidence_ids": ["EV-101"],
                "content": "Database connection timeout detected.",
                "representation_type": "log",
                "evidence_type": "error",
                "service": "database",
                "time_range": "10:00-10:05",
                "similarity_score": 0.95,
                "metadata": {}
            }
        ]
    }

    result = evidence_mapper(state)

    mapped = result["mapped_finding"]

    assert mapped["task_id"] == "TASK-101"
    assert mapped["finding"] == "Database connection pool exhausted"

    assert len(mapped["supporting_evidence"]) == 1

    assert mapped["supporting_evidence"][0]["evidence_id"] == "EV-101"

    assert mapped["confidence"] == 0.67


def test_evidence_mapper_with_contradicting_evidence():

    state = {
        "task_id": "TASK-102",

        "candidate_hypotheses": [
            {
                "task_id": "TASK-102",
                "hypothesis": "Database connection pool exhausted",
                "reasoning": "Investigation found possible connection issues.",
                "supporting_evidence": [],
                "contradicting_evidence": ["EV-102"],
                "evidence_gaps": []
            }
        ],

        "retrieved_evidence_ids": ["EV-102"],

        "retrieved_chunks": [
            {
                "chunk_id": "CHUNK-2",
                "source_evidence_ids": ["EV-102"],
                "content": "Database connections are operating normally.",
                "representation_type": "log",
                "evidence_type": "info",
                "service": "database",
                "time_range": "10:00-10:05",
                "similarity_score": 0.90,
                "metadata": {}
            }
        ]
    }

    result = evidence_mapper(state)

    mapped = result["mapped_finding"]

    assert len(mapped["contradicting_evidence"]) == 1

    assert mapped["contradicting_evidence"][0]["evidence_id"] == "EV-102"

    assert mapped["confidence"] == 0.33


def test_evidence_mapper_with_missing_evidence():

    state = {
        "task_id": "TASK-103",

        "candidate_hypotheses": [
            {
                "task_id": "TASK-103",
                "hypothesis": "Database connection failure",
                "reasoning": "Possible database issue.",
                "supporting_evidence": ["EV-999"],
                "contradicting_evidence": [],
                "evidence_gaps": []
            }
        ],

        "retrieved_evidence_ids": ["EV-101"],

        "retrieved_chunks": [
            {
                "chunk_id": "CHUNK-1",
                "source_evidence_ids": ["EV-101"],
                "content": "Database is operational.",
                "metadata": {}
            }
        ]
    }

    with pytest.raises(ValueError, match="Supporting evidence not found"):
        evidence_mapper(state)


def test_post_check_with_valid_finding():

    state = {
        "task_id": "TASK-101",

        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-101",
            "finding": "Database connection pool exhausted",
            "reasoning": "Repeated connection timeout errors.",
            "supporting_evidence": [
                {
                    "evidence_id": "EV-101",
                    "content": "Database connection timeout detected."
                }
            ],
            "contradicting_evidence": [],
            "evidence_gaps": [],
            "confidence": 0.67
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is True
    assert result["post_check_errors"] == []
    assert result["status"] == "completed"
    assert len(result["hypothesis_findings"]) == 1

def test_post_check_with_task_id_mismatch():

    state = {
        "task_id": "TASK-101",

        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-999",
            "finding": "Database connection failure",
            "reasoning": "Connection timeout detected.",
            "supporting_evidence": [
                {
                    "evidence_id": "EV-101",
                    "content": "Connection timeout."
                }
            ],
            "contradicting_evidence": [],
            "evidence_gaps": [],
            "confidence": 0.67
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is False
    assert "Task ID mismatch." in result["post_check_errors"]
    assert result["status"] == "failed"
    assert result["hypothesis_findings"] == [] 



def test_post_check_with_overlapping_evidence():

    state = {
        "task_id": "TASK-101",
        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-101",
            "finding": "Database connection failure",
            "reasoning": "Database logs show errors.",

            "supporting_evidence": [
                {"evidence_id": "EV-101"}
            ],

            "contradicting_evidence": [
                {"evidence_id": "EV-101"}
            ],

            "evidence_gaps": [],
            "confidence": 0.5
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is False

    assert (
        "Same evidence cannot be both supporting and contradicting."
        in result["post_check_errors"]
    )

    assert result["status"] == "failed"
    assert result["hypothesis_findings"] == []


def test_post_check_with_invalid_evidence_id():

    state = {
        "task_id": "TASK-101",
        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-101",
            "finding": "Database connection failure",
            "reasoning": "Connection timeout detected.",

            "supporting_evidence": [
                {"evidence_id": "EV-999"}
            ],

            "contradicting_evidence": [],
            "evidence_gaps": [],
            "confidence": 0.67
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is False
    assert "Invalid evidence reference: EV-999" in result["post_check_errors"]
    assert result["status"] == "failed"
    assert result["hypothesis_findings"] == []


def test_post_check_with_missing_finding():

    state = {
        "task_id": "TASK-101",
        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-101",
            "finding": "",
            "reasoning": "Database connection issue.",

            "supporting_evidence": [
                {"evidence_id": "EV-101"}
            ],

            "contradicting_evidence": [],
            "evidence_gaps": [],
            "confidence": 0.67
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is False
    assert "Finding is missing." in result["post_check_errors"]
    assert result["status"] == "failed"
    assert result["hypothesis_findings"] == []  


def test_post_check_with_invalid_confidence():

    state = {
        "task_id": "TASK-101",
        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-101",
            "finding": "Database connection failure",
            "reasoning": "Connection timeout detected.",
            "supporting_evidence": [
                {"evidence_id": "EV-101"}
            ],
            "contradicting_evidence": [],
            "evidence_gaps": [],
            "confidence": 1.5
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is False
    assert "Confidence must be between 0 and 1." in result["post_check_errors"]
    assert result["status"] == "failed"
    assert result["hypothesis_findings"] == []



def test_post_check_with_invalid_confidence():

    state = {
        "task_id": "TASK-101",
        "retrieved_evidence_ids": ["EV-101"],

        "mapped_finding": {
            "task_id": "TASK-101",
            "finding": "Database connection failure",
            "reasoning": "Connection timeout detected.",

            "supporting_evidence": [
                {"evidence_id": "EV-101"}
            ],

            "contradicting_evidence": [],
            "evidence_gaps": [],
            "confidence": 1.5
        }
    }

    result = post_check(state)

    assert result["post_check_passed"] is False
    assert "Confidence must be between 0 and 1." in result["post_check_errors"]
    assert result["status"] == "failed"
    assert result["hypothesis_findings"] == []



def _sample_task(task_id: str = "TASK-001"):
    return {
        "task_id": task_id,
        "agent_role": {
            "role_name": "Kubernetes Configuration Investigator",
            "role_description": "Inspects ConfigMaps and pod crash events",
        },
        "task": {
            "title": "Investigate ConfigMap deployment change",
            "objective": "Determine if bad ConfigMap caused CrashLoopBackOff",
            "investigation_question": "Did a ConfigMap change trigger ConfigurationError?",
            "instructions": ["Query k8s logs", "Correlate with Jira hotfix"],
        },
        "investigation_scope": {
            "services": ["order-service"],
            "telemetry_types": ["application_logs", "ticket"],
            "time_window": "2026-10-24T09:15:00+05:30 to 2026-10-24T10:00:00+05:30",
            "focus_areas": ["ConfigMap", "CrashLoopBackOff"],
        },
    }


def _sample_incident_context(incident_id: str = None):
    return {
        "incident_id": incident_id or str(uuid.uuid4()),
        "title": "Order service CrashLoopBackOff following bad ConfigMap deployment",
        "severity": "SEV1",
        "affected_service": "order-service",
    }


def test_task_receiver_valid_and_scope_normalization():
    inc_id = str(uuid.uuid4())
    result = task_receiver(
        {
            "incident_context": _sample_incident_context(inc_id),
            "task": _sample_task("TASK-001"),
        }
    )

    assert result["incident_id"] == inc_id
    assert result["task_id"] == "TASK-001"
    assert result["role_name"] == "Kubernetes Configuration Investigator"
    assert result["task_title"] == "Investigate ConfigMap deployment change"
    assert result["rag_filters"]["services"] == ["order-service"]
    assert result["rag_filters"]["representation_types"] == ["log_cluster", "jira_summary"]
    assert result["rag_filters"]["time_range"] == {
        "from": "2026-10-24T09:15:00+05:30",
        "to": "2026-10-24T10:00:00+05:30",
    }


def test_task_receiver_validation_errors():
    with pytest.raises(ValueError, match="Task is missing"):
        task_receiver({"incident_context": _sample_incident_context(), "task": None})

    bad_task = _sample_task("")
    with pytest.raises(ValueError, match="Task ID is missing"):
        task_receiver({"incident_context": _sample_incident_context(), "task": bad_task})

    with pytest.raises(ValueError, match="Incident ID is missing"):
        task_receiver({"incident_context": {"title": "Outage"}, "task": _sample_task()})


def test_context_receiver_retrieves_deduplicates_and_falls_back():
    inc_id = str(uuid.uuid4())
    task = _sample_task("TASK-001")
    inc_ctx = _sample_incident_context(inc_id)
    step1 = task_receiver({"incident_context": inc_ctx, "task": task})

    chunk_a = {
        "chunk_id": "CHUNK-A",
        "incident_id": inc_id,
        "content": "Pod exited with ConfigurationError",
        "representation_type": "log_cluster",
        "evidence_type": "application_log",
        "service": "order-service",
        "time_range": None,
        "similarity_score": 0.91,
        "source_evidence_ids": ["EV-1", "EV-2"],
        "metadata": {},
    }
    chunk_b = {
        "chunk_id": "CHUNK-B",
        "incident_id": inc_id,
        "content": "HOTFIX-409 skipped peer review",
        "representation_type": "jira_summary",
        "evidence_type": "ticket",
        "service": "order-service",
        "time_range": None,
        "similarity_score": 0.85,
        "source_evidence_ids": ["EV-2", "EV-3"],
        "metadata": {},
    }

    mock_db = MagicMock()
    calls = []

    def fake_search_chunks(db, incident_id, query, filters=None, top_k=10):
        calls.append({"filters": filters, "query": query})
        # Simulate strict filter returning empty, then unfiltered fallback returning hits
        if filters is not None:
            return []
        return [chunk_a, chunk_b]

    with patch("app.workflow.hypothesis_agent.nodes.SessionLocal", return_value=mock_db), \
         patch("app.workflow.hypothesis_agent.nodes.search_chunks", side_effect=fake_search_chunks):
        step2 = context_receiver({"incident_context": inc_ctx, "task": task, **step1})

    assert mock_db.close.called
    assert any(c["filters"] is not None for c in calls)
    assert any(c["filters"] is None for c in calls)
    assert len(step2["rag_queries"]) >= 2
    assert [c["chunk_id"] for c in step2["retrieved_chunks"]] == ["CHUNK-A", "CHUNK-B"]
    assert step2["retrieved_evidence_ids"] == ["EV-1", "EV-2", "EV-3"]


def test_context_receiver_raises_when_no_chunks_found():
    inc_id = str(uuid.uuid4())
    task = _sample_task("TASK-001")
    inc_ctx = _sample_incident_context(inc_id)
    step1 = task_receiver({"incident_context": inc_ctx, "task": task})

    mock_db = MagicMock()
    with patch("app.workflow.hypothesis_agent.nodes.SessionLocal", return_value=mock_db), \
         patch("app.workflow.hypothesis_agent.nodes.search_chunks", return_value=[]):
        with pytest.raises(ValueError, match="No retrieved evidence chunks available"):
            context_receiver({"incident_context": inc_ctx, "task": task, **step1})

    assert mock_db.close.called


def test_hypothesis_generator_valid_and_guards(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("HYPOTHESIS_GROQ_MODEL", "llama-3.3-70b-versatile")

    state = {
        "task_id": "TASK-001",
        "task": _sample_task("TASK-001"),
        "incident_context": _sample_incident_context(),
        "retrieved_evidence_ids": ["EV-1", "EV-2"],
        "retrieved_chunks": [
            {"chunk_id": "C1", "source_evidence_ids": ["EV-1", "EV-2"], "content": "ConfigurationError"}
        ],
    }

    valid_llm = {
        "task_id": "TASK-001",
        "hypothesis": "Bad ConfigMap key deployed by HOTFIX-409 caused crashloop",
        "reasoning": "Logs show ConfigurationError right after HOTFIX-409",
        "supporting_evidence": ["EV-1"],
        "contradicting_evidence": [],
        "evidence_gaps": ["ConfigMap diff"],
        "_usage": {"total_tokens": 200},
    }

    with patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=valid_llm):
        out = hypothesis_generator(state)

    assert len(out["candidate_hypotheses"]) == 1
    assert out["candidate_hypotheses"][0]["task_id"] == "TASK-001"

    bad_id_llm = dict(valid_llm, task_id="WRONG-TASK")
    with patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=bad_id_llm):
        with pytest.raises(ValueError, match="Task ID mismatch"):
            hypothesis_generator(state)

    hallucinated_llm = dict(valid_llm, supporting_evidence=["EV-FAKE"])
    with patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=hallucinated_llm):
        with pytest.raises(ValueError, match="invalid evidence IDs"):
            hypothesis_generator(state)

    overlap_llm = dict(valid_llm, supporting_evidence=["EV-1"], contradicting_evidence=["EV-1"])
    with patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=overlap_llm):
        with pytest.raises(ValueError, match="both supporting and contradicting"):
            hypothesis_generator(state)


def test_hypothesis_agent_subgraph_end_to_end():
    inc_id = str(uuid.uuid4())
    task = _sample_task("TASK-001")
    inc_ctx = _sample_incident_context(inc_id)

    mock_db = MagicMock()
    chunks = [
        {
            "chunk_id": "CHUNK-1",
            "incident_id": inc_id,
            "content": "ConfigurationError in order-service pod",
            "representation_type": "log_cluster",
            "evidence_type": "application_log",
            "service": "order-service",
            "time_range": None,
            "similarity_score": 0.94,
            "source_evidence_ids": ["EV-101"],
            "metadata": {},
        }
    ]
    llm_payload = {
        "task_id": "TASK-001",
        "hypothesis": "Missing key in ConfigMap triggered ConfigurationError",
        "reasoning": "K8s logs report ConfigurationError on startup",
        "supporting_evidence": ["EV-101"],
        "contradicting_evidence": [],
        "evidence_gaps": [],
    }

    with patch("app.workflow.hypothesis_agent.nodes.SessionLocal", return_value=mock_db), \
         patch("app.workflow.hypothesis_agent.nodes.search_chunks", return_value=chunks), \
         patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=llm_payload):
        subgraph = build_hypothesis_agent_subgraph()
        final_state = subgraph.invoke({"incident_context": inc_ctx, "task": task})

    assert final_state["status"] == "completed"
    assert final_state["post_check_passed"] is True
    assert len(final_state["hypothesis_findings"]) == 1
    finding = final_state["hypothesis_findings"][0]
    assert finding["task_id"] == "TASK-001"
    assert finding["finding"] == "Missing key in ConfigMap triggered ConfigurationError"
    assert finding["hypothesis"] == "Missing key in ConfigMap triggered ConfigurationError"
    assert finding["confidence"] == 0.67


def test_hypothesis_agent_execution_propagates_completed_and_failed_to_merge():
    inc_id = str(uuid.uuid4())
    inc_ctx = _sample_incident_context(inc_id)
    task_ok = _sample_task("TASK-001")
    task_fail = _sample_task("TASK-002")

    mock_db = MagicMock()
    chunks = [
        {
            "chunk_id": "CHUNK-1",
            "incident_id": inc_id,
            "content": "ConfigurationError in order-service pod",
            "representation_type": "log_cluster",
            "evidence_type": "application_log",
            "service": "order-service",
            "time_range": None,
            "similarity_score": 0.94,
            "source_evidence_ids": ["EV-101"],
            "metadata": {},
        }
    ]
    llm_ok = {
        "task_id": "TASK-001",
        "hypothesis": "Bad ConfigMap caused crashloop",
        "reasoning": "Matched log cluster EV-101",
        "supporting_evidence": ["EV-101"],
        "contradicting_evidence": [],
        "evidence_gaps": [],
    }

    with patch("app.workflow.hypothesis_agent.nodes.SessionLocal", return_value=mock_db), \
         patch("app.workflow.hypothesis_agent.nodes.search_chunks", return_value=chunks), \
         patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=llm_ok):
        res_ok = hypothesis_agent_execution({"incident_context": inc_ctx, "task": task_ok})

    # Simulate failure when no chunks are found for task_fail
    with patch("app.workflow.hypothesis_agent.nodes.SessionLocal", return_value=mock_db), \
         patch("app.workflow.hypothesis_agent.nodes.search_chunks", return_value=[]):
        res_fail = run_hypothesis_agent_task(inc_ctx, task_fail)

    merged = merge_findings(
        {
            "pending_tasks": [],
            "running_tasks": [dict(task_ok, status="RUNNING"), dict(task_fail, status="RUNNING")],
            "completed_tasks": [],
            "failed_tasks": [],
            "hypothesis_findings": res_ok["hypothesis_findings"] + res_fail["hypothesis_findings"],
        }
    )

    assert [t["task_id"] for t in merged["completed_tasks"]] == ["TASK-001"]
    assert [t["task_id"] for t in merged["failed_tasks"]] == ["TASK-002"]
    assert merged["orchestration_status"] == "COMPLETED"


def test_hypothesis_api_key_rotation_and_429_fallback(monkeypatch):
    from app.services.groq_client import GroqClientError
    from app.workflow.hypothesis_agent.nodes import _resolve_hypothesis_api_keys

    monkeypatch.setenv("GROQ_API_KEY", "gsk_primary")
    monkeypatch.setenv("GROQ_API_KEY1", "gsk_worker_1")
    monkeypatch.setenv("GROQ_API_KEY2", "gsk_worker_2")
    monkeypatch.setenv("GROQ_API_KEY3", "<your_groq_api_key_3>")  # placeholder ignored
    monkeypatch.delenv("HYPOTHESIS_GROQ_API_KEY", raising=False)

    assert _resolve_hypothesis_api_keys("TASK-001") == ["gsk_worker_1", "gsk_worker_2", "gsk_primary"]
    assert _resolve_hypothesis_api_keys("TASK-002") == ["gsk_worker_2", "gsk_worker_1", "gsk_primary"]
    assert _resolve_hypothesis_api_keys("TASK-003") == ["gsk_worker_1", "gsk_worker_2", "gsk_primary"]

    # Now set all 3 dedicated keys and verify 429 on first key falls back to second
    monkeypatch.setenv("GROQ_API_KEY3", "gsk_worker_3")
    assert _resolve_hypothesis_api_keys("TASK-003")[0] == "gsk_worker_3"

    state = {
        "task_id": "TASK-001",
        "task": {"task_id": "TASK-001", "agent_role": {"role_name": "K8s"}, "task": {"title": "Check pods"}},
        "incident_context": {"incident_id": str(uuid.uuid4()), "title": "Outage"},
        "retrieved_evidence_ids": ["EV-1"],
        "retrieved_chunks": [{"chunk_id": "C1", "source_evidence_ids": ["EV-1"], "content": "CrashLoopBackOff"}],
    }
    valid_llm = {
        "task_id": "TASK-001",
        "hypothesis": "Bad config",
        "reasoning": "Matched EV-1",
        "supporting_evidence": ["EV-1"],
        "contradicting_evidence": [],
        "evidence_gaps": [],
    }

    with patch(
        "app.workflow.hypothesis_agent.nodes.call_groq_json",
        side_effect=[GroqClientError("Groq API returned 429: TPM limit"), valid_llm],
    ) as mock_groq:
        out = hypothesis_generator(state)

    assert out["candidate_hypotheses"][0]["task_id"] == "TASK-001"
    assert mock_groq.call_count == 2
    assert mock_groq.call_args_list[0].kwargs["api_key_override"] == "gsk_worker_1"
    assert mock_groq.call_args_list[1].kwargs["api_key_override"] == "gsk_worker_2"

    # Verify 401 invalid API key on dedicated key also fails over to next key
    with patch(
        "app.workflow.hypothesis_agent.nodes.call_groq_json",
        side_effect=[GroqClientError("Groq API returned 401: Invalid API Key"), valid_llm],
    ) as mock_groq_401:
        out_401 = hypothesis_generator(state)

    assert out_401["candidate_hypotheses"][0]["task_id"] == "TASK-001"
    assert mock_groq_401.call_count == 2


def test_hypothesis_generator_recovers_single_char_uuid_slip(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    real_uuid = "5e75e38e-fc34-41bd-a130-97828c5813c9"
    other_uuid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    state = {
        "task_id": "TASK-002",
        "task": _sample_task("TASK-002"),
        "incident_context": _sample_incident_context(),
        "retrieved_evidence_ids": [real_uuid, other_uuid],
        "retrieved_chunks": [
            {"chunk_id": "C1", "source_evidence_ids": [real_uuid, other_uuid], "content": "Deploy audit"}
        ],
    }

    # Dropped trailing character (35-char prefix) must uniquely resolve to real_uuid
    truncated_llm = {
        "task_id": "TASK-002",
        "hypothesis": "Skipped peer review",
        "reasoning": "Audit log matches",
        "supporting_evidence": ["5e75e38e-fc34-41bd-a130-97828c5813c"],
        "contradicting_evidence": [],
        "evidence_gaps": [],
    }
    with patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=truncated_llm):
        out = hypothesis_generator(state)
    assert out["candidate_hypotheses"][0]["supporting_evidence"] == [real_uuid]

    # Truly hallucinated short or unrelated IDs must still raise
    bad_llm = dict(truncated_llm, supporting_evidence=["5e75e38e-0000-0000-0000-000000000000"])
    with patch("app.workflow.hypothesis_agent.nodes.call_groq_json", return_value=bad_llm):
        with pytest.raises(ValueError, match="invalid evidence IDs"):
            hypothesis_generator(state)
