"""Unit tests for Contradiction Agent Nodes 1, 2, and 3 (mocked DB, Groq, and RAG)."""

from types import SimpleNamespace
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


def _fake_groq_full_pipeline(**kwargs):
    prompt = kwargs.get("user_prompt", "")
    if "EVALUATION INPUTS:" in prompt:
        return {
            "evaluations": [
                {
                    "hypothesis_id": "H2",
                    "verdict": "CONTRADICTED",
                    "claims_verified": [],
                    "claims_contradicted": ["C2"],
                    "contradictions_found": ["No retry spike observed in retrieved chunks."],
                    "supporting_evidence_ids": [],
                    "contradicting_evidence_ids": ["ev-1"],
                    "strength_score": 0.2,
                    "contradiction_score": 0.9,
                    "summary": "Counter-evidence contradicts H2.",
                },
                {
                    "hypothesis_id": "H1",
                    "verdict": "SUPPORTED",
                    "claims_verified": ["C1"],
                    "claims_contradicted": [],
                    "contradictions_found": [],
                    "supporting_evidence_ids": ["ev-1"],
                    "contradicting_evidence_ids": [],
                    "strength_score": 0.9,
                    "contradiction_score": 0.05,
                    "summary": "Evidence strongly supports H1.",
                },
            ],
            "_usage": {"total_tokens": 410},
        }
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


