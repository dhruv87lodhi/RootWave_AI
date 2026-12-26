# Hypothesis Agent (Worker Subgraph)

## What Does the Hypothesis Agent Do?

Think of the **Hypothesis Agent** as a specialist investigator.

When an incident happens (for example, an app crashing after a deployment), the **Orchestrator** breaks the big problem into smaller investigation tasks (like *"Check Kubernetes logs"*, *"Check Jira hotfixes"*, *"Check database metrics"*).

Instead of solving everything in one giant step, the main workflow sends each task to a **Hypothesis Agent worker** (up to 3 workers run in parallel). Each worker runs the same **5-step workflow** to:
1. Read its assigned task,
2. Search the evidence database (RAG) for clues,
3. Ask the LLM for a possible root cause (**hypothesis**),
4. Attach the exact evidence clues that support or contradict that idea, and
5. Double-check its own work before sending the result back.

---

## Folder Files (What Each File Is For)

- `state.py` — Defines `HypothesisAgentState`, the shared memory passed from Step 1 to Step 5 inside one worker.
- `nodes.py` — Contains the 5 step functions (`task_receiver`, `context_receiver`, `hypothesis_generator`, `evidence_mapper`, `post_check`).
- `prompts.py` — Builds the prompt (`build_hypothesis_prompt`) telling the LLM how to analyze evidence and return clean JSON.
- `graph.py` — Connects the 5 steps into a reusable LangGraph subgraph (`build_hypothesis_agent_subgraph`) and provides `run_hypothesis_agent_task` for the main workflow.
- `__init__.py` — Exports the subgraph builder, runner, and state class.

---

## How It Works (Step by Step)

```text
Main Workflow (Send API, up to 3 parallel tasks)
   │
   ▼
[1. task_receiver]        -> Checks the task & incident ID, prepares search filters
   │
   ▼
[2. context_receiver]     -> Searches Shared RAG (evidence_chunks) for top clues
   │
   ▼
[3. hypothesis_generator] -> Sends task + clues to Groq LLM to get 1 root-cause idea
   │
   ▼
[4. evidence_mapper]      -> Links evidence IDs back to full chunks + calculates confidence
   │
   ▼
[5. post_check]           -> Verifies IDs, fields, and score; marks completed or failed
   │
   ▼
Back to Main Workflow (merge_findings -> findings_aggregator)
```

### Step 1: Task Receiver (`task_receiver`)
- **What it gets**: `incident_context` (incident ID, title, severity, service) and one `task` from the Orchestrator.
- **What it does**: Checks that required fields (`task_id`, `role_name`, `task_title`, `incident_id`) are present and converts the task's `investigation_scope` (`services`, `telemetry_types`, `time_window`) into clean RAG search filters.

### Step 2: Context Receiver (`context_receiver`)
- **What it does**:
  1. Creates search questions from the task's question, objective, title, and focus areas.
  2. Searches the `evidence_chunks` table in PostgreSQL/Supabase using semantic similarity (`search_chunks`).
  3. If strict filters (like a specific service or log type) find nothing, it automatically tries an unfiltered search so the worker doesn't miss useful clues.
  4. Removes duplicate chunks, keeps the top 12 best matches, and collects all valid `retrieved_evidence_ids`.

### Step 3: Hypothesis Generator (`hypothesis_generator`)
- **What it does**:
  1. Sends the task, incident context, retrieved clues, and allowed evidence IDs to the Groq LLM (`call_groq_json`).
  2. Gets back one structured JSON object containing:
     - `hypothesis` (what likely caused the issue)
     - `reasoning` (why the clues point to it)
     - `supporting_evidence` (IDs that back it up)
     - `contradicting_evidence` (IDs that challenge it)
     - `evidence_gaps` (missing info)
  3. Checks that the LLM didn't change `task_id`, invent fake evidence IDs, or put the same ID in both supporting and contradicting lists.

### Step 4: Evidence Mapper (`evidence_mapper`)
- **What it does**:
  1. Replaces raw evidence IDs with the actual evidence chunk text and metadata so downstream agents can read them directly.
  2. Calculates a simple preliminary `confidence` score (`0.0` to `1.0`) based on how many supporting vs. contradicting pieces of evidence were found:
     `confidence = (supporting + 1) / (supporting + contradicting + 2)`

### Step 5: Post-Check (`post_check`)
- **What it does**: Final quality check before returning the result:
  - Ensures `task_id` matches and `finding` is not empty.
  - Ensures every cited evidence ID really came from Step 2 and isn't duplicated across supporting/contradicting.
  - Ensures `confidence` is a number between `0` and `1`.
  - Sets `status = "completed"` if everything passes, or `status = "failed"` with error details if anything is wrong.

---

## How the Main Workflow Calls It

In `backend/app/workflow/nodes.py`:
- `route_batch_to_agents` sends up to **3 tasks at a time** to `hypothesis_agent_execution`.
- `hypothesis_agent_execution` calls `run_hypothesis_agent_task(incident_context, task)` from `graph.py`.
- If the worker succeeds, it returns the finding with `status: "COMPLETED"`. If any step raises an error or fails post-check, `run_hypothesis_agent_task` catches it and returns `status: "FAILED"` with the error message so the other parallel workers keep running safely.

---

## Environment Requirements

In `backend/.env`:
- `DATABASE_URL` — PostgreSQL/Supabase connection containing `evidence_chunks`.
- `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` — Used by Step 2 (`context_receiver`) when searching RAG chunks (currently configured for local Ollama `nomic-embed-text:latest`, with offline mock fallback).
- `GROQ_API_KEY` (and optional `HYPOTHESIS_GROQ_MODEL` / `GROQ_MODEL`) — Required by Step 3 (`hypothesis_generator`) to call the LLM.

---

## Running Tests

From the project root:

```bash
./venv/bin/pytest backend/tests/test_hypothesis_agent.py -v
```
