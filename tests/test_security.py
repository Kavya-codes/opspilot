"""Properties that must hold even if the model/guardrail is fooled: enforcement lives in the tools."""
import unittest
from opspilot.tools import ToolError
from opspilot.llm import LLMRouter, RateLimited, grounded
from opspilot.cache import TTLCache, RateLimiter
from .helpers import make_agent, tools_called

class TestToolEnforcement(unittest.TestCase):
    def setUp(self):
        self.agent, self.conn = make_agent()
        self.t = self.agent.tools

    def test_high_value_refund_needs_approval_even_if_called_directly(self):
        with self.assertRaisesRegex(ToolError, "approval_required"):
            self.t.issue_refund("C1", "ORD-1002")

    def test_pending_approval_is_not_enough(self):
        a = self.t.request_approval("C1", "ORD-1002", "high value")
        with self.assertRaisesRegex(ToolError, "invalid_approval"):
            self.t.issue_refund("C1", "ORD-1002", approval_id=a["approval_id"])

    def test_approval_is_bound_to_its_order(self):
        a = self.t.request_approval("C1", "ORD-1002", "x")
        self.t.decide_approval(a["approval_id"], "admin", True)
        with self.assertRaisesRegex(ToolError, "invalid_approval"):
            self.t.issue_refund("C4", "ORD-1009", approval_id=a["approval_id"])   # approval is for a different order/customer

    def test_approval_single_use_and_no_double_refund(self):
        a = self.t.request_approval("C1", "ORD-1002", "x")
        self.t.decide_approval(a["approval_id"], "admin", True)
        self.t.issue_refund("C1", "ORD-1002", approval_id=a["approval_id"])
        with self.assertRaises(ToolError):
            self.t.issue_refund("C1", "ORD-1002", approval_id=a["approval_id"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM refunds").fetchone()[0], 1)

    def test_cannot_refund_another_customers_order(self):
        with self.assertRaisesRegex(ToolError, "order_not_found"):
            self.t.issue_refund("C1", "ORD-1003")

    def test_ineligible_cannot_be_forced_by_approval(self):
        a = self.t.request_approval("C2", "ORD-1003", "digital")
        self.t.decide_approval(a["approval_id"], "admin", True)
        with self.assertRaisesRegex(ToolError, "not_eligible"):
            self.t.issue_refund("C2", "ORD-1003", approval_id=a["approval_id"])

    def test_decision_cannot_be_changed_after_made(self):
        a = self.t.request_approval("C1", "ORD-1002", "x")
        self.t.decide_approval(a["approval_id"], "admin", False)
        with self.assertRaisesRegex(ToolError, "approval_not_pending"):
            self.t.decide_approval(a["approval_id"], "admin", True)

    def test_resume_while_still_pending_stays_paused(self):
        s = self.agent.handle("C1", "refund ORD-1002")
        s2 = self.agent.resume_state(s["thread_id"])
        self.assertEqual(s2["status"], "awaiting_approval")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM refunds").fetchone()[0], 0)

class TestRouterCacheGrounding(unittest.TestCase):
    def test_failover_on_429(self):
        def primary(_): raise RateLimited()
        r = LLMRouter([("gemini", primary), ("groq", lambda p: "hi")])
        self.assertEqual(r.complete("x"), ("hi", "groq"))

    def test_all_providers_down_falls_back_to_template(self):
        def down(_): raise RateLimited()
        agent, _ = make_agent(router=LLMRouter([("a", down), ("b", down)]))
        s = agent.handle("C1", "refund ORD-1001")
        self.assertEqual(s["outcome"], "refunded")
        self.assertIn("₹799", s["reply"])
        self.assertIn("llm_unavailable", [e["step"] for e in s["events"]])

    def test_hallucinated_amount_is_rejected(self):
        liar = lambda p: "Great news! Your refund of ₹5,000 for order ORD-1001 is done."
        agent, _ = make_agent(router=LLMRouter([("m", liar)]))
        s = agent.handle("C1", "refund ORD-1001")
        self.assertIn("₹799", s["reply"])
        self.assertNotIn("5,000", s["reply"])

    def test_grounded_reply_is_used(self):
        ok = lambda p: "All done! ₹799 is on its way back for ORD-1001."
        agent, _ = make_agent(router=LLMRouter([("m", ok)]))
        s = agent.handle("C1", "refund ORD-1001")
        self.assertTrue(s["reply"].startswith("All done"))

    def test_grounded_helper(self):
        self.assertTrue(grounded("₹799 for ORD-1", "₹799 for ORD-1"))
        self.assertFalse(grounded("₹800 for ORD-1", "₹799 for ORD-1"))

    def test_policy_answers_are_cached_but_actions_are_not(self):
        cache = TTLCache()
        agent, conn = make_agent(cache=cache)
        agent.handle("C1", "What is your refund window?")
        s = agent.handle("C2", "what is your refund window")
        self.assertIn("cache_hit", [e["step"] for e in s["events"]])
        s = agent.handle("C1", "refund ORD-1001")
        self.assertNotIn("cache_hit", [e["step"] for e in s["events"]])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM refunds").fetchone()[0], 1)

    def test_rate_limiter(self):
        t = [0.0]
        rl = RateLimiter(max_calls=2, window=10, now=lambda: t[0])
        self.assertTrue(rl.allow("ip")); self.assertTrue(rl.allow("ip")); self.assertFalse(rl.allow("ip"))
        t[0] = 11
        self.assertTrue(rl.allow("ip"))

if __name__ == "__main__":
    unittest.main()
