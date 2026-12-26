"""Prompt builders for the Contradiction Agent (Node 1 & Node 4)."""

import json
from typing import Any, Dict, List, Optional


TEST_QUESTIONS_SYSTEM_PROMPT = (
    "You are a rigorous Site Reliability Engineer (SRE) acting as an adversarial "
    "reviewer in a root cause analysis pipeline. Your goal is to challenge and test "
    "each proposed hypothesis by generating falsifiable test questions, targeted "
    "retrieval queries, and the core claims that must hold true for each hypothesis. "
    "Return valid JSON only matching the requested schema. Never invent or modify "
    "hypothesis_id values."
)

EVALUATION_SYSTEM_PROMPT = (
    "You are a rigorous Site Reliability Engineer (SRE) performing adversarial "
    "hypothesis evaluation in a root cause investigation pipeline. Evaluate each "
    "candidate hypothesis objectively against the retrieved evidence chunks and the "
    "ID/timestamp validation results. Penalize hypotheses with contradicted claims, "
    "invalid timestamps, or missing evidence. Return valid JSON only matching the "
    "requested schema. Only cite evidence IDs present in the supplied inputs, and "
    "never invent or modify hypothesis_id values."
)


def _compact_evidence_refs(items: Any) -> List[Any]:
    """Keep concise references from supporting/contradicting evidence to control prompt size."""
    compact: List[Any] = []
    if not isinstance(items, list):
        return compact
    for item in items:
        if isinstance(item, dict):
            entry: Dict[str, Any] = {}
            for key in ("evidence_id", "service", "type", "representation_type"):
                if item.get(key) is not None:
                    entry[key] = item.get(key)
            content = item.get("content")
            if isinstance(content, str) and content.strip():
                text = content.strip()
                entry["content"] = text[:200] + "..." if len(text) > 200 else text
            compact.append(entry)
        else:
            compact.append(item)
    return compact


def _format_hypotheses_for_prompt(hypotheses: List[Dict[str, Any]]) -> str:
    """Serialize consolidated hypotheses compactly while preserving testable details."""
    compact: List[Dict[str, Any]] = []
    for hyp in hypotheses:
        compact.append(
            {
                "hypothesis_id": hyp.get("hypothesis_id"),
                "hypothesis": hyp.get("hypothesis"),
                "reasoning": hyp.get("reasoning"),
                "supporting_evidence": _compact_evidence_refs(
                    hyp.get("supporting_evidence")
                ),
                "contradicting_evidence": _compact_evidence_refs(
                    hyp.get("contradicting_evidence")
                ),
                "evidence_gaps": hyp.get("evidence_gaps") or [],
                "source_task_ids": hyp.get("source_task_ids") or [],
            }
        )
    return json.dumps(compact, separators=(",", ":"), default=str)


def build_test_questions_prompt(
    incident_id: str,
    hypotheses: List[Dict[str, Any]],
    incident_window: Optional[Dict[str, Any]] = None,
) -> str:
    """Build the user prompt instructing Groq to produce falsification test plans."""
    expected_ids = [
        str(h.get("hypothesis_id")).strip()
        for h in hypotheses
        if isinstance(h, dict) and str(h.get("hypothesis_id") or "").strip()
    ]
    window_text = (
        json.dumps(incident_window, separators=(",", ":"), default=str)
        if incident_window
        else "Not provided"
    )
    hypotheses_json = _format_hypotheses_for_prompt(hypotheses)

    return f"""
INCIDENT ID: {incident_id}
INCIDENT WINDOW: {window_text}
EXPECTED HYPOTHESIS IDs: {json.dumps(expected_ids)}

CONSOLIDATED HYPOTHESES:
{hypotheses_json}

TASK:
For EVERY hypothesis listed above, produce a targeted falsification test plan:
1. Generate 1 to 2 specific, falsifiable `test_questions` that would confirm or
   disprove the hypothesis (for example: checking whether affected services
   showed healthy metrics, whether an alternate event preceded the symptom,
   whether unaffected replicas behaved differently, or whether timing matches).
2. Generate concise semantic `search_queries` (2 to 3 recommended) optimized for
   searching incident logs, metrics, deployments, Jira tickets, and Slack messages
   for evidence that either confirms or contradicts the hypothesis.
3. Extract `required_claims`: the key factual claims that MUST be true for the
   hypothesis to hold (at least 1 claim per hypothesis).

STRICT REQUIREMENTS:
- Include EVERY hypothesis_id from EXPECTED HYPOTHESIS IDs exactly once.
- Do NOT add, drop, rename, or duplicate any hypothesis_id.
- Each hypothesis must have 1 or 2 non-empty `test_questions` (never 0, never more than 2).
- Each hypothesis must have at least 1 non-empty `search_queries` entry.
- Each hypothesis must have at least 1 non-empty `required_claims` entry.
- Base all questions and claims strictly on the supplied hypotheses.
- Do not fabricate log lines, metrics, or evidence IDs.

OUTPUT FORMAT (return valid JSON only, no markdown or extra text):
{{
  "hypotheses": [
    {{
      "hypothesis_id": "H1",
      "test_questions": ["Question 1", "Question 2"],
      "search_queries": ["Query 1", "Query 2"],
      "required_claims": ["Claim 1"]
    }}
  ]
}}
""".strip()