def test_subgraph_runs_node1_then_node2_and_stops_on_node1_failure(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")
    monkeypatch.setattr(nodes, "call_groq_json", _fake_groq_full_pipeline)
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

    assert result["status"] == "COMPLETED"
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


def test_node3_validates_ids_and_timestamps_against_db_and_flags_issues(monkeypatch):
    ev_pre = "aaaaaaaa-0000-0000-0000-000000000001"
    ev_during = "aaaaaaaa-0000-0000-0000-000000000002"
    ev_post = "aaaaaaaa-0000-0000-0000-000000000003"
    ev_fake = "ffffffff-0000-0000-0000-000000000999"

    inc_res = MagicMock()
    inc_res.scalar_one_or_none.return_value = SimpleNamespace(
        started_at="2026-10-24T14:12:41Z",
        ended_at="2026-10-24T14:50:00Z",
    )
    item_res = MagicMock()
    item_res.all.return_value = [
        (UUID(ev_pre), "2026-10-24T14:09:40Z"),
        (UUID(ev_during), "2026-10-24T14:12:41Z"),
        (UUID(ev_post), "2026-10-24T14:40:15Z"),
    ]
    chunk_res = MagicMock()
    chunk_res.all.return_value = []

    mock_session = MagicMock()
    mock_session.execute.side_effect = [inc_res, item_res, chunk_res]
    monkeypatch.setattr(nodes, "SessionLocal", lambda: mock_session)

    out = nodes.validate_ids_and_timestamps(
        {
            "incident_id": INCIDENT_ID,
            "hypotheses": [
                {
                    "hypothesis_id": "H1",
                    "hypothesis": "PR #1893 ConfigMap typo caused pod crashes.",
                    "supporting_evidence": [ev_pre, {"evidence_id": ev_during}],
                    "contradicting_evidence": [],
                },
                {
                    "hypothesis_id": "H2",
                    "hypothesis": "PR #1896 caused the outage.",
                    "supporting_evidence": [ev_post],
                    "contradicting_evidence": [],
                },
                {
                    "hypothesis_id": "H3",
                    "hypothesis": "External gateway error.",
                    "supporting_evidence": [ev_fake],
                    "contradicting_evidence": [],
                },
            ],
            "retrieved_chunks": {},
            "retrieved_evidence_ids": [ev_pre, ev_during],
            "errors": [],
            "api_limit_warnings": [],
        }
    )

    mock_session.close.assert_called_once()
    assert "status" not in out
    vr = out["validation_results"]

    assert vr["H1"]["id_valid"] is True
    assert vr["H1"]["timestamp_valid"] is True
    assert vr["H1"]["missing_ids"] == []
    assert vr["H1"]["timeline_issues"] == []

    assert vr["H2"]["id_valid"] is True
    assert vr["H2"]["timestamp_valid"] is False
    assert vr["H2"]["has_timeline_issue"] is True
    assert "after incident started_at" in vr["H2"]["timeline_issues"][0]

    assert vr["H3"]["id_valid"] is False
    assert vr["H3"]["missing_ids"] == [ev_fake]


def test_node3_uses_chunk_time_bounds_and_incident_window(monkeypatch):
    mock_session = MagicMock()
    mock_session.execute.side_effect = RuntimeError("DB offline")
    monkeypatch.setattr(nodes, "SessionLocal", lambda: mock_session)

    out = nodes.validate_ids_and_timestamps(
        {
            "incident_id": INCIDENT_ID,
            "incident_window": {
                "started_at": "2026-10-24T14:12:41Z",
                "ended_at": "2026-10-24T14:50:00Z",
            },
            "hypotheses": [
                {
                    "hypothesis_id": "H1",
                    "hypothesis": "ConfigMap sync before crash.",
                    "supporting_evidence": ["ev-1"],
                    "contradicting_evidence": [],
                }
            ],
            "retrieved_chunks": {
                "H1": [
                    {
                        "chunk_id": "c-1",
                        "source_evidence_ids": ["ev-1"],
                        "time_range": {
                            "from": "2026-10-24T14:11:32Z",
                            "to": "2026-10-24T14:12:00Z",
                        },
                    }
                ]
            },
            "retrieved_evidence_ids": ["ev-1"],
            "errors": [],
            "api_limit_warnings": [],
        }
    )

    vr = out["validation_results"]["H1"]
    assert vr["id_valid"] is True
    assert vr["timestamp_valid"] is True
    assert vr["earliest_supporting_time"] == "2026-10-24T14:11:32+00:00"
    assert vr["incident_started_at"] == "2026-10-24T14:12:41+00:00"


def test_node3_fails_when_hypotheses_missing():
    out = nodes.validate_ids_and_timestamps({"incident_id": INCIDENT_ID, "hypotheses": []})
    assert out["status"] == "FAILED"
    assert any("hypotheses" in e for e in out["errors"])


def test_subgraph_runs_nodes_1_2_3_4_5_and_stops_on_node2_failure(monkeypatch):
    _mock_db_session(monkeypatch, row=(_make_report(),))
    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")
    monkeypatch.setattr(nodes, "call_groq_json", _fake_groq_full_pipeline)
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
                "time_range": {"from": "2026-10-24T14:09:40Z", "to": "2026-10-24T14:10:00Z"},
                "similarity_score": 0.85,
                "source_evidence_ids": ["ev-1"],
                "metadata": {},
            }
        ],
    )

    subgraph = build_contradiction_agent_subgraph()
    result = subgraph.invoke(
        {
            "incident_id": INCIDENT_ID,
            "incident_window": {"started_at": "2026-10-24T14:12:41Z"},
            "errors": [],
            "api_limit_warnings": [],
        }
    )

    assert result["status"] == "COMPLETED"
    assert set(result["validation_results"].keys()) == {"H1", "H2"}
    assert result["validation_results"]["H1"]["id_valid"] is True
    assert result["validation_results"]["H1"]["timestamp_valid"] is True
    # ev-2 in H2 was not in retrieved_evidence_ids or mocked DB
    assert result["validation_results"]["H2"]["id_valid"] is False
    assert result["validation_results"]["H2"]["missing_ids"] == ["ev-2"]

    assert [e["hypothesis_id"] for e in result["evaluations"]] == ["H1", "H2"]
    assert [r["hypothesis_id"] for r in result["ranked_hypotheses"]] == ["H1", "H2"]
    assert result["ranked_hypotheses"][0]["rank"] == 1
    assert result["top_hypotheses"][0]["hypothesis_id"] == "H1"

    # Node 2 total RAG failure must short-circuit Node 3 and downstream nodes.
    monkeypatch.setattr(nodes, "search_chunks", MagicMock(side_effect=RuntimeError("RAG down")))
    failed_result = subgraph.invoke({"incident_id": INCIDENT_ID, "errors": [], "api_limit_warnings": []})
    assert failed_result["status"] == "FAILED"
    assert "validation_results" not in failed_result
    assert "ranked_hypotheses" not in failed_result


