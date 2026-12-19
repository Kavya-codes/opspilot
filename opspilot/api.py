"""Run:
   ADMIN_API_KEY=change-me uvicorn opspilot.api:app --reload
Demo auth: X-Customer-Id header. Replace with real auth (JWT/session) before anything real."""
import json, os, secrets, threading
from datetime import date
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from . import db
from .agent import Agent
from .cache import make_cache_and_limiter
from .tracing import record_event, trace
from .providers import build_router
from .store import make_checkpointer
from .tools import ToolError

app = FastAPI(title="OpsPilot")
DATABASE_URL = os.getenv("DATABASE_URL")
conn = db.connect(DATABASE_URL or os.getenv("DB_PATH", "opspilot.db")); db.seed(conn)
cache, limiter = make_cache_and_limiter(os.getenv("REDIS_URL"), max_calls=20, window=60)
agent = Agent(conn, date.fromisoformat(os.getenv("DEMO_TODAY", "2026-12-12")), router=build_router(), cache=cache,
              checkpointer=make_checkpointer(DATABASE_URL), mcp=os.getenv("MCP_URL") or True)
if os.getenv("GEMINI_API_KEY"):          # hybrid (BM25 + embeddings) policy search when a key is available
    from .policy import POLICY_DOCS
    from .retrieval import GeminiEmbedder, HybridRetriever
    agent.retriever = HybridRetriever(POLICY_DOCS, GeminiEmbedder(os.environ["GEMINI_API_KEY"]))
lock = threading.Lock()                       # one shared DB connection; a connection pool would remove this
ADMIN_KEY = os.environ["ADMIN_API_KEY"]

def _admin(key):
    if not key or not secrets.compare_digest(key, ADMIN_KEY):
        raise HTTPException(401, "admin key required")

class Chat(BaseModel):
    message: str

app.add_middleware(CORSMiddleware, allow_origins=[o for o in os.getenv("CORS_ORIGINS", "").split(",") if o],
                   allow_methods=["*"], allow_headers=["*"])

@app.get("/health")
def health():
    ping = getattr(getattr(cache, "r", None), "ping", None)
    try:
        redis_ok = bool(ping()) if ping else None
    except Exception:
        redis_ok = False
    return {"status": "ok", "db": "postgres" if DATABASE_URL else "sqlite", "cache": type(cache).__name__,
            "redis_ok": redis_ok, "tracing": bool(os.getenv("LANGFUSE_PUBLIC_KEY")), "mcp": os.getenv("MCP_URL") or "in-process"}

@app.post("/chat")
def chat(body: Chat, request: Request, x_customer_id: str = Header(...)):
    if not limiter.allow(request.client.host):
        raise HTTPException(429, "rate limited")
    def gen():
        with lock, trace("chat", input=body.message[:1000], metadata={"customer_id": x_customer_id}) as span:
            last = None
            for ev, st in agent.stream(x_customer_id, body.message[:1000]):
                last = st
                record_event(span, ev)
                yield f"data: {json.dumps(ev)}\n\n"
            span.update(output=last["reply"], metadata={"status": last["status"], "thread_id": last["thread_id"]})
            yield f"data: {json.dumps({'step': 'final', 'reply': last['reply'], 'status': last['status'], 'thread_id': last['thread_id']})}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")

@app.get("/threads/{thread_id}")
def thread(thread_id: str, x_customer_id: str = Header(...)):
    with lock:
        st = agent.get_thread(thread_id)
    if not st or st["customer_id"] != x_customer_id:
        raise HTTPException(404, "not found")
    return {"status": st["status"], "reply": st["reply"]}

@app.get("/admin/approvals")
def pending(x_admin_key: str = Header(None)):
    _admin(x_admin_key)
    with lock:
        return [dict(r) for r in conn.execute("SELECT * FROM approvals WHERE status='pending'")]

class Decision(BaseModel):
    approved: bool

@app.post("/admin/approvals/{approval_id}/decision")
def decide(approval_id: int, body: Decision, x_admin_key: str = Header(None)):
    _admin(x_admin_key)
    with lock:
        try:
            agent.tools.decide_approval(approval_id, "admin", body.approved)
        except ToolError as e:
            raise HTTPException(409, str(e))
        tid = agent.thread_for_approval(approval_id)
        state = None
        if tid:
            try:
                state = agent.resume_state(tid)
            except ToolError:      # the run never reached its pause (e.g. it crashed): the decision is still recorded
                pass
        return {"thread_id": tid, "outcome": state and state["outcome"], "reply": state and state["reply"]}
