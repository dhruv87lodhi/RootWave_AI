"""Unit tests for Contradiction Agent Nodes 1 and 2 (mocked DB, Groq, and RAG)."""

from unittest.mock import MagicMock
from uuid import UUID

from app.services.groq_client import GroqClientError
from app.workflow.contradiction_agent import nodes
from app.workflow.contradiction_agent.graph import (
    _classify_retrieval_outcome,
    build_contradiction_agent_subgraph,
)


INCIDENT_ID = "11111111-2222-3333-4444-555555555555"


def _make_report(hypotheses=None):
    if hypotheses is None:
        hypotheses = [
            {
                "hypothesis_id": "H1",
                "hypothesis": "DB connection pool exhaustion caused checkout timeouts.",
                "reasoning": "Spike in pool wait errors preceded 504s.",
                "supporting_evidence": ["ev-1"],
                "contradicting_evidence": [],
                "evidence_gaps": ["Missing pg_stat_activity snapshot"],
                "source_task_ids": ["T1"],
            },
            {
                "hypothesis_id": "H2",
                "hypothesis": "Recent deployment v2.4 introduced a retry storm.",
                "reasoning": "Retry count jumped 8x right after rollout.",
                "supporting_evidence": [{"evidence_id": "ev-2", "service": "order-service"}],
                "contradicting_evidence": [],
                "evidence_gaps": [],
                "source_task_ids": ["T2"],
            },
        ]
    return {
        "incident_id": INCIDENT_ID,
        "investigation_summary": "Checkout latency spike.",
        "consolidated_hypotheses": hypotheses,
        "total_tasks": 2,
        "completed_tasks": 2,
        "failed_tasks": 0,
    }


def _mock_db_session(monkeypatch, *, row=None, execute_exc=None):
    mock_session = MagicMock()
    mock_result = MagicMock()
    mock_result.fetchone.return_value = row
    if execute_exc is not None:
        mock_session.execute.side_effect = execute_exc
    else:
        mock_session.execute.return_value = mock_result

    monkeypatch.setattr(nodes, "SessionLocal", lambda: mock_session)
    return mock_session


def _mock_env(monkeypatch, **vars_map):
    monkeypatch.setattr(nodes, "reload_env_if_changed", lambda: None)
    for key in (
        "CONTRADICTION_GROQ_API_KEY",
        "CONTRADICTION_GROQ_MODEL",
        "GROQ_API_KEY",
        "GROQ_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)
    for key, val in vars_map.items():
        monkeypatch.setenv(key, val)


# ---------------------------------------------------------------------------
# Node 1: generate_test_questions
# ---------------------------------------------------------------------------


def test_node1_loads_report_extracts_multiple_hypotheses_and_uses_dedicated_groq_key(
    monkeypatch,
):
    report = _make_report()
    mock_session = _mock_db_session(monkeypatch, row=(report,))
    _mock_env(
        monkeypatch,
        CONTRADICTION_GROQ_API_KEY="dedicated-key",
        CONTRADICTION_GROQ_MODEL="openai/gpt-oss-120b",
        GROQ_API_KEY="fallback-key",
        GROQ_MODEL="llama-3.3-70b-versatile",
    )

    captured_kwargs = {}

    def fake_call_groq_json(**kwargs):
        captured_kwargs.update(kwargs)
        # Deliberately return H2 before H1 and include _usage to verify ordering & stripping.
        return {
            "hypotheses": [
                {
                    "hypothesis_id": "H2",
                    "test_questions": ["Did retry rates rise on pods not running v2.4?"],
                    "search_queries": ["order-service retry v2.4"],
                    "required_claims": ["v2.4 increased retry volume"],
                },
                {
                    "hypothesis_id": "H1",
                    "test_questions": [
                        "Were DB connections below max_connections during timeouts?",
                        "Did non-checkout services also see pool exhaustion?",
                    ],
                    "search_queries": ["db pool exhaustion", "max_connections wait"],
                    "required_claims": ["Pool saturation preceded 504s"],
                },
            ],
            "_usage": {"total_tokens": 350},
        }

    monkeypatch.setattr(nodes, "call_groq_json", fake_call_groq_json)

    state = {
        "incident_id": INCIDENT_ID,
        "incident_window": {"from": "2026-01-01T10:00:00Z", "to": "2026-01-01T10:30:00Z"},
        "errors": ["pre-existing error"],
        "api_limit_warnings": ["pre-existing warning"],
    }
    out = nodes.generate_test_questions(state)

    assert "status" not in out
    assert len(out["hypotheses"]) == 2
    assert [h["hypothesis_id"] for h in out["hypotheses"]] == ["H1", "H2"]
    assert [q["hypothesis_id"] for q in out["test_questions"]] == ["H1", "H2"]
    assert len(out["test_questions"][0]["test_questions"]) == 2
    assert len(out["test_questions"][1]["test_questions"]) == 1
    assert captured_kwargs["api_key_override"] == "dedicated-key"
    assert captured_kwargs["model_override"] == "openai/gpt-oss-120b"
    assert out["errors"] == ["pre-existing error"]
    assert out["api_limit_warnings"] == ["pre-existing warning"]

    # Verify SQL query targeted aggregated_rca_reports and session was closed.
    sql_arg = mock_session.execute.call_args[0][0]
    params_arg = mock_session.execute.call_args[0][1]
    assert "aggregated_rca_reports" in str(sql_arg)
    assert params_arg == {"iid": INCIDENT_ID}
    mock_session.close.assert_called_once()


def test_node1_falls_back_to_default_groq_model_only(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(
        monkeypatch,
        CONTRADICTION_GROQ_API_KEY="dedicated-key",
        GROQ_MODEL="llama-3.3-70b-versatile",
    )

    captured_kwargs = {}

    def fake_call_groq_json(**kwargs):
        captured_kwargs.update(kwargs)
        return {
            "hypotheses": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": ["C1"],
                },
                {
                    "hypothesis_id": "H2",
                    "test_questions": ["Q2"],
                    "search_queries": ["SQ2"],
                    "required_claims": ["C2"],
                },
            ]
        }

    monkeypatch.setattr(nodes, "call_groq_json", fake_call_groq_json)
    out = nodes.generate_test_questions({"incident_id": INCIDENT_ID})

    assert "status" not in out
    assert captured_kwargs["api_key_override"] == "dedicated-key"
    assert captured_kwargs["model_override"] == "llama-3.3-70b-versatile"