# ---------------------------------------------------------------------------
# Node 4: evaluate_hypotheses
# ---------------------------------------------------------------------------


def test_node4_evaluates_and_grounds_evidence_ids(monkeypatch):
    _mock_env(
        monkeypatch,
        CONTRADICTION_GROQ_API_KEY="dedicated-key",
        CONTRADICTION_GROQ_MODEL="openai/gpt-oss-120b",
    )

    captured_kwargs = {}

    def fake_call_groq_json(**kwargs):
        captured_kwargs.update(kwargs)
        # Deliberately swap order and inject a hallucinated evidence ID ("ev-hallucinated")
        return {
            "evaluations": [
                {
                    "hypothesis_id": "H2",
                    "verdict": "weakened",
                    "claims_verified": [],
                    "claims_contradicted": ["Retry storm"],
                    "contradictions_found": ["No retry surge"],
                    "supporting_evidence_ids": ["ev-hallucinated"],
                    "contradicting_evidence_ids": ["ev-2", "ev-fake-2"],
                    "strength_score": 0.3,
                    "contradiction_score": 0.7,
                    "summary": "Weakened by missing retry logs.",
                },
                {
                    "hypothesis_id": "H1",
                    "verdict": "SUPPORTED",
                    "claims_verified": ["Pool exhausted before 504s"],
                    "claims_contradicted": [],
                    "contradictions_found": [],
                    "supporting_evidence_ids": ["ev-1", "ev-1", "ev-hallucinated"],
                    "contradicting_evidence_ids": [],
                    "strength_score": 0.92,
                    "contradiction_score": 0.05,
                    "summary": "Supported by connection pool telemetry.",
                },
            ],
            "_usage": {"total_tokens": 500},
        }

    monkeypatch.setattr(nodes, "call_groq_json", fake_call_groq_json)

    state = {
        "incident_id": INCIDENT_ID,
        "hypotheses": _make_report()["consolidated_hypotheses"],
        "test_questions": [
            {"hypothesis_id": "H1", "test_questions": ["Q1"], "required_claims": ["C1"]},
            {"hypothesis_id": "H2", "test_questions": ["Q2"], "required_claims": ["C2"]},
        ],
        "retrieved_chunks": {
            "H1": [{"chunk_id": "c-1", "source_evidence_ids": ["ev-1"], "similarity_score": 0.9}],
            "H2": [{"chunk_id": "c-2", "source_evidence_ids": ["ev-2"], "similarity_score": 0.7}],
        },
        "retrieved_evidence_ids": ["ev-1", "ev-2"],
        "validation_results": {
            "H1": {"id_valid": True, "valid_ids": ["ev-1"], "missing_ids": [], "timestamp_valid": True, "timeline_issues": []},
            "H2": {"id_valid": True, "valid_ids": ["ev-2"], "missing_ids": [], "timestamp_valid": True, "timeline_issues": []},
        },
        "errors": [],
        "api_limit_warnings": [],
    }

    out = nodes.evaluate_hypotheses(state)

    assert "status" not in out
    assert captured_kwargs["api_key_override"] == "dedicated-key"
    assert captured_kwargs["model_override"] == "openai/gpt-oss-120b"

    evals = out["evaluations"]
    assert [e["hypothesis_id"] for e in evals] == ["H1", "H2"]

    assert evals[0]["verdict"] == "SUPPORTED"
    assert evals[0]["supporting_evidence_ids"] == ["ev-1"]
    assert evals[0]["dropped_ungrounded_ids"] == ["ev-hallucinated"]
    assert evals[0]["id_grounded"] is False

    assert evals[1]["verdict"] == "WEAKENED"
    assert evals[1]["supporting_evidence_ids"] == []
    assert evals[1]["contradicting_evidence_ids"] == ["ev-2"]
    assert evals[1]["dropped_ungrounded_ids"] == ["ev-hallucinated", "ev-fake-2"]


