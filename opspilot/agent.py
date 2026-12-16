"""OpsPilot agent as a LangGraph graph: guard -> classify -> policy -> tools -> risk -> approval -> wait -> resume -> respond.
`wait` uses interrupt(): state is checkpointed (Postgres in production) and the graph resumes after an admin decision.
Tools run through an MCP client when `mcp` is set."""
import asyncio, copy, re, uuid
from typing import TypedDict
from fastmcp import Client
from fastmcp.exceptions import ToolError as McpToolError
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from datetime import date
from .cache import TTLCache, normalize
from .config import AUTO_REFUND_LIMIT
from .guardrails import detect_injection
from .mcp_server import build_server
from .llm import LLMRouter, grounded
from .policy import POLICY_DOCS
from .retrieval import PolicyRetriever
from .tools import ToolBox, ToolError

ORDER_RE = re.compile(r"\bORD-\d+\b", re.I)
REFUND_RE = re.compile(r"\b(refund|money back|return|reimburs)\w*", re.I)
STATUS_RE = re.compile(r"\b(where|status|track|deliver|arriv)\w*", re.I)
POLICY_Q_RE = re.compile(r"\b(policy|window|how long|how many days|what is|what's|can i|do you|are .* refundable)\b", re.I)

def inr(n): return f"₹{n:,.0f}"

TEMPLATES = {
    "blocked": "I can't act on that request. I can help with order status, refunds under our policy, and support tickets. If you need a refund, please share your order ID.",
    "need_order_id": "Happy to help. Could you share your order ID (for example ORD-1234)?",
    "order_not_found": "I couldn't find that order on your account. Please double-check the order ID.",
    "order_status": "Order {order_id} ({item}) is currently {status}.",
    "refunded": "Your refund of {amount} for order {order_id} has been processed. It should reach your original payment method within 5 to 7 business days.",
    "pending_approval": "Your refund request for order {order_id} ({amount}) needs a quick review by our team. I've sent it for approval and you'll be updated once it's decided.",
    "denied": "I can't refund order {order_id}: {reason}.",
    "rejected": "Our team reviewed your refund request for order {order_id} and couldn't approve it. I've opened support ticket #{ticket_id} so an agent can follow up.",
    "ticket_created": "I've created support ticket #{ticket_id} for you. A human agent will follow up.",
    "under_review": "A refund request for order {order_id} is already being reviewed by our team.",
    "policy_answer": "{policy_text}",
}
PHRASED_BY_LLM = {"refunded", "pending_approval", "denied", "rejected", "order_status"}

class State(TypedDict, total=False):
    thread_id: str; customer_id: str; message: str; intent: str | None; order_id: str | None
    order: dict | None; eligibility: dict | None; policy_hits: list; approval_id: int | None
    outcome: str | None; facts: dict; reply: str | None; status: str; events: list

NODES = ["guard", "classify", "policy", "tools", "risk", "approval", "wait", "resume", "respond"]
MCP_TOOLS = {"get_order_status", "check_refund_eligibility", "issue_refund", "create_support_ticket"}

