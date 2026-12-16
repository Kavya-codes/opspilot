# OpsPilot: Customer-Ops Refund Agent with Human-in-the-Loop

An agent that handles order-status and refund requests by taking real database actions, **safely**:
small, in-policy refunds run automatically; risky ones pause for human approval and resume where they stopped.

**Design principle: the LLM never decides anything that touches money.** It only phrases replies.
Eligibility, limits, ownership and approvals are enforced inside the tools (server-side), so a manipulated prompt cannot bypass them.

## Flow
```
guard (prompt-injection check) -> classify -> policy search (BM25) -> tools -> risk check -> respond
                                                                         |
                                       over limit / ambiguous: request_approval -> PAUSE (state saved)
                                       admin approves/rejects -> resume -> issue_refund / ticket -> respond
```

| Layer | What it does |
|---|---|
| `policy.py` | Refund rules as code (7-day window, 8-10 day human review, digital/undelivered/cancelled/refunded denied) |
| `tools.py` | `get_order_status`, `check_refund_eligibility`, `request_approval`, `issue_refund`, `create_support_ticket`. Enforces ownership, auto-limit (INR 1,000), single-use approvals, no double refund, amount read from DB only |
| `agent.py` | Graph of plain-function nodes + durable pause/resume (thread state persisted in the DB) |
| `guardrails.py` | Regex prompt-injection screen (flagged attempts open a ticket) |
| `llm.py` | Provider failover on HTTP 429 + **grounding check** (LLM text is rejected if it invents an amount or order ID) |
| `cache.py` | TTL cache (non-personal policy answers only) + sliding-window rate limiter |

## Status (honest)
| Part | Status |
|---|---|
| Core logic, 30 golden cases + 15 security/unit tests (46 total, incl. 1 API test) | **Run and passing** (`python -m unittest discover -s tests -t . -v`) |
| Tests catch regressions | **Verified by mutation**: removing the approval rule, the guardrail, the ownership check, or the window boundary each makes tests fail |
| CLI demo (`python demo_cli.py`) | **Run and working** |
| `api.py` (FastAPI + SSE + admin) | **Run**; end-to-end approval test in `tests/test_api.py` |
| `web/` (Next.js split screen) | **Builds**; chat and queue API verified through its proxy, not yet clicked through in a browser |
| `mcp_server.py` (FastMCP) | **Run**: tools list and a lookup work. The agent still calls `ToolBox` directly, not over MCP |
| `providers.py` (Gemini/Groq) | **Not run** (needs keys) |
| LangGraph + Postgres checkpointer, pgvector hybrid search, Redis, Langfuse | **Not built yet** (see roadmap) |

## Run
```
python demo_cli.py                                  # no dependencies
python -m unittest discover -s tests -t . -v        # 45 tests
pip install -r requirements.txt
ADMIN_API_KEY=change-me uvicorn opspilot.api:app --reload
```

## Run with Docker (API + MCP server + Postgres)
```
cp .env.example .env && docker compose up --build   # API on :8000
```
The agent is a LangGraph graph with a Postgres checkpointer: a refund waiting for approval survives an API restart
(`tests/test_postgres.py`). Tool calls go through an MCP client; the suite runs both directly and with `OPSPILOT_MCP=1`.
Redis (cache + rate limit, fail-open) and Langfuse (optional, `LANGFUSE_*` env vars) are unit-tested with fakes only.
Not yet verified: the Docker images, a live Redis, a live Langfuse project, pgvector, live Gemini/Groq.

## Web UI
```
cd web && npm install && npm run dev      # API must be running on :8000; open :3000
```

## Roadmap (in value order)
1. Add real Gemini/Groq keys (check the model names are still served).
2. Make the agent call its tools through the MCP server.
3. Port nodes to LangGraph (`interrupt()` + `Command(resume=...)` + `PostgresSaver`); swap SQLite for Postgres. (1 day)
4. Langfuse tracing, then **measure** latency/cost/cache numbers.
5. Deploy (Render/Railway + Neon/Supabase), record a 90-second demo video.

## Metrics: measure before you claim
Do not put a number on your CV or README until you have measured it yourself. Good ones to capture:
cache-hit latency vs miss latency (with a real LLM), failover time on a forced 429, p50/p95 per-request latency and cost from Langfuse, golden-test pass rate.

## Known limits (say these in interviews, it builds trust)
- Guardrail is regex: catches common injections, not clever ones. That is why enforcement lives in the tools.
- Policy search is BM25 over 6 snippets; production would use hybrid BM25 + pgvector with reranking.
- Demo auth is a header. Real deployments need real authentication; in MCP, `customer_id` must come from the session, not model arguments.
- Intent classification is rules-first; an LLM classifier for ambiguous messages is a good extension (with the same tool-side enforcement).