def test_node4_missing_key_and_rate_limit_failures(monkeypatch):
    _mock_env(monkeypatch, GROQ_API_KEY="only-fallback-key")
    out_missing = nodes.evaluate_hypotheses(
        {
            "incident_id": INCIDENT_ID,
            "hypotheses": _make_report()["consolidated_hypotheses"],
        }
    )
    assert out_missing["status"] == "FAILED"
    assert any("CONTRADICTION_GROQ_API_KEY" in e for e in out_missing["errors"])

    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")
    monkeypatch.setattr(
        nodes,
        "call_groq_json",
        MagicMock(side_effect=GroqClientError("HTTP 429 rate limit exceeded")),
    )
    out_rate = nodes.evaluate_hypotheses(
        {
            "incident_id": INCIDENT_ID,
            "hypotheses": _make_report()["consolidated_hypotheses"],
        }
    )
    assert out_rate["status"] == "FAILED"
    assert len(out_rate["api_limit_warnings"]) == 1


def test_node4_rejects_unknown_or_missing_hypothesis_ids(monkeypatch):
    _mock_env(monkeypatch, CONTRADICTION_GROQ_API_KEY="dedicated-key")
    monkeypatch.setattr(
        nodes,
        "call_groq_json",
        lambda **kwargs: {
            "evaluations": [
                {
                    "hypothesis_id": "H1",
                    "verdict": "SUPPORTED",
                    "strength_score": 0.8,
                    "contradiction_score": 0.1,
                    "summary": "Only H1 returned.",
                }
            ]
        },
    )
    out = nodes.evaluate_hypotheses(
        {
            "incident_id": INCIDENT_ID,
            "hypotheses": _make_report()["consolidated_hypotheses"],
        }
    )
    assert out["status"] == "FAILED"
    assert any("missing hypotheses" in e for e in out["errors"])


# ---------------------------------------------------------------------------
# Node 5: rank_hypotheses
# ---------------------------------------------------------------------------