def test_node1_missing_report_and_empty_hypotheses_fail_gracefully(monkeypatch):
    # Missing report
    mock_session = _mock_db_session(monkeypatch, row=None)
    out_missing = nodes.generate_test_questions(
        {"incident_id": INCIDENT_ID, "errors": ["prior"]}
    )
    assert out_missing["status"] == "FAILED"
    assert out_missing["errors"][0] == "prior"
    assert any("No aggregated RCA report" in e for e in out_missing["errors"])
    mock_session.close.assert_called_once()

    # Empty hypotheses
    mock_session_empty = _mock_db_session(monkeypatch, row=(_make_report([]),))
    out_empty = nodes.generate_test_questions({"incident_id": INCIDENT_ID})
    assert out_empty["status"] == "FAILED"
    assert out_empty["hypotheses"] == []
    assert any("no consolidated_hypotheses" in e for e in out_empty["errors"])
    mock_session_empty.close.assert_called_once()


def test_node1_db_error_closes_session_and_returns_failed(monkeypatch):
    mock_session = _mock_db_session(
        monkeypatch, execute_exc=RuntimeError("connection refused")
    )
    out = nodes.generate_test_questions({"incident_id": INCIDENT_ID})

    assert out["status"] == "FAILED"
    assert any("Database error" in e for e in out["errors"])
    mock_session.close.assert_called_once()


def test_node1_missing_dedicated_api_key_does_not_fallback_to_groq_api_key(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(monkeypatch, GROQ_API_KEY="shared-key-must-not-be-used")
    llm_spy = MagicMock()
    monkeypatch.setattr(nodes, "call_groq_json", llm_spy)

    out = nodes.generate_test_questions({"incident_id": INCIDENT_ID})
    assert out["status"] == "FAILED"
    assert len(out["hypotheses"]) == 2
    assert any("CONTRADICTION_GROQ_API_KEY" in e for e in out["errors"])
    llm_spy.assert_not_called()


def test_node1_groq_rate_limit_error_records_warning_and_error(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")

    def fake_fail(**kwargs):
        raise GroqClientError("Groq API returned 429: rate limit exceeded")

    monkeypatch.setattr(nodes, "call_groq_json", fake_fail)
    out = nodes.generate_test_questions(
        {"incident_id": INCIDENT_ID, "api_limit_warnings": ["old-warn"]}
    )

    assert out["status"] == "FAILED"
    assert any("429" in e for e in out["errors"])
    assert len(out["api_limit_warnings"]) == 2
    assert out["api_limit_warnings"][0] == "old-warn"
    assert "rate limit" in out["api_limit_warnings"][1].lower()


def test_node1_rejects_missing_or_unknown_hypothesis_ids(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")

    monkeypatch.setattr(
        nodes,
        "call_groq_json",
        lambda **kwargs: {
            "hypotheses": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": ["C1"],
                }
            ]
        },
    )
    out_missing_h2 = nodes.generate_test_questions({"incident_id": INCIDENT_ID})
    assert out_missing_h2["status"] == "FAILED"
    assert any("missing test questions" in e for e in out_missing_h2["errors"])

    monkeypatch.setattr(
        nodes,
        "call_groq_json",
        lambda **kwargs: {
            "hypotheses": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": ["C1"],
                },
                {
                    "hypothesis_id": "H99",
                    "test_questions": ["Q2"],
                    "search_queries": ["SQ2"],
                    "required_claims": ["C2"],
                },
            ]
        },
    )
    out_unknown = nodes.generate_test_questions({"incident_id": INCIDENT_ID})
    assert out_unknown["status"] == "FAILED"
    assert any("Unknown hypothesis_id" in e for e in out_unknown["errors"])


