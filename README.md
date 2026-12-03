# MCP Agent Orchestrator

Give the orchestrator a goal. A planner agent breaks it into tool
steps, worker agents execute them through MCP-style tool servers with
retries — and any high-risk step pauses for a human to approve it
before it runs.

> **Portfolio demo.** All tools are in-process mocks with synthetic
> data. Nothing here touches a real system, sends a real message, or
> writes a real report. The project demonstrates the orchestration
> patterns (planning, tool use, retries, approval gates, tracing),
> not a production agent deployment.

## Why

Multi-agent systems fail in boring ways: a flaky tool kills a whole
run, a side-effecting step fires without anyone checking, and nobody
can reconstruct what happened afterwards. This orchestrator addresses
all three: transient failures are **retried with exponential
backoff**, side-effecting tools are **gated behind human approval**,
and every node transition, tool call and decision is written to a
**JSONL trace**.

On the four synthetic goals in `data/sample_goals.json`, the
low-risk research goal runs end to end untouched, while the report
goal pauses before `write_report` until a human approves it — see
[Sample run](#sample-run).

## Architecture

```
  POST /v1/runs {"goal": ...}
        │
        ▼
  ┌────────────┐   planner agent: goal → ordered tool steps
  │   plan     │   (rule-based, deterministic)
  └─────┬──────┘
        ▼
  ┌────────────┐   worker agent: one step at a time
  │   work     │   tool call + retry with backoff
  └─────┬──────┘
        │ next step high-risk?
        ├─ no ──▶ back to work
        ▼
  ┌────────────────┐   LangGraph interrupt():
  │ approval_gate  │   run pauses; human resumes with
  │                │   approve / deny
  └─────┬──────────┘
        ▼
  ┌────────────┐   summary + trace written
  │  finalize  │
  └────────────┘
        │
        ▼
  data/traces/<run_id>.jsonl
```

### Tools (MCP-style servers)

| Tool | Risk | What it does |
|---|---|---|
| `search_knowledge_base` | low | Keyword search over a small synthetic KB |
| `fetch_record` | low | Fetch a structured record by id |
| `summarize_text` | low | One-sentence summary |
| `flaky_lookup` | low | Fails transiently twice, then succeeds (retry demo) |
| `send_notification` | medium | Records a team-channel message |
| `write_report` | high | Writes a report — **needs approval** |
| `execute_action` | high | Executes an external action — **needs approval** |

Tools are registered on a `ToolServer` with a name, description, JSON
input schema, risk level and handler — the same shape an MCP server
exposes, without needing a real MCP transport for the demo.

### Approval gate

High-risk steps do not execute speculatively. The graph calls
LangGraph's `interrupt()`, the run state is checkpointed, and the API
returns `awaiting_approval` with the pending step. A human resumes
with `POST /v1/runs/<id>/approve {"approved": true, "reviewer": "..."}`.
Denying marks the step `skipped` and the run finishes without the
side effect.

### Retries

Only transient failures (`TransientError`) are retried, with
exponential backoff and jitter, capped at a maximum delay
(`config/orchestrator.yaml`). Permanent failures (`ToolError`, e.g.
unknown record) surface immediately.

## Quick start

```bash
git clone <repo-url> && cd mcp-agent-orchestrator
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn mcp_orchestrator.api:app --host 0.0.0.0 --port 8000
```

Or with Docker:

```bash
docker build -t mcp-orchestrator .
docker run -p 8000:8000 mcp-orchestrator
```

## Example requests

```bash
# Low-risk goal: runs straight through
curl -X POST localhost:8000/v1/runs \
  -H 'Content-Type: application/json' \
  -d '{"goal": "Research the top support themes and summarize them."}'
# => {"status": "done", "results": [...]}

# Report goal: pauses for approval before write_report
curl -X POST localhost:8000/v1/runs \
  -H 'Content-Type: application/json' \
  -d '{"goal": "Write a report on the top support themes this quarter."}'
# => {"status": "awaiting_approval",
#     "pending_step": {"tool": "write_report", "risk": "high", ...}}

# Approve (or deny with "approved": false)
curl -X POST localhost:8000/v1/runs/<run_id>/approve \
  -H 'Content-Type: application/json' \
  -d '{"approved": true, "reviewer": "lead.demo"}'
# => {"status": "done", ...}

# Trace: every node, tool call, retry and decision
curl localhost:8000/v1/runs/<run_id>/trace
```

## Sample run

Using the goals in `data/sample_goals.json`:

| Goal | Outcome |
|---|---|
| Research the top support themes and summarize them | Done, 2 steps, no approval needed |
| Write a report on the top support themes this quarter | Pauses before `write_report`; resumes on approval |
| Notify the team about the export job status | Done, 2 steps (`send_notification` is medium risk) |
| Run a flaky lookup for the export runbook | Done in 3 attempts (2 transient failures retried) |

## Configuration

Everything lives in `config/orchestrator.yaml`:

- **retry** — max attempts, base delay, backoff factor, max delay
- **approval** — which tools count as high-risk
- **tools** — mock behaviour (how often `flaky_lookup` fails)

## Tests

```bash
pip install -r requirements-dev.txt
PYTHONPATH=src pytest -q
```

Tests cover the tool server, retry policy (including backoff math and
no-retry on permanent errors), planner step selection, the full graph
(end-to-end, approval pause, approve/deny resume, flaky retries,
trace files), and the FastAPI endpoints — all offline with mock tools.

## Limitations

- The planner is rule-based keyword matching, not an LLM — it
  demonstrates the orchestration shape deterministically. Swap in a
  model-backed planner behind the same interface for a real agent.
- The tool servers are in-process mocks; a real deployment would use
  actual MCP servers over stdio/SSE with real credentials and
  sandboxing.
- Run state lives in an in-memory checkpointer; restarting the
  service loses in-flight runs. Only the trace files
  (`data/traces/*.jsonl`) persist.
- The demo tools' data is synthetic and tiny; the knowledge base has
  three passages and the record store has two records.