def _compact_chunks_for_prompt(chunks: Any, max_chunks: int = 8) -> List[Dict[str, Any]]:
    """Serialize retrieved RAG chunks compactly for Node 4 evaluation."""
    if not isinstance(chunks, list):
        return []
    compact: List[Dict[str, Any]] = []
    for chunk in chunks[:max_chunks]:
        if not isinstance(chunk, dict):
            continue
        content = str(chunk.get("content") or "").strip()
        if len(content) > 350:
            content = content[:350] + "..."
        compact.append(
            {
                "chunk_id": chunk.get("chunk_id"),
                "evidence_type": chunk.get("evidence_type"),
                "service": chunk.get("service"),
                "time_range": chunk.get("time_range"),
                "similarity_score": chunk.get("similarity_score"),
                "source_evidence_ids": chunk.get("source_evidence_ids") or [],
                "content": content,
            }
        )
    return compact


def build_evaluation_prompt(
    incident_id: str,
    hypotheses: List[Dict[str, Any]],
    test_questions: List[Dict[str, Any]],
    retrieved_chunks: Dict[str, List[Dict[str, Any]]],
    validation_results: Dict[str, Dict[str, Any]],
    incident_window: Optional[Dict[str, Any]] = None,
) -> str:
    """Build the Node 4 prompt instructing Groq to evaluate hypotheses against evidence."""
    expected_ids = [
        str(h.get("hypothesis_id")).strip()
        for h in hypotheses
        if isinstance(h, dict) and str(h.get("hypothesis_id") or "").strip()
    ]
    plans_by_id = {
        str(p.get("hypothesis_id") or "").strip(): p
        for p in (test_questions or [])
        if isinstance(p, dict) and str(p.get("hypothesis_id") or "").strip()
    }

    bundles: List[Dict[str, Any]] = []
    for hyp in hypotheses:
        hid = str(hyp.get("hypothesis_id") or "").strip()
        plan = plans_by_id.get(hid, {})
        val = (validation_results or {}).get(hid, {})
        bundles.append(
            {
                "hypothesis_id": hid,
                "hypothesis": hyp.get("hypothesis"),
                "reasoning": hyp.get("reasoning"),
                "supporting_evidence": _compact_evidence_refs(
                    hyp.get("supporting_evidence")
                ),
                "contradicting_evidence": _compact_evidence_refs(
                    hyp.get("contradicting_evidence")
                ),
                "test_questions": plan.get("test_questions") or [],
                "required_claims": plan.get("required_claims") or [],
                "validation_result": {
                    "id_valid": val.get("id_valid"),
                    "missing_ids": val.get("missing_ids") or [],
                    "timestamp_valid": val.get("timestamp_valid"),
                    "timeline_issues": val.get("timeline_issues") or [],
                },
                "retrieved_chunks": _compact_chunks_for_prompt(
                    (retrieved_chunks or {}).get(hid, [])
                ),
            }
        )

    window_text = (
        json.dumps(incident_window, separators=(",", ":"), default=str)
        if incident_window
        else "Not provided"
    )

    return f"""
INCIDENT ID: {incident_id}
INCIDENT WINDOW: {window_text}
EXPECTED HYPOTHESIS IDs: {json.dumps(expected_ids)}

EVALUATION INPUTS:
{json.dumps(bundles, separators=(",", ":"), default=str)}

TASK:
Evaluate EVERY hypothesis listed above against its required claims, retrieved
counter-evidence chunks, and ID/timestamp validation results.

For each hypothesis, produce:
1. `hypothesis_id`: exact ID from EXPECTED HYPOTHESIS IDs.
2. `verdict`: strictly one of "SUPPORTED", "WEAKENED", "CONTRADICTED", or "INCONCLUSIVE".
3. `claims_verified`: list of required claims or causal facts supported by evidence.
4. `claims_contradicted`: list of required claims disproved or undermined by evidence.
5. `contradictions_found`: list of specific contradictions or timeline/ID conflicts observed.
6. `supporting_evidence_ids`: list of original evidence IDs (from `source_evidence_ids` or
   supplied `supporting_evidence`) that support the hypothesis.
7. `contradicting_evidence_ids`: list of original evidence IDs (from `source_evidence_ids` or
   supplied `contradicting_evidence`) that contradict or weaken the hypothesis.
8. `strength_score`: float between 0.0 and 1.0 indicating explanatory & evidential support.
9. `contradiction_score`: float between 0.0 and 1.0 (0.0 = no contradictions, 1.0 = strongly contradicted).
10. `summary`: concise 1-3 sentence evaluation rationale.

STRICT REQUIREMENTS:
- Include EVERY hypothesis_id from EXPECTED HYPOTHESIS IDs exactly once.
- Do NOT invent, drop, rename, or duplicate any hypothesis_id.
- Only cite evidence IDs that actually appear in the supplied inputs (`source_evidence_ids` or evidence refs). Never invent evidence IDs.
- Keep `strength_score` and `contradiction_score` strictly between 0.0 and 1.0.

OUTPUT FORMAT (return valid JSON only, no markdown or extra text):
{{
  "evaluations": [
    {{
      "hypothesis_id": "H1",
      "verdict": "SUPPORTED",
      "claims_verified": ["Claim 1"],
      "claims_contradicted": [],
      "contradictions_found": [],
      "supporting_evidence_ids": ["ev-1"],
      "contradicting_evidence_ids": [],
      "strength_score": 0.85,
      "contradiction_score": 0.1,
      "summary": "Evidence confirms the hypothesis with valid timestamps."
    }}
  ]
}}
""".strip()