# ---------------------------------------------------------------------------
# Node 2: retrieve_counter_evidence
# ---------------------------------------------------------------------------


def test_node2_runs_all_queries_deduplicates_keeps_highest_score_and_collects_evidence_ids(
    monkeypatch,
):
    mock_session = _mock_db_session(monkeypatch)
    calls = []

    def fake_search_chunks(*, db, incident_id, query, filters=None, top_k=10):
        calls.append(
            {
                "db": db,
                "incident_id": incident_id,
                "query": query,
                "filters": filters,
                "top_k": top_k,
            }
        )
        if query == "Q1":
            return [
                {
                    "chunk_id": "c-1",
                    "incident_id": INCIDENT_ID,
                    "content": "DB pool at 40%",
                    "representation_type": "metric_anomaly",
                    "evidence_type": "metric",
                    "service": "db",
                    "time_range": None,
                    "similarity_score": 0.62,
                    "source_evidence_ids": ["ev-1", "ev-10"],
                    "metadata": {"source": "prometheus"},
                },
                {
                    "chunk_id": "c-no-src",
                    "incident_id": INCIDENT_ID,
                    "content": "Chunk without source_evidence_ids",
                    "representation_type": "log_cluster",
                    "evidence_type": "log",
                    "service": "api",
                    "time_range": None,
                    "similarity_score": 0.55,
                    "source_evidence_ids": [],
                    "metadata": {},
                },
            ]
        if query == "SQ1":
            return [
                {
                    "chunk_id": "c-1",
                    "incident_id": INCIDENT_ID,
                    "content": "DB pool at 40%",
                    "representation_type": "metric_anomaly",
                    "evidence_type": "metric",
                    "service": "db",
                    "time_range": None,
                    "similarity_score": 0.91,  # higher duplicate score must win
                    "source_evidence_ids": ["ev-1", "ev-10"],
                    "metadata": {"source": "prometheus"},
                }
            ]
        if query == "Q2":
            return [
                {
                    "chunk_id": "c-2",
                    "incident_id": INCIDENT_ID,
                    "content": "v2.4 rollout log",
                    "representation_type": "deployment_event",
                    "evidence_type": "deployment",
                    "service": "order-service",
                    "time_range": None,
                    "similarity_score": 0.84,
                    "source_evidence_ids": ["ev-10", "ev-20"],
                    "metadata": {"version": "v2.4"},
                }
            ]
        return []

    monkeypatch.setattr(nodes, "search_chunks", fake_search_chunks)

    state = {
        "incident_id": INCIDENT_ID,
        "test_questions": [
            {
                "hypothesis_id": "H1",
                "test_questions": ["Q1"],
                "search_queries": ["SQ1"],
                "required_claims": ["C1"],
            },
            {
                "hypothesis_id": "H2",
                "test_questions": ["Q2"],
                "search_queries": ["SQ2"],
                "required_claims": ["C2"],
            },
        ],
        "errors": ["earlier-err"],
    }
    out = nodes.retrieve_counter_evidence(state)

    assert "status" not in out
    assert _classify_retrieval_outcome(out) == "success"
    assert len(calls) == 4
    assert all(c["filters"] is None for c in calls)
    assert all(c["top_k"] == 5 for c in calls)
    assert all(c["incident_id"] == UUID(INCIDENT_ID) for c in calls)

    assert set(out["retrieved_chunks"].keys()) == {"H1", "H2"}
    h1_chunks = out["retrieved_chunks"]["H1"]
    assert len(h1_chunks) == 2
    assert h1_chunks[0]["chunk_id"] == "c-1"
    assert h1_chunks[0]["similarity_score"] == 0.91
    assert h1_chunks[0]["metadata"] == {"source": "prometheus"}

    # Unique original evidence IDs only — never chunk_id ("c-no-src").
    assert out["retrieved_evidence_ids"] == ["ev-1", "ev-10", "ev-20"]
    assert "c-no-src" not in out["retrieved_evidence_ids"]
    assert out["errors"] == ["earlier-err"]
    mock_session.close.assert_called_once()


