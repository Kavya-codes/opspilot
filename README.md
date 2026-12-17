# OpsPilot: refund-resolution agent with MCP and human approval

An agent that looks up orders, applies a refund policy, and issues refunds. Small, policy-compliant refunds run automatically. Large or ambiguous ones pause until a human approves, then resume exactly where they stopped.

```
customer ──► React UI ──► FastAPI (SSE) ──► LangGraph agent ──► MCP client ──► MCP server (FastMCP) ──► ToolBox ──► Postgres
                 ▲                              │  guard → classify → policy → tools → risk
 admin approve/reject ◄── approval queue ◄──────┘                       └► approval → wait (interrupt) → resume → respond
```

## What is implemented and tested
| Area | Detail |
|---|---|
| Agent | LangGraph graph; `wait` node uses `interrupt()`, state checkpointed in Postgres (`PostgresSaver`) |
| HITL | refunds above ₹1,000 or ambiguous cases pause. Approving or rejecting is an admin-only API call; the decision is read from the DB on resume |
| MCP | four business tools served by FastMCP (in-process or HTTP). The agent calls them through an MCP client. Approval tools are deliberately not exposed |
| Safety | prompt-injection guard; the money rules (limit, ownership, double refund) are enforced inside the tools, not by the model |
| Data | SQLite for dev, Postgres via `DATABASE_URL`. Restart test: a paused refund survives a new process and resumes once |
| Search | BM25 policy search; hybrid BM25 + embeddings (reciprocal rank fusion) when `GEMINI_API_KEY` is set. Falls back to BM25 if the embedder fails |
| Cache / limits | Redis cache and sliding-window rate limit (fail-open); in-memory fallback |
| Tracing | optional Langfuse traces (`LANGFUSE_*`); off without keys |
| Evals | 30 golden cases (tool selection, policy, injection, near-misses, HITL), run in CI both directly and through MCP (`OPSPILOT_MCP=1`) |

## Not verified yet
Live Gemini/Groq calls (the router and embedder have only been tested with fakes), a live Redis and Langfuse project, the Docker images, pgvector (vectors are compared in memory, not stored in Postgres), and any latency or cost figures.

## Run
```
pip install -r requirements.txt
ADMIN_API_KEY=change-me uvicorn opspilot.api:app --reload     # API on :8000
cd web && npm install && npm run dev                          # UI; copy .env.example to .env.local first
python -m unittest discover -s tests -t .                     # tests
cp .env.example .env && docker compose up --build             # API + MCP server + Postgres + Redis
```

## Environment
`ADMIN_API_KEY` (required) · `DATABASE_URL` · `REDIS_URL` · `MCP_URL` · `CORS_ORIGINS` · `GEMINI_API_KEY` · `GROQ_API_KEY` · `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_HOST`

## API
`POST /chat` (SSE, header `X-Customer-Id`) · `GET /threads/{id}` · `GET /admin/approvals` · `POST /admin/approvals/{id}/decision` (header `X-Admin-Key`) · `GET /health`
