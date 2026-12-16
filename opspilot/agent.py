"""OpsPilot agent: an explicit graph  guard -> classify -> policy -> tools -> risk -> respond,
with a durable human-in-the-loop pause between `risk` and `resume`.
Nodes are plain functions so they port 1:1 to LangGraph nodes (+ interrupt/Command + Postgres checkpointer)."""
import json, re, uuid
from datetime import date
from .cache import TTLCache, normalize
from .config import AUTO_REFUND_LIMIT
from .guardrails import detect_injection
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

class Agent:
    def __init__(self, conn, today: date, router: LLMRouter | None = None, cache: TTLCache | None = None):
        self.conn, self.today = conn, today
        self.tools = ToolBox(conn, today)
        self.retriever = PolicyRetriever(POLICY_DOCS)
        self.router = router or LLMRouter([])
        self.cache = cache or TTLCache()

    # ---------- public API ----------
    def stream(self, customer_id: str, message: str, thread_id: str | None = None):
        state = {"thread_id": thread_id or uuid.uuid4().hex, "customer_id": customer_id, "message": message,
                 "intent": None, "order_id": None, "order": None, "eligibility": None, "policy_hits": [],
                 "approval_id": None, "outcome": None, "facts": {}, "reply": None, "status": "running", "events": []}
        yield from self._run(state, "guard")

    def handle(self, customer_id, message, thread_id=None):
        state = None
        for _ev, state in self.stream(customer_id, message, thread_id):
            pass
        return state

    def resume(self, thread_id: str):
        """Continue a paused thread after an admin decision. Reads the decision from the DB, never from the caller."""
        row = self.conn.execute("SELECT state FROM threads WHERE thread_id=?", (thread_id,)).fetchone()
        if not row:
            raise ToolError("unknown_thread")
        state = json.loads(row["state"])
        if state["status"] != "awaiting_approval":
            raise ToolError("thread_not_waiting")
        state["status"] = "running"
        state["events"] = []
        state["_resume"] = True
        yield from self._run(state, "resume")

    def thread_for_approval(self, approval_id: int):
        for r in self.conn.execute("SELECT thread_id, state FROM threads"):
            st = json.loads(r["state"])
            if st.get("approval_id") == approval_id and st["status"] == "awaiting_approval":
                return r["thread_id"]
        return None

    def resume_state(self, thread_id):
        state = None
        for _ev, state in self.resume(thread_id):
            pass
        return state

    # ---------- runner ----------
    def _run(self, state, node):
        while node != "END":
            before = len(state["events"])
            node = getattr(self, "n_" + node)(state)
            self.conn.execute("INSERT OR REPLACE INTO threads VALUES (?,?)", (state["thread_id"], json.dumps(state)))
            self.conn.commit()
            for ev in state["events"][before:]:
                yield ev, state

    def _ev(self, state, step, **detail):
        state["events"].append({"step": step, **detail})

    def _tool(self, state, name, **kwargs):
        self._ev(state, "tool", name=name, args={k: v for k, v in kwargs.items() if k != "customer_id"})
        return getattr(self.tools, name)(customer_id=state["customer_id"], **kwargs)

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
        why = e["reason"] if e["decision"] == "needs_review" else f"amount above {inr(AUTO_REFUND_LIMIT)} auto-approval limit"
        try:
            a = self._tool(s, "request_approval", order_id=oid, reason=why)
        except ToolError:
            s["outcome"] = "under_review"
            return "respond"
        s["approval_id"], s["outcome"], s["status"] = a["approval_id"], "pending_approval", "awaiting_approval"
        self._ev(s, "paused", approval_id=a["approval_id"], reason=why)
        s["reply"] = self._render(s)      # tell the customer now; resume() produces the final message
        return "END"                      # <- durable pause: state is saved by the runner

    def n_resume(self, s):
        a = self.conn.execute("SELECT * FROM approvals WHERE id=?", (s["approval_id"],)).fetchone()
        self._ev(s, "resumed", decision=a["status"])
        if a["status"] == "pending":
            s["status"], s["outcome"] = "awaiting_approval", "pending_approval"
            return "END"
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