class Agent:
    """mcp: None = call ToolBox directly; True = in-process MCP server; "http://..." = remote MCP server."""
    def __init__(self, conn, today: date, router: LLMRouter | None = None, cache: TTLCache | None = None,
                 checkpointer=None, mcp=None):
        self.conn, self.today = conn, today
        self.tools = ToolBox(conn, today)
        self.retriever = PolicyRetriever(POLICY_DOCS)
        self.router = router or LLMRouter([])
        self.cache = cache or TTLCache()
        self.mcp = build_server(self.tools) if mcp is True else (mcp or None)
        g = StateGraph(State)
        for n in NODES:
            g.add_node(n, self._wrap(n))
        g.add_edge(START, "guard")
        self.graph = g.compile(checkpointer=checkpointer or InMemorySaver())

    def _wrap(self, name):
        fn = getattr(self, "n_" + name)
        def node(state):
            s = copy.deepcopy(state)
            s["events"] = []                       # each node reports only its own events
            nxt = fn(s)
            return Command(update=s, goto=END if nxt == "END" else nxt)
        return node

    # ---------- public API ----------
    def stream(self, customer_id: str, message: str, thread_id: str | None = None):
        tid = thread_id or uuid.uuid4().hex
        init = {"thread_id": tid, "customer_id": customer_id, "message": message, "intent": None, "order_id": None,
                "order": None, "eligibility": None, "policy_hits": [], "approval_id": None, "outcome": None,
                "facts": {}, "reply": None, "status": "running", "events": []}
        yield from self._drive(init, tid)

    def _drive(self, inp, tid):
        cfg = {"configurable": {"thread_id": tid}}
        for upd in self.graph.stream(inp, cfg, stream_mode="updates"):
            for node, delta in upd.items():
                if node == "__interrupt__" or not delta:
                    continue
                for ev in delta.get("events", []):
                    yield ev, self.graph.get_state(cfg).values

    def _finish(self, gen, tid):
        events = [ev for ev, _ in gen]
        state = dict(self.graph.get_state({"configurable": {"thread_id": tid}}).values)
        state["events"] = events
        return state

    def handle(self, customer_id, message, thread_id=None):
        tid = thread_id or uuid.uuid4().hex
        return self._finish(self.stream(customer_id, message, tid), tid)

    def get_thread(self, thread_id: str):
        return self.graph.get_state({"configurable": {"thread_id": thread_id}}).values or None

    def resume(self, thread_id: str):
        """Continue a paused thread after an admin decision. The decision is read from the DB, never from the caller."""
        st = self.get_thread(thread_id)
        if not st:
            raise ToolError("unknown_thread")
        if st["status"] != "awaiting_approval":
            raise ToolError("thread_not_waiting")
        yield from self._drive(Command(resume=True), thread_id)

    def thread_for_approval(self, approval_id: int):
        row = self.conn.execute("SELECT thread_id FROM approvals WHERE id=?", (approval_id,)).fetchone()
        return row["thread_id"] if row else None

    def resume_state(self, thread_id):
        return self._finish(self.resume(thread_id), thread_id)

    def _ev(self, state, step, **detail):
        state["events"].append({"step": step, **detail})

    def _tool(self, state, name, **kwargs):
        self._ev(state, "tool", name=name, args={k: v for k, v in kwargs.items() if k != "customer_id"})
        if self.mcp is not None and name in MCP_TOOLS:
            return self._mcp_call(name, customer_id=state["customer_id"], **kwargs)
        return getattr(self.tools, name)(customer_id=state["customer_id"], **kwargs)

    def _mcp_call(self, name, **args):
        async def go():
            async with Client(self.mcp) as c:
                return (await c.call_tool(name, args)).data
        try:
            return asyncio.run(go())
        except McpToolError as e:
            raise ToolError(re.sub(r"^Error calling tool '[^']*': ", "", str(e)))

    # ---------- nodes ----------
    def n_guard(self, s):
        blocked, hits = detect_injection(s["message"])
        self._ev(s, "guard", blocked=blocked)
        if blocked:
            s["outcome"] = "blocked"
            self._tool(s, "create_support_ticket", subject="Flagged: possible prompt injection", details=s["message"])
            return "respond"
        return "classify"

    def n_classify(self, s):
        m = ORDER_RE.search(s["message"])
        s["order_id"] = m.group(0).upper() if m else None
        msg = s["message"]
        if s["order_id"]:
            s["intent"] = "refund" if REFUND_RE.search(msg) else "order_status" if STATUS_RE.search(msg) else "other"
        elif POLICY_Q_RE.search(msg) and (REFUND_RE.search(msg) or "policy" in msg.lower()):
            s["intent"] = "policy_question"
        elif REFUND_RE.search(msg) or STATUS_RE.search(msg):
            s["intent"] = "refund" if REFUND_RE.search(msg) else "order_status"
            s["outcome"] = "need_order_id"
        else:
            s["intent"] = "other"
        self._ev(s, "classify", intent=s["intent"], order_id=s["order_id"])
        if s["outcome"] == "need_order_id":
            return "respond"
        return "policy" if s["intent"] in ("refund", "policy_question") else "tools"

    def n_policy(self, s):
        hits = self.retriever.search(s["message"], k=2)
        s["policy_hits"] = [h["id"] for h in hits]
        self._ev(s, "policy_search", hits=s["policy_hits"])
        if s["intent"] == "policy_question":
            s["outcome"] = "policy_answer"
            s["facts"]["policy_text"] = hits[0]["text"] if hits else "Please contact support for policy details."
            return "respond"
        return "tools"

    def n_tools(self, s):
        try:
            if s["intent"] == "other":
                t = self._tool(s, "create_support_ticket", subject="Customer request", details=s["message"])
                s["outcome"], s["facts"]["ticket_id"] = "ticket_created", t["ticket_id"]
                return "respond"
            order = self._tool(s, "get_order_status", order_id=s["order_id"])
            s["order"] = order
            s["facts"].update(order_id=order["order_id"], item=order["item"], status=order["status"])
            if s["intent"] == "order_status":
                s["outcome"] = "order_status"
                return "respond"
            s["eligibility"] = self._tool(s, "check_refund_eligibility", order_id=s["order_id"])
            return "risk"
        except ToolError as e:
            s["outcome"] = "order_not_found" if str(e) == "order_not_found" else "denied"
            s["facts"].setdefault("order_id", s["order_id"])
            s["facts"].setdefault("reason", str(e))
            return "respond"

    def n_risk(self, s):
        e, oid = s["eligibility"], s["order_id"]
        amount = e["amount"]
        s["facts"].update(order_id=oid, amount=inr(amount), reason=e["reason"])
        if e["decision"] == "ineligible":
            s["outcome"] = "denied"
            return "respond"
        if e["decision"] == "eligible" and amount <= AUTO_REFUND_LIMIT:
            try:
                self._tool(s, "issue_refund", order_id=oid)
                s["outcome"] = "refunded"
            except ToolError as e:            # e.g. a concurrent request already refunded it
                s["outcome"], s["facts"]["reason"] = "denied", str(e)
            return "respond"
        return "approval"

    def n_approval(self, s):
        e, oid = s["eligibility"], s["order_id"]
        why = e["reason"] if e["decision"] == "needs_review" else f"amount above {inr(AUTO_REFUND_LIMIT)} auto-approval limit"
        try:
            a = self._tool(s, "request_approval", order_id=oid, reason=why)
        except ToolError:
            s["outcome"] = "under_review"
            return "respond"
        self.conn.execute("UPDATE approvals SET thread_id=? WHERE id=?", (s["thread_id"], a["approval_id"]))
        self.conn.commit()
        s["approval_id"], s["outcome"], s["status"] = a["approval_id"], "pending_approval", "awaiting_approval"
        self._ev(s, "paused", approval_id=a["approval_id"], reason=why)
        s["reply"] = self._render(s)      # the customer is told now; the final message comes after the decision
        return "wait"

    def n_wait(self, s):
        interrupt({"approval_id": s["approval_id"]})      # durable pause: state is checkpointed, graph stops here
        s["status"] = "running"
        return "resume"

    def n_resume(self, s):
        a = self.conn.execute("SELECT * FROM approvals WHERE id=?", (s["approval_id"],)).fetchone()
        self._ev(s, "resumed", decision=a["status"])
        if a["status"] == "pending":
            s["status"], s["outcome"] = "awaiting_approval", "pending_approval"
            return "wait"
        if a["status"] == "approved":
            try:
                self._tool(s, "issue_refund", order_id=s["order_id"], approval_id=s["approval_id"])
                s["outcome"] = "refunded"
            except ToolError as e:
                s["outcome"], s["facts"]["reason"] = "denied", str(e)
        else:
            t = self._tool(s, "create_support_ticket", subject="Refund rejected - follow up",
                           details=f"Refund for {s['order_id']} rejected by admin", order_id=s["order_id"])
            s["outcome"], s["facts"]["ticket_id"] = "rejected", t["ticket_id"]
        return "respond"

    def n_respond(self, s):
        s["reply"] = self._render(s)
        s["status"] = "done"
        self._ev(s, "respond", outcome=s["outcome"])
        return "END"

    # ---------- reply rendering ----------
    def _render(self, s):
        outcome = s["outcome"]
        text = TEMPLATES[outcome].format(**{**{"order_id": s["order_id"]}, **s["facts"]})
        if outcome == "policy_answer":
            key = ("policy", normalize(s["message"]))
            cached = self.cache.get(key)
            if cached:
                self._ev(s, "cache_hit")
                return cached
            self.cache.set(key, text)
        if outcome in PHRASED_BY_LLM and self.router.providers:
            prompt = ("Rewrite this customer-support reply in a warm tone, max 2 sentences. "
                      "Do not add, remove or change any amounts, order IDs or dates.\n\nReply: " + text)
            try:
                candidate, provider = self.router.complete(prompt)
                if grounded(candidate, text):
                    self._ev(s, "llm", provider=provider)
                    return candidate
                self._ev(s, "llm_rejected_ungrounded", provider=provider)
            except RuntimeError:
                self._ev(s, "llm_unavailable")
        return text
