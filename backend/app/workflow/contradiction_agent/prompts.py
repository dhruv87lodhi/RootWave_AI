"""Prompt builders for the Contradiction Agent (Node 1: generate_test_questions)."""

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