def test_node5_computes_rtcsd_scores_ranks_and_returns_top_3():
    hyps = [
        {"hypothesis_id": "H1", "hypothesis": "Post-incident false lead", "reasoning": "After crash", "source_task_ids": ["T1"]},
        {"hypothesis_id": "H2", "hypothesis": "Strong primary root cause", "reasoning": "Preceded crash", "source_task_ids": ["T1", "T2"]},
        {"hypothesis_id": "H3", "hypothesis": "Contradicted alternate cause", "reasoning": "Disproved", "source_task_ids": ["T2"]},
        {"hypothesis_id": "H4", "hypothesis": "Secondary plausible contributor", "reasoning": "Partial match", "source_task_ids": ["T3"]},
    ]
    evals = [
        {
            "hypothesis_id": "H1",
            "verdict": "WEAKENED",
            "claims_verified": ["C1"],
            "claims_contradicted": ["C2"],
            "contradictions_found": ["Occurred after incident start"],
            "supporting_evidence_ids": ["ev-1"],
            "contradicting_evidence_ids": [],
            "dropped_ungrounded_ids": [],
            "id_grounded": True,
            "strength_score": 0.6,
            "contradiction_score": 0.5,
            "summary": "Timing invalid.",
        },
        {
            "hypothesis_id": "H2",
            "verdict": "SUPPORTED",
            "claims_verified": ["C1", "C2"],
            "claims_contradicted": [],
            "contradictions_found": [],
            "supporting_evidence_ids": ["ev-2", "ev-3", "ev-4"],
            "contradicting_evidence_ids": [],
            "dropped_ungrounded_ids": [],
            "id_grounded": True,
            "strength_score": 0.95,
            "contradiction_score": 0.05,
            "summary": "Strongly supported.",
        },
        {
            "hypothesis_id": "H3",
            "verdict": "CONTRADICTED",
            "claims_verified": [],
            "claims_contradicted": ["C1"],
            "contradictions_found": ["Metrics contradict claim"],
            "supporting_evidence_ids": [],
            "contradicting_evidence_ids": ["ev-5"],
            "dropped_ungrounded_ids": ["ev-bad"],
            "id_grounded": False,
            "strength_score": 0.15,
            "contradiction_score": 0.92,
            "summary": "Contradicted.",
        },
        {
            "hypothesis_id": "H4",
            "verdict": "INCONCLUSIVE",
            "claims_verified": ["C1"],
            "claims_contradicted": [],
            "contradictions_found": [],
            "supporting_evidence_ids": ["ev-6"],
            "contradicting_evidence_ids": [],
            "dropped_ungrounded_ids": [],
            "id_grounded": True,
            "strength_score": 0.7,
            "contradiction_score": 0.2,
            "summary": "Partially supported.",
        },
    ]
    validation_results = {
        "H1": {"referenced_ids": ["ev-1"], "valid_ids": ["ev-1"], "missing_ids": [], "id_valid": True, "timestamp_valid": False, "timeline_issues": ["After start"], "earliest_supporting_time": "2026-10-24T14:30:00+00:00"},
        "H2": {"referenced_ids": ["ev-2", "ev-3"], "valid_ids": ["ev-2", "ev-3"], "missing_ids": [], "id_valid": True, "timestamp_valid": True, "timeline_issues": [], "earliest_supporting_time": "2026-10-24T14:05:00+00:00"},
        "H3": {"referenced_ids": ["ev-5", "ev-bad"], "valid_ids": ["ev-5"], "missing_ids": ["ev-bad"], "id_valid": False, "timestamp_valid": True, "timeline_issues": [], "earliest_supporting_time": None},
        "H4": {"referenced_ids": ["ev-6"], "valid_ids": ["ev-6"], "missing_ids": [], "id_valid": True, "timestamp_valid": True, "timeline_issues": [], "earliest_supporting_time": "2026-10-24T14:08:00+00:00"},
    }
    retrieved_chunks = {
        "H1": [{"chunk_id": "c1", "source_evidence_ids": ["ev-1"], "similarity_score": 0.7}],
        "H2": [{"chunk_id": "c2", "source_evidence_ids": ["ev-2", "ev-3", "ev-4"], "similarity_score": 0.94}],
        "H3": [{"chunk_id": "c3", "source_evidence_ids": ["ev-5"], "similarity_score": 0.5}],
        "H4": [{"chunk_id": "c4", "source_evidence_ids": ["ev-6"], "similarity_score": 0.75}],
    }

    out = nodes.rank_hypotheses(
        {
            "incident_id": INCIDENT_ID,
            "hypotheses": hyps,
            "evaluations": evals,
            "validation_results": validation_results,
            "retrieved_chunks": retrieved_chunks,
            "errors": [],
            "api_limit_warnings": [],
        }
    )

    assert out["status"] == "COMPLETED"
    ranked = out["ranked_hypotheses"]
    top3 = out["top_hypotheses"]

    assert len(ranked) == 4
    assert len(top3) == 3
    assert [r["hypothesis_id"] for r in ranked] == ["H2", "H4", "H1", "H3"]
    assert [r["rank"] for r in ranked] == [1, 2, 3, 4]
    assert [r["hypothesis_id"] for r in top3] == ["H2", "H4", "H1"]

    # Check R, T, C, S, D breakdown keys & bounds
    for item in ranked:
        bd = item["score_breakdown"]
        assert set(bd.keys()) == {"R", "T", "C", "S", "D"}
        assert all(0.0 <= bd[k] <= 1.0 for k in ("R", "T", "C", "S", "D"))
        assert 0.0 <= item["score"] <= 1.0

    # H1 failed timestamp validation -> T == 0.0
    h1_item = next(r for r in ranked if r["hypothesis_id"] == "H1")
    assert h1_item["score_breakdown"]["T"] == 0.0


def test_node5_fails_when_evaluations_missing():
    out = nodes.rank_hypotheses(
        {
            "incident_id": INCIDENT_ID,
            "hypotheses": _make_report()["consolidated_hypotheses"],
            "evaluations": [],
        }
    )
    assert out["status"] == "FAILED"
    assert any("evaluations" in e for e in out["errors"])
