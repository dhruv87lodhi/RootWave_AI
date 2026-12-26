# Contradiction & Hypothesis Ranking Agent (5-Node Subgraph)

## What Does It Do?

Think of the **Contradiction Agent** as an adversarial reviewer (fact-checker) that runs after the Findings Aggregator.

It takes all candidate root-cause **hypotheses** from PostgreSQL (`aggregated_rca_reports`), tests whether real evidence supports or disproves each one, catches fake IDs or impossible timelines, scores every hypothesis using a transparent formula, and outputs the **Top 3** most reliable root causes.

---

## Folder Files

- `state.py` — Defines `ContradictionAgentState` (the shared memory passed across all 5 nodes).
- `prompts.py` — Builds the two Groq LLM prompts (Node 1 test-plan prompt & Node 4 evaluation prompt).
- `scoring.py` — Simple Python helpers for validating Node 4 JSON, stripping fake evidence IDs, and computing `R, T, C, S, D` scores.
- `nodes.py` — The 5 node functions (`generate_test_questions`, `retrieve_counter_evidence`, `validate_ids_and_timestamps`, `evaluate_hypotheses`, `rank_hypotheses`).
- `graph.py` — Connects Nodes 1 → 2 → 3 → 4 → 5 into a LangGraph subgraph (`build_contradiction_agent_subgraph`, `run_contradiction_agent_nodes`).
- `__init__.py` — Exports the subgraph, runner, state, and all 5 nodes.

---

## Overall Input & Output

### Input (`run_contradiction_agent_nodes`)
- `incident_id` (`str`, required): UUID of the incident.
- `incident_window` (`dict`, optional): `{"started_at": ISO-8601, "ended_at": ISO-8601}`.
- *(Note: Node 1 automatically loads `consolidated_hypotheses` from the PostgreSQL `aggregated_rca_reports` table using `incident_id`, and Nodes 1 & 4 require `CONTRADICTION_GROQ_API_KEY` in `.env`.)*

### Final Output (`ContradictionAgentState`)
- `top_hypotheses`: Top **3** ranked hypotheses with `rank`, `score`, `score_breakdown` (`R, T, C, S, D`), `verdict`, `summary`, and grounded evidence IDs.
- `ranked_hypotheses`: Complete sorted list of all hypotheses (rank 1..N).
- `status`: `"COMPLETED"` if all 5 nodes succeed, or `"FAILED"` if any critical step fails.
- `errors` & `api_limit_warnings`: Any error messages or Groq rate-limit notices.

---

## Step-by-Step Flow (Nodes 1–5)

```text
Input: incident_id (+ optional incident_window)
   │
   ▼
[1. generate_test_questions]     (DB + LLM 1) -> Loads hypotheses, writes test questions & search queries
   │
   ▼
[2. retrieve_counter_evidence]   (RAG Search)  -> Searches evidence_chunks for supporting/counter clues
   │
   ▼
[3. validate_ids_and_timestamps] (Python + DB) -> Checks if cited IDs exist & happened before incident
   │
   ▼
[4. evaluate_hypotheses]         (LLM 2 + IDs) -> Judges each hypothesis & strips hallucinated IDs
   │
   ▼
[5. rank_hypotheses]             (Python Math) -> Scores R, T, C, S, D -> sorts -> picks Top 3 -> COMPLETED
```

---

## Node-by-Node Inputs & Outputs

### Node 1: `generate_test_questions` (PostgreSQL + LLM 1)
- **Reads**: `incident_id`, `incident_window` (and `aggregated_rca_reports` table in PostgreSQL).
- **Does**: Extracts `consolidated_hypotheses` and asks Groq LLM 1 to produce 1–2 falsifiable test questions, search queries, and required claims per hypothesis.
- **Writes**:
  - `hypotheses`: List of consolidated hypotheses.
  - `test_questions`: `[{hypothesis_id, test_questions, search_queries, required_claims}]`.

### Node 2: `retrieve_counter_evidence` (Shared RAG)
- **Reads**: `incident_id`, `test_questions`.
- **Does**: Runs `search_chunks` (`top_k=5`) for every test question and search query, deduplicates chunks per hypothesis (keeping highest similarity score), and collects unique original IDs from `source_evidence_ids`.
- **Writes**:
  - `retrieved_chunks`: Dict keyed by `hypothesis_id`.
  - `retrieved_evidence_ids`: Unique original evidence IDs found.

### Node 3: `validate_ids_and_timestamps` (Pure Python + PostgreSQL)
- **Reads**: `incident_id`, `incident_window`, `hypotheses`, `retrieved_chunks`, `retrieved_evidence_ids`.
- **Does**:
  1. Verifies cited evidence IDs actually exist in DB / retrieved chunks (`id_valid`, `missing_ids`).
  2. Checks that earliest supporting cause evidence happened **before** `incident.started_at` (with 60s clock-skew tolerance) (`timestamp_valid`, `timeline_issues`).
- **Writes**:
  - `validation_results`: Dict keyed by `hypothesis_id`.

### Node 4: `evaluate_hypotheses` (LLM 2 + ID Grounding)
- **Reads**: `incident_id`, `hypotheses`, `test_questions`, `retrieved_chunks`, `validation_results`.
- **Does**:
  1. Sends each hypothesis + its test questions, retrieved chunks, and Node 3 validation results to Groq LLM 2.
  2. Validates the response JSON (every `hypothesis_id` must appear once, scores in `0.0–1.0`, verdict in `SUPPORTED | WEAKENED | CONTRADICTED | INCONCLUSIVE`).
  3. Strips any cited evidence ID not present in Node 2/3 real IDs (`dropped_ungrounded_ids`, `id_grounded`).
- **Writes**:
  - `evaluations`: List of grounded evaluation objects.

### Node 5: `rank_hypotheses` (Pure Python Scoring)
- **Reads**: `hypotheses`, `evaluations`, `validation_results`, `retrieved_chunks`.
- **Does**: Computes 5 scores (`0.0–1.0`) per hypothesis, multiplies by weights, sorts highest-first, and selects Top 3.
- **Writes**:
  - `ranked_hypotheses`: Full sorted list with `rank`, `score`, and `score_breakdown`.
  - `top_hypotheses`: Top 3 slice (`ranked_hypotheses[:3]`).
  - `status`: `"COMPLETED"`.

---

## Scoring Formula (`scoring.py`)

Final Score = **`0.15*R + 0.20*T + 0.30*C + 0.25*S + 0.10*D`**

| Code | Check | Weight | How It Is Calculated |
| :---: | :--- | :---: | :--- |
| **R** | Reference Check | `15%` | `1.0` if all cited IDs are real; `0.5` if some IDs were missing/hallucinated; `0.0` if none valid |
| **T** | Timeline Check | `20%` | `0.0` if cause happened after incident start; `1.0` if valid before start; `0.7` if unknown |
| **C** | No Contradiction | `30%` | `1.0 - contradiction_score` (capped at `0.25` when verdict is `CONTRADICTED`) |
| **S** | Support Strength | `25%` | LLM 2 `strength_score` (`0.0–1.0`) |
| **D** | Evidence Diversity | `10%` | Unique supporting evidence sources divided by 3 (`min(1.0, sources / 3.0)`) |

---

## Running Tests

```bash
cd backend
./venv/bin/pytest tests/test_contradiction_agent.py -v
```