def test_node2_handles_empty_rag_results(monkeypatch):
    mock_session = _mock_db_session(monkeypatch)
    monkeypatch.setattr(nodes, "search_chunks", lambda **kwargs: [])

    out = nodes.retrieve_counter_evidence(
        {
            "incident_id": INCIDENT_ID,
            "test_questions": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": [],
                }
            ],
        }
    )

    assert "status" not in out
    assert _classify_retrieval_outcome(out) == "success"
    assert out["retrieved_chunks"] == {"H1": []}
    assert out["retrieved_evidence_ids"] == []
    assert out["errors"] == []
    mock_session.close.assert_called_once()


def test_node2_continues_after_individual_query_failure(monkeypatch):
    mock_session = _mock_db_session(monkeypatch)

    def fake_search_chunks(*, db, incident_id, query, filters=None, top_k=10):
        if query == "Q1":
            raise RuntimeError("embedding timeout")
        return [
            {
                "chunk_id": "c-ok",
                "incident_id": INCIDENT_ID,
                "content": "Healthy latency on db-replica",
                "representation_type": "metric_anomaly",
                "evidence_type": "metric",
                "service": "db-replica",
                "time_range": None,
                "similarity_score": 0.77,
                "source_evidence_ids": ["ev-ok"],
                "metadata": {},
            }
        ]

    monkeypatch.setattr(nodes, "search_chunks", fake_search_chunks)

    out = nodes.retrieve_counter_evidence(
        {
            "incident_id": INCIDENT_ID,
            "test_questions": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": [],
                }
            ],
        }
    )

    assert "status" not in out
    assert _classify_retrieval_outcome(out) == "partial"
    assert len(out["retrieved_chunks"]["H1"]) == 1
    assert out["retrieved_evidence_ids"] == ["ev-ok"]
    assert any("embedding timeout" in e for e in out["errors"])
    mock_session.close.assert_called_once()


def test_node2_all_queries_failed_sets_status_failed(monkeypatch):
    mock_session = _mock_db_session(monkeypatch)
    monkeypatch.setattr(
        nodes,
        "search_chunks",
        MagicMock(side_effect=RuntimeError("db offline")),
    )

    out = nodes.retrieve_counter_evidence(
        {
            "incident_id": INCIDENT_ID,
            "test_questions": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": [],
                }
            ],
        }
    )

    assert out["status"] == "FAILED"
    assert _classify_retrieval_outcome(out) == "failed"
    assert out["retrieved_chunks"] == {"H1": []}
    assert out["retrieved_evidence_ids"] == []
    assert len(out["errors"]) == 2
    mock_session.close.assert_called_once()


def test_subgraph_runs_node1_then_node2_and_stops_on_node1_failure(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")
    monkeypatch.setattr(
        nodes,
        "call_groq_json",
        lambda **kwargs: {
            "hypotheses": [
                {
                    "hypothesis_id": "H1",
                    "test_questions": ["Q1"],
                    "search_queries": ["SQ1"],
                    "required_claims": ["C1"],
                },
                {
                    "hypothesis_id": "H2",
                    "test_questions": ["Q2"],
                    "search_queries": ["SQ2"],
                    "required_claims": ["C2"],
                },
            ]
        },
    )
    monkeypatch.setattr(
        nodes,
        "search_chunks",
        lambda **kwargs: [
            {
                "chunk_id": "c-1",
                "incident_id": INCIDENT_ID,
                "content": "evidence",
                "representation_type": "log_cluster",
                "evidence_type": "log",
                "service": "api",
                "time_range": None,
                "similarity_score": 0.8,
                "source_evidence_ids": ["ev-1"],
                "metadata": {},
            }
        ],
    )

    subgraph = build_contradiction_agent_subgraph()
    result = subgraph.invoke({"incident_id": INCIDENT_ID, "errors": [], "api_limit_warnings": []})

    assert "status" not in result
    assert _classify_retrieval_outcome(result) == "success"
    assert set(result["retrieved_chunks"].keys()) == {"H1", "H2"}
    assert result["retrieved_evidence_ids"] == ["ev-1"]

    # Node 1 failure must short-circuit Node 2.
    _mock_db_session(monkeypatch, row=None)
    rag_spy = MagicMock()
    monkeypatch.setattr(nodes, "search_chunks", rag_spy)
    failed_result = subgraph.invoke({"incident_id": INCIDENT_ID, "errors": [], "api_limit_warnings": []})

    assert failed_result["status"] == "FAILED"
    rag_spy.assert_not_called()
